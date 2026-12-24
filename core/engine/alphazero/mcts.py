"""Monte-Carlo tree search (PUCT) for PLAYING with the trained SONOX (AlphaZero-inspired) network.

Differences from the self-play search used in training:
  * no Dirichlet noise (we want the best move, not exploration)
  * leaves are evaluated in batches with *virtual loss* (much faster on both CPU and GPU)
  * child boards are created lazily, terminal states are cached on the node

Value convention (identical to training): ``node.w / node.n`` is the average value from the point of
view of the side to move AT THAT NODE.  A parent therefore prefers children with the LOWEST value,
i.e. it maximises ``-child.value``.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

import chess
import numpy as np

from .encoding import legal_moves_with_indices

C_PUCT = 1.5
FPU_REDUCTION = 0.2      # first-play urgency: unvisited moves look slightly worse than their parent

# evaluator(boards) -> (policy_logits[B, 4672], values[B])   (values from side-to-move POV)
Evaluator = Callable[[Sequence[chess.Board]], Tuple[np.ndarray, np.ndarray]]


class Node:
    __slots__ = ("parent", "move", "prior", "board", "children", "n", "w", "terminal", "expanded")

    def __init__(self, parent: Optional["Node"], move: Optional[chess.Move], prior: float,
                 board: Optional[chess.Board] = None) -> None:
        self.parent = parent
        self.move = move
        self.prior = prior
        self.board = board
        self.children: List[Node] = []
        self.n = 0                       # visits (includes virtual visits while a batch is in flight)
        self.w = 0.0                     # summed value, side-to-move-at-this-node POV
        self.terminal: Optional[float] = None   # value (STM POV) if the game is over here
        self.expanded = False

    @property
    def value(self) -> float:
        return self.w / self.n if self.n else 0.0


def terminal_value(board: chess.Board) -> Optional[float]:
    """Value for the side to move if the game is over here (draws also cover claimable 50-move)."""
    if board.is_checkmate():
        return -1.0
    if board.is_stalemate() or board.is_insufficient_material():
        return 0.0
    if board.halfmove_clock >= 100:
        return 0.0
    return None


def _ensure_board(node: Node) -> chess.Board:
    if node.board is None:
        assert node.parent is not None and node.parent.board is not None and node.move is not None
        b = node.parent.board.copy(stack=False)
        b.push(node.move)
        node.board = b
        node.terminal = terminal_value(b)
    return node.board


def _expand(node: Node, logits: np.ndarray) -> None:
    assert node.board is not None
    pairs = legal_moves_with_indices(node.board)
    if not pairs:
        node.expanded = True
        return
    idx = np.fromiter((i for _, i in pairs), dtype=np.int64, count=len(pairs))
    l = logits[idx].astype(np.float64)
    l -= l.max()
    p = np.exp(l)
    p /= p.sum()
    node.children = [Node(node, mv, float(pr)) for (mv, _), pr in zip(pairs, p)]
    node.expanded = True


def _select_child(node: Node) -> Node:
    sqrt_n = math.sqrt(node.n if node.n > 0 else 1)
    parent_q = node.w / node.n if node.n else 0.0
    fpu = parent_q - FPU_REDUCTION
    best: Optional[Node] = None
    best_score = -1e18
    for c in node.children:
        q = -c.w / c.n if c.n else fpu
        score = q + C_PUCT * c.prior * sqrt_n / (1 + c.n)
        if score > best_score:
            best_score = score
            best = c
    assert best is not None
    return best


def _select_leaf(root: Node) -> Tuple[Node, List[Node]]:
    """Walk down to a leaf, applying a virtual loss to every node on the way."""
    node = root
    path: List[Node] = []
    while node.expanded and node.terminal is None and node.children:
        node = _select_child(node)
        _ensure_board(node)
        node.n += 1          # virtual loss: pretend the chooser lost through this node
        node.w += 1.0
        path.append(node)
    return node, path


def _backup(path: List[Node], leaf: Node, value: float) -> None:
    for nd in path:          # remove the virtual loss
        nd.n -= 1
        nd.w -= 1.0
    node: Optional[Node] = leaf
    v = value
    while node is not None:
        node.n += 1
        node.w += v
        v = -v
        node = node.parent


@dataclass
class SearchResult:
    root: Node
    simulations: int
    elapsed: float


def search(
    board: chess.Board,
    evaluator: Evaluator,
    simulations: int,
    *,
    batch_size: int = 8,
    max_seconds: Optional[float] = None,
    cancel=None,
    progress: Optional[Callable[[int, int], None]] = None,
) -> SearchResult:
    """Run MCTS from `board` and return the search tree."""
    t0 = time.perf_counter()
    root = Node(None, None, 1.0, board=board.copy(stack=False))
    root.terminal = terminal_value(root.board)  # type: ignore[arg-type]
    if root.terminal is not None:
        return SearchResult(root, 0, 0.0)

    logits, values = evaluator([root.board])    # type: ignore[list-item]
    _expand(root, logits[0])
    root.n, root.w = 1, float(values[0])

    done = 0
    while done < simulations:
        if cancel is not None and cancel.is_set():
            break
        if max_seconds is not None and (time.perf_counter() - t0) >= max_seconds:
            break

        pending: List[Tuple[Node, List[Node]]] = []
        taken = 0
        limit = min(batch_size, simulations - done)
        while taken < limit:
            leaf, path = _select_leaf(root)
            if leaf.terminal is not None or (leaf.expanded and not leaf.children):
                # game-theoretic result (or an expanded node without moves): no network call needed
                _backup(path, leaf, leaf.terminal if leaf.terminal is not None else 0.0)
                taken += 1
                continue
            if any(leaf is p for p, _ in pending):
                # the same leaf is already queued in this batch: undo and evaluate what we have
                for nd in path:
                    nd.n -= 1
                    nd.w -= 1.0
                break
            pending.append((leaf, path))
            taken += 1

        if pending:
            lg, vs = evaluator([lf.board for lf, _ in pending])   # type: ignore[misc]
            for (leaf, path), row, v in zip(pending, lg, vs):
                _expand(leaf, row)
                _backup(path, leaf, float(v))

        done += taken
        if progress is not None:
            progress(done, simulations)

    return SearchResult(root, done, time.perf_counter() - t0)


# ------------------------------------------------------------------------------------------------
# Move choice
# ------------------------------------------------------------------------------------------------
Candidate = Tuple[chess.Move, float, float]       # (move, weight, q from the mover's POV)


def _ends_in_draw(real_board: chess.Board, move: chess.Move) -> bool:
    """Would this move end the game in a draw by repetition / 50-move rule (as the app scores it)?"""
    b = real_board.copy()
    b.push(move)
    return (
        b.can_claim_threefold_repetition()
        or b.can_claim_fifty_moves()
        or b.is_fivefold_repetition()
        or b.is_seventyfive_moves()
    )


def pick_move(
    real_board: chess.Board,
    candidates: List[Candidate],
    root_q: float,
    *,
    variety: bool = True,
    rng: Optional[random.Random] = None,
) -> chess.Move:
    """Choose a move from weighted candidates (sorted best-first).

    * If we are better (root_q > 0.1) avoid moves that let the opponent claim a draw by repetition.
    * If we are clearly worse (root_q < -0.4) prefer such a draw.
    * In the first few moves, sample among near-equal candidates so games are not always identical.
    """
    rng = rng or random
    cands = sorted(candidates, key=lambda c: c[1], reverse=True)
    top_w = cands[0][1]
    pool = [c for c in cands if c[1] >= 0.1 * top_w]

    if len(pool) > 1 or root_q > 0.1 or root_q < -0.4:
        if root_q > 0.1:
            non_draw = [c for c in pool if not _ends_in_draw(real_board, c[0])]
            if non_draw:
                pool = non_draw
        elif root_q < -0.4:
            drawing = [c for c in pool if _ends_in_draw(real_board, c[0])]
            if drawing:
                pool = drawing

    if variety and len(real_board.move_stack) < 8 and len(pool) > 1:
        near = [c for c in pool if c[1] >= 0.25 * top_w]
        if near:
            weights = [c[1] for c in near]
            return rng.choices(near, weights=weights, k=1)[0][0]
    return pool[0][0]

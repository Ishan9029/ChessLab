"""SONOX opponent (AlphaZero-inspired): loads a checkpoint trained with Train_Chess_Model_2.ipynb and plays with MCTS."""

from __future__ import annotations

import importlib.util
import re
import threading
from pathlib import Path
from typing import Optional, Sequence, Tuple

import chess
import numpy as np

from ...config import AlphaZeroLevel
from ..base import Cancel, EngineMove, EngineUnavailable, Progress
from .encoding import encode_board, legal_moves_with_indices
from .mcts import pick_move, search


def torch_available() -> bool:
    """Cheap check (does not import torch)."""
    return importlib.util.find_spec("torch") is not None


class AlphaZeroPlayer:
    name = "SONOX"

    def __init__(self, model_path: Path) -> None:
        self.model_path = Path(model_path)
        try:
            self.model_mtime = self.model_path.stat().st_mtime
        except OSError:
            self.model_mtime = 0.0
        self.model = None
        self.torch = None
        self.device = "cpu"
        self.channels = 0
        self.blocks = 0
        self.meta = ""
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ loading
    def load(self) -> None:
        if self.model is not None:
            return
        if not torch_available():
            raise EngineUnavailable(
                "PyTorch is not installed, so SONOX cannot run.\n"
                "Install it with:  pip install torch  (RTX 50-series GPUs need the CUDA 12.8+ build)."
            )
        import torch  # imported lazily: it takes a few seconds

        from .model import AlphaZeroNet

        self.torch = torch
        try:
            try:
                ckpt = torch.load(self.model_path, map_location="cpu", weights_only=True)
            except Exception:  # noqa: BLE001 - old PyTorch (no weights_only) or extra pickled objects
                ckpt = torch.load(self.model_path, map_location="cpu", weights_only=False)
        except Exception as exc:  # noqa: BLE001
            raise EngineUnavailable(f"Could not read the model file:\n{self.model_path.name}\n{exc}") from exc

        state = ckpt.get("model_state_dict", ckpt) if isinstance(ckpt, dict) else None
        if not isinstance(state, dict) or "conv.weight" not in state:
            raise EngineUnavailable(
                f"{self.model_path.name} is not a compatible SONOX checkpoint from the training notebook."
            )

        # Infer the network size from the weights themselves (works for small / medium / large).
        self.channels = int(state["conv.weight"].shape[0])
        block_ids = {
            int(m.group(1)) for k in state if (m := re.match(r"res_blocks\.(\d+)\.conv1\.weight$", k))
        }
        self.blocks = (max(block_ids) + 1) if block_ids else 0

        model = AlphaZeroNet(channels=self.channels, num_blocks=self.blocks)
        try:
            model.load_state_dict(state, strict=True)
        except Exception as exc:  # noqa: BLE001
            raise EngineUnavailable(
                f"The checkpoint does not match the network architecture:\n{exc}"
            ) from exc
        model.eval()

        # Prefer the GPU, but verify it really works (e.g. an old PyTorch build on an RTX 50-series
        # card reports CUDA as available yet cannot run kernels).
        device = "cpu"
        if torch.cuda.is_available():
            try:
                model.to("cuda")
                with torch.inference_mode():
                    model(torch.zeros(2, 19, 8, 8, device="cuda"))
                device = "cuda"
            except Exception:  # noqa: BLE001
                model.to("cpu")
                device = "cpu"
        self.device = device
        self.model = model

        size = {"128x10": "small", "192x16": "medium", "256x20": "large"}.get(
            f"{self.channels}x{self.blocks}", f"{self.channels}x{self.blocks}"
        )
        phase = ckpt.get("phase") if isinstance(ckpt, dict) else None
        it = ckpt.get("iteration") if isinstance(ckpt, dict) else None
        bits = [size, "GPU" if device == "cuda" else "CPU"]
        if phase:
            bits.append(str(phase))
        elif it:
            bits.append(f"iter {it}")
        self.meta = " - ".join(bits)

        self._evaluate([chess.Board()])            # warm-up (kernel init)

    def close(self) -> None:
        self.model = None

    # ------------------------------------------------------------------ network evaluation
    def _evaluate(self, boards: Sequence[chess.Board]) -> Tuple[np.ndarray, np.ndarray]:
        torch = self.torch
        assert torch is not None and self.model is not None
        x = np.stack([encode_board(b) for b in boards], axis=0)
        t = torch.from_numpy(x).to(self.device)
        with torch.inference_mode():
            if self.device == "cuda":
                with torch.autocast(device_type="cuda", dtype=torch.float16):
                    logits, values, _ = self.model(t)
            else:
                logits, values, _ = self.model(t)
        return logits.float().cpu().numpy(), values.float().squeeze(1).cpu().numpy()

    # ------------------------------------------------------------------ move choice
    def choose_move(
        self,
        board: chess.Board,
        level: AlphaZeroLevel,
        *,
        time_left: Optional[float] = None,
        cancel: Optional[Cancel] = None,
        progress: Optional[Progress] = None,
    ) -> EngineMove:
        if self.model is None:
            self.load()

        max_seconds = level.max_seconds
        if time_left is not None:
            max_seconds = max(0.15, min(max_seconds, time_left / 12.0))

        with self._lock:
            if level.simulations <= 0:
                return self._network_only(board)

            batch = 16 if self.device == "cuda" else 8
            result = search(
                board,
                self._evaluate,
                level.simulations,
                batch_size=batch,
                max_seconds=max_seconds,
                cancel=cancel,
                progress=progress,
            )

        root = result.root
        if not root.children:
            raise EngineUnavailable("SONOX found no legal move.")

        visited = [c for c in root.children if c.n > 0]
        if not visited:                        # cancelled before any simulation finished
            visited = sorted(root.children, key=lambda c: c.prior, reverse=True)[:1]
            candidates = [(c.move, c.prior, root.value) for c in visited]
        else:
            candidates = [(c.move, float(c.n), -c.w / c.n) for c in visited]
        root_q = root.value                    # mover's POV, in [-1, 1]
        move = pick_move(board, candidates, root_q)
        win = (root_q + 1.0) / 2.0 * 100.0
        info = f"{result.simulations} sims - {win:.0f}% win estimate"
        return EngineMove(move, info)

    def _network_only(self, board: chess.Board) -> EngineMove:
        logits, values = self._evaluate([board])
        pairs = legal_moves_with_indices(board)
        if not pairs:
            raise EngineUnavailable("SONOX found no legal move.")
        idx = np.fromiter((i for _, i in pairs), dtype=np.int64, count=len(pairs))
        l = logits[0][idx].astype(np.float64)
        l -= l.max()
        p = np.exp(l)
        p /= p.sum()
        root_q = float(values[0])
        candidates = [(mv, float(pr), root_q) for (mv, _), pr in zip(pairs, p)]
        move = pick_move(board, candidates, root_q)
        win = (root_q + 1.0) / 2.0 * 100.0
        return EngineMove(move, f"network only - {win:.0f}% win estimate")

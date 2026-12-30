"""Bounded, local PGN inspection and reproducible whole-game export. No training."""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import random
from collections import Counter, defaultdict

import chess
import chess.pgn
from pydantic import BaseModel, Field, model_validator

MAX_BYTES = 512 * 1024
MAX_GAMES = 250
MAX_PLIES = 1000
RESULTS = ("1-0", "0-1", "1/2-1/2")


class DatasetRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=180)
    sample: str = Field(min_length=1, max_length=4 * ((MAX_BYTES + 2) // 3))
    source_bytes: int = Field(ge=1, le=2**53-1)
    min_rating: int = Field(default=0, ge=0, le=4000)
    max_rating: int = Field(default=4000, ge=0, le=4000)
    min_plies: int = Field(default=1, ge=1, le=MAX_PLIES)
    max_plies: int = Field(default=MAX_PLIES, ge=1, le=MAX_PLIES)
    outcomes: list[str] = Field(default_factory=lambda: list(RESULTS), max_length=3)
    validation_percent: int = Field(default=20, ge=0, le=50)
    seed: int = Field(default=42, ge=0, le=2**31-1)

    @model_validator(mode="after")
    def bounds(self):
        if self.min_rating > self.max_rating or self.min_plies > self.max_plies:
            raise ValueError("Minimum cannot exceed maximum.")
        if not self.outcomes or set(self.outcomes) - set(RESULTS):
            raise ValueError("Choose at least one completed game outcome.")
        if not self.filename.lower().endswith(".pgn"):
            raise ValueError("Choose an uncompressed .pgn file.")
        return self


class SampleVisitor(chess.pgn.GameBuilder):
    """Parse only mainline moves and capture the actual movetext result."""
    def begin_game(self):
        super().begin_game()
        self.results = []
        self.header_results = []
        self.plies = 0
        self.too_long = False
        self.moves_after_result = False

    def visit_header(self, tagname, tagvalue):
        if tagname == "Result":
            self.header_results.append(tagvalue)
        super().visit_header(tagname, tagvalue)

    def begin_variation(self):
        return chess.pgn.SKIP

    def end_variation(self):
        pass

    def visit_nag(self, nag):
        pass

    def visit_comment(self, comment):
        pass

    def visit_result(self, result):
        self.results.append(result)

    def visit_move(self, board, move):
        self.plies += 1
        if self.results:
            self.moves_after_result = True
        if self.plies > MAX_PLIES:
            self.too_long = True
        else:
            super().visit_move(board, move)

    def handle_error(self, error):
        self.game.errors.append(error)

    def result(self):
        return self.game, self.results, self.header_results, self.too_long, self.moves_after_result


def rating(headers, key):
    try:
        val = int(headers.get(key, ""))
        return val if 0 < val <= 4000 else None
    except (ValueError, TypeError):
        return None


def _canonical(game, result, white, black):
    # Export only legal mainline, result, and optional rating metadata, no source identities.
    clean = chess.pgn.Game()
    clean.headers["Result"] = result
    if white is not None:
        clean.headers["WhiteElo"] = str(white)
    if black is not None:
        clean.headers["BlackElo"] = str(black)
    node = clean
    for move in game.mainline_moves():
        node = node.add_variation(move)
    return clean.accept(chess.pgn.StringExporter(headers=True, variations=False, comments=False)) + "\n\n"


def inspect_dataset(request: DatasetRequest, *, force_prefix=False):
    try:
        raw = base64.b64decode(request.sample, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("The PGN sample could not be decoded.") from exc
    if not raw or len(raw) != min(request.source_bytes, MAX_BYTES):
        raise ValueError("Sample length does not match the declared file size.")
    prefix = len(raw) < request.source_bytes or force_prefix
    try:
        # A prefix can end inside a multi-byte UTF-8 character. Ignore only that partial sequence.
        import codecs
        decoder = codecs.getincrementaldecoder("utf-8-sig")("strict")
        content = decoder.decode(raw, final=not prefix)
    except UnicodeDecodeError as exc:
        raise ValueError("Choose a UTF-8 encoded, uncompressed PGN file.") from exc
    if "\x00" in content:
        raise ValueError("This is not a text PGN file.")
    stream = io.StringIO(content)
    exclusions = Counter()
    candidates = defaultdict(list)
    seen = 0
    while seen < MAX_GAMES:
        try:
            parsed = chess.pgn.read_game(stream, Visitor=SampleVisitor)
        except (ValueError, AssertionError, OverflowError) as exc:
            raise ValueError("The PGN parser could not safely inspect this sample.") from exc
        if parsed is None:
            break
        seen += 1
        game, tokens, header_results, too_long, trailing_moves = parsed
        if prefix and stream.tell() >= len(content):
            exclusions["partial_sample_tail"] += 1
            break
        if game.errors or trailing_moves:
            exclusions["parse_error"] += 1
            continue
        if too_long:
            exclusions["too_long"] += 1
            continue
        if len(tokens) != 1 or tokens[0] not in RESULTS:
            exclusions["unfinished_or_missing_result"] += 1
            continue
        if header_results and header_results != [tokens[0]]:
            exclusions["conflicting_result"] += 1
            continue
        board = game.board()
        if type(board) is not chess.Board or board.chess960 or board.fen() != chess.Board().fen():
            exclusions["nonstandard_start"] += 1
            continue
        moves = list(game.mainline_moves())
        if not moves or any(not move for move in moves):
            exclusions["no_legal_moves"] += 1
            continue
        result = tokens[0]
        for move in moves:
            board.push(move)
        actual = board.outcome(claim_draw=False)
        if actual and actual.result() != result:
            exclusions["conflicting_result"] += 1
            continue
        key = hashlib.sha256(" ".join(m.uci() for m in moves).encode()).hexdigest()
        wr, br = rating(game.headers, "WhiteElo"), rating(game.headers, "BlackElo")
        candidates[key].append((game, result, wr, br, len(moves)))

    chosen = []
    for key, records in candidates.items():
        if len({r[1] for r in records}) > 1:
            exclusions["duplicate_result_conflict"] += len(records)
            continue
        # Prefer the first eligible original; never leak identical games across splits.
        eligible = []
        for game, result, wr, br, plies in records:
            if result not in request.outcomes:
                exclusions["outcome_filter"] += 1
            elif not request.min_plies <= plies <= request.max_plies:
                exclusions["length_filter"] += 1
            elif request.min_rating > 0 or request.max_rating < 4000:
                if wr is None or br is None:
                    exclusions["missing_rating"] += 1
                elif not (request.min_rating <= wr <= request.max_rating and request.min_rating <= br <= request.max_rating):
                    exclusions["rating_filter"] += 1
                else:
                    eligible.append((game, result, wr, br, plies))
            else:
                eligible.append((game, result, wr, br, plies))
        if eligible:
            exclusions["duplicate_game"] += len(eligible) - 1
            chosen.append((key, *eligible[0]))

    rng = random.Random(request.seed)
    counters = {"train": Counter(games=0, positions=0), "validation": Counter(games=0, positions=0)}
    outcomes = Counter({r: 0 for r in RESULTS})
    samples = []
    exports = {"clean": [], "train": [], "validation": []}
    for key, game, result, wr, br, plies in chosen:
        target = "validation" if rng.random() < request.validation_percent / 100 else "train"
        counters[target].update(games=1, positions=plies)
        outcomes[result] += 1
        pgn = _canonical(game, result, wr, br)
        exports["clean"].append(pgn)
        exports[target].append(pgn)
        samples.append({"fingerprint": key, "result": result, "white_rating": wr, "black_rating": br,
                        "plies": plies, "partition": target})
    joined = {k: "".join(v) for k, v in exports.items()}
    return {
        "source": {"filename": request.filename, "file_bytes": request.source_bytes,
                   "sample_bytes": len(raw), "sample_sha256": hashlib.sha256(raw).hexdigest(),
                   "prefix_only": prefix, "game_limit_reached": seen == MAX_GAMES and stream.tell() < len(content)},
        "inspected": seen, "eligible": len(chosen), "excluded": seen-len(chosen),
        "exclusions": {key: value for key, value in exclusions.items() if value>0}, "outcomes": dict(outcomes),
        "split": {k: dict(v) for k, v in counters.items()},
        "games": samples, "exports": joined,
        "clean_sha256": hashlib.sha256(joined["clean"].encode()).hexdigest(),
        "settings": request.model_dump(exclude={"sample"}),
        "parser": "python-chess mainline; parseable legal moves and matching declared result; not strict PGN certification",
    }
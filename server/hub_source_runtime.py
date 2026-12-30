"""Public Hub row adapter, also embedded in generated notebooks. No network on import."""
from __future__ import annotations

import hashlib
import io
import re

import chess
import chess.pgn

HUB_RESULTS=("1-0","0-1","1/2-1/2")
HUB_ROW_BYTES=256*1024


def hub_row_pgn(row,source):
    """Translate either a complete PGN column or moves + declared result/ratings."""
    value=row.get(source["pgn_column"])
    if not isinstance(value,str) or not value.strip() or len(value.encode("utf-8"))>HUB_ROW_BYTES:
        return None
    if source["layout"]=="pgn":
        return value.strip()+"\n\n"
    result=row.get(source["result_column"])
    if result not in HUB_RESULTS:
        return None
    # Movetext is not allowed to supply competing headers.
    if any(line.lstrip().startswith("[") for line in value.splitlines()):
        return None
    tags=[f'[Result "{result}"]']
    for key,field in (("WhiteElo","white_rating_column"),("BlackElo","black_rating_column")):
        rating=row.get(source.get(field,""))
        try:
            if type(rating) is bool or isinstance(rating,float) and not rating.is_integer():continue
            n=int(rating)
            if 0<n<=4000:tags.append(f'[{key} "{n}"]')
        except (TypeError,ValueError,OverflowError):pass
    moves=value.strip()
    # Some indexed data stores separate result field without terminal result token.
    # If movetext already declares a result, preserve it for parser contradiction checks.
    if not re.search(r"(?:1-0|0-1|1/2-1/2|\*)\s*$",moves):
        moves+=" "+result
    return "\n".join(tags)+"\n\n"+moves+"\n\n"


class HubGameVisitor(chess.pgn.GameBuilder):
    """Record explicit results and skip annotations/variation trees."""
    def begin_game(self):
        super().begin_game();self.results=[];self.header_results=[];self.plies=0;self.too_long=False;self.trailing=False
    def visit_header(self,tag,value):
        if tag=="Result":self.header_results.append(value)
        super().visit_header(tag,value)
    def begin_variation(self):return chess.pgn.SKIP
    def end_variation(self):pass
    def visit_comment(self,comment):pass
    def visit_nag(self,nag):pass
    def visit_result(self,result):self.results.append(result)
    def visit_move(self,board,move):
        self.plies+=1
        if self.results:self.trailing=True
        if self.plies>1000:self.too_long=True
        else:super().visit_move(board,move)
    def handle_error(self,error):self.game.errors.append(error)
    def result(self):return self.game,self.results,self.header_results,self.too_long,self.trailing


def validate_streamed_game(parsed,source):
    """A single parsed standard game with legal moves and consistent declared result."""
    try:
        if not parsed:return None
        game,results,headers,long,trailing=parsed
        if game.errors or long or trailing or len(results)!=1 or results[0] not in HUB_RESULTS:return None
        result=results[0]
        if headers and headers!=[result]:return None
        if result not in source["outcomes"]:return None
        board=game.board()
        if type(board) is not chess.Board or board.chess960 or board.fen()!=chess.Board().fen():return None
        moves=list(game.mainline_moves())
        if not source["min_plies"]<=len(moves)<=source["max_plies"] or any(not m for m in moves):return None
        if source["min_rating"]>0 or source["max_rating"]<4000:
            for key in ("WhiteElo","BlackElo"):
                try:r=int(game.headers.get(key,""))
                except (ValueError,TypeError):return None
                if not 0<r<=4000 or not source["min_rating"]<=r<=source["max_rating"]:return None
        for move in moves:board.push(move)
        actual=board.outcome(claim_draw=False)
        if actual and actual.result()!=result:return None
        return moves,result
    except (ValueError,AssertionError,OverflowError):return None


def hub_eligible_game(pgn_text,source):
    """One complete game per API row; reject additional concatenated games."""
    stream=io.StringIO(pgn_text)
    try:
        parsed=chess.pgn.read_game(stream,Visitor=HubGameVisitor)
        if not parsed or stream.read().strip():return None
        return validate_streamed_game(parsed,source)
    except (ValueError,AssertionError,OverflowError):return None

def iter_hub_rows(source,loader=None):
    """Use the supported library's streaming mode; no full dataset download request."""
    options={"split":source["split"],"revision":source["revision"],"streaming":True,"token":False}
    if loader is None:
        try:
            import datasets
            import inspect
            from pathlib import Path
            loader=datasets.load_dataset
        except ImportError as exc:
            raise RuntimeError("Install the optional Hugging Face datasets package in your training environment to stream this source.") from exc
        if Path(source["repo"]).exists():
            raise ValueError("A local directory shadows the selected public repository. Rename it before streaming.")
        # Datasets 3.x permits an explicit opt-out of repository scripts.
        # Datasets 4.x removed support for dataset scripts and the parameter.
        if "trust_remote_code" in inspect.signature(loader).parameters:
            options["trust_remote_code"]=False
        elif int(datasets.__version__.split(".")[0])<4:
            raise RuntimeError("Use a supported datasets version that disables repository code execution.")
    else:
        options["trust_remote_code"]=False  # controlled test loader
    rows=loader(source["repo"],source["config"],**options)
    # islice consumes at most the requested number of rows.
    from itertools import islice
    yield from islice(rows,source["max_rows"])


def iter_hub_eligible_games(source,loader=None):
    for row in iter_hub_rows(source,loader):
        pgn=hub_row_pgn(row,source)
        if pgn is None:continue
        parsed=hub_eligible_game(pgn,source)
        if parsed is not None:yield parsed


def encode_streamed_games(games,source,limit):
    """Bound encoded positions; deterministic game grouping across direct and Hub streams."""
    train=[];valid=[];seen={}
    for moves,result in games:
        key=hashlib.sha256(" ".join(m.uci() for m in moves).encode()).hexdigest()
        if key in seen:
            if seen[key]!=result:
                raise ValueError("Identical streamed move sequence has conflicting outcomes. Inspect and clean the source before training.")
            continue
        seen[key]=result
        split_hash=hashlib.sha256((str(source["split_seed"])+":"+key).encode()).digest()
        held=int.from_bytes(split_hash[:8],"big") < (2**64)*source["validation_percent"]//100
        target=valid if held else train
        board=chess.Board()
        for move in moves:
            idx=move_to_index(move,board)
            if idx is not None:target.append((encode_board(board),idx,result_value(result,board.turn)))
            board.push(move)
            if len(train)+len(valid)>=limit:break
        if len(train)+len(valid)>=limit:break
    if not train:raise ValueError("Stream returned no eligible training positions. Review the source, filters and input limit.")
    if source["validation_percent"] and not valid:
        raise ValueError("Stream returned no validation positions. Increase the game/row and position limits or adjust the split.")
    return train,valid


def hub_pgn_samples(source,limit,loader=None):
    """Bounded in-memory encoded positions from a public streamed Hub dataset."""
    games=iter_hub_eligible_games(source,loader)
    try:return encode_streamed_games(games,source,limit)
    finally:games.close()
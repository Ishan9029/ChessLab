"""No-code training workflow spec and portable Jupyter notebook export, never execute notebooks."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from server.graph_studio import Graph, analyze, default_params

ROOT=Path(__file__).resolve().parents[1]


def num(label,default,low,high,step=1):
    return {"label":label,"type":"number","default":default,"min":low,"max":high,"step":step}


def string(label,default,maxlen=300):
    return {"label":label,"type":"text","default":default,"max":maxlen}


def select(label,default,options):
    return {"label":label,"type":"select","default":default,"options":options}


def stage(label,desc,fields):return {"label":label,"description":desc,"fields":fields}


COMMON={"epochs":num("Epochs",1,1,100),"batch_size":num("Batch size",64,1,2048),
        "learning_rate":num("Learning rate",0.001,0.000001,1,0.0001),
        "weight_decay":num("Weight decay",0.0001,0,1,0.0001),
        "optimizer":select("Optimizer","adamw",["adamw","sgd"])}
STAGES={
 "supervised":stage("Supervised learning","Learn from recorded chess moves and game outcomes. Keep complete games separate for training and validation.",{"pgn_path":string("Local chess-game file (.pgn)","lichess.pgn"),"max_positions":num("Maximum training positions",10000,10,200000),"validation_percent":num("Validation games (%)",15,0,50),**COMMON}),
 "selfplay":stage("Self-play reinforcement learning","Play games against the model itself using Monte Carlo tree search (MCTS). Learn from search choices and finished outcomes; exclude games stopped by the move limit.",
 {"iterations":num("Iterations",1,1,1000),"games_per_iteration":num("Games / iteration",4,1,5000),"simulations":num("Tree-search simulations per move (MCTS)",32,1,4096),"cpuct":num("Search exploration (cPUCT)",1.5,0.1,10,0.1),"root_noise":num("Exploration noise at first search step",0.25,0,1,0.05),"max_plies":num("Game limit (half-moves)",200,20,600),"temperature_plies":num("Exploration duration (half-moves)",40,0,600),"replay_capacity":num("Replay position capacity",10000,10,200000),**COMMON}),
 "evaluate":stage("Held-out evaluation","Measure correct move predictions and position-value error on previously held-out games. Not a chess rating.",{"batch_size":num("Batch size",64,1,2048)}),
 "checkpoint":stage("Save checkpoint","Save model, workflow and recorded metrics in a unique run directory.",{"label":string("Checkpoint label","checkpoint",60)}),
}


class TrainingStage(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    id:str=Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")
    kind:str=Field(max_length=30)
    params:dict[str,int|float|str|bool]=Field(default_factory=dict,max_length=20)


class TrainingArchitecture(BaseModel):
    model_config=ConfigDict(extra="forbid")
    kind:Literal["sonox","graph"]="sonox"
    channels:int=Field(default=64,ge=16,le=256,multiple_of=16,strict=True)
    blocks:int=Field(default=4,ge=0,le=24,strict=True)
    graph:Graph|None=None


class Workflow(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    schema_version:Literal[1]=1
    name:str=Field(default="My chess model",min_length=1,max_length=80)
    seed:int=Field(default=42,ge=0,le=2147483647,strict=True)
    device:Literal["auto","cpu","cuda"]="auto"
    output_dir:str=Field(default="chesslab_runs",min_length=1,max_length=300)
    start_checkpoint:str=Field(default="",max_length=300)
    architecture:TrainingArchitecture=Field(default_factory=TrainingArchitecture)
    stages:list[TrainingStage]=Field(default_factory=list,max_length=20)


def defaults(kind):return {k:v["default"] for k,v in STAGES[kind]["fields"].items()}


def preset(kinds,name):
    return Workflow(name=name,stages=[TrainingStage(id=f"s{i+1}",kind=k,params=defaults(k)) for i,k in enumerate(kinds)]).model_dump(mode="json")


PRESETS=[
 {"id":"mixed","label":"Human games, then self-play","description":"Supervised learning, held-out evaluation, self-play and checkpoints.", "workflow":preset(["supervised","evaluate","checkpoint","selfplay","checkpoint"],"Supervised then self-play")},
 {"id":"zero","label":"Self-play from scratch","description":"Random initialization and MCTS self-play, without human data.", "workflow":preset(["selfplay","checkpoint"],"Self-play from zero")},
 {"id":"supervised","label":"Learn from recorded games only","description":"Learn on PGN games, hold out games for evaluation, save weights.", "workflow":preset(["supervised","evaluate","checkpoint"],"Supervised experiment")},
]


def validate_workflow(workflow):
    errors=[];warnings=[]
    a=workflow.architecture
    compiled=None
    has_value=True
    if a.kind=="graph":
        if not a.graph:errors.append("Select a graph architecture.")
        else:
            report=analyze(a.graph)
            if not report["valid"]:errors.append("Resolve architecture validation errors before notebook export.")
            else:
                inputs=[n for n in a.graph.nodes if n.kind=="input"]
                policy=[x for x in report["outputs"] if x["role"]=="policy"]
                value=[x for x in report["outputs"] if x["role"]=="value"]
                if len(inputs)!=1 or report["nodes"][inputs[0].id]["shape"]!=[19,8,8]:errors.append("This training adapter needs one 19 × 8 × 8 input.")
                if len(policy)!=1 or policy[0]["shape"]!=[4672]:errors.append("Provide exactly one policy output of 4672 raw logits.")
                if len(value)>1 or value and value[0]["shape"]!=[1]:errors.append("Value head must be absent or one scalar [1].")
                has_value=len(value)==1
                nodes={n.id:n for n in a.graph.nodes}
                if len(policy)==1:
                    src=nodes[nodes[policy[0]["id"]].inputs[0]]
                    if src.kind=="softmax":errors.append("The policy output must be raw logits, not Softmax.")
                if any(n.kind=="embedding" for n in a.graph.nodes):errors.append("Embedding requires an integer-token adapter; the current trainer uses board planes.")
                bounded=bool(value and nodes[nodes[value[0]["id"]].inputs[0]].kind=="tanh")
                compiled={"nodes":[{**n.model_dump(mode="json"),"params":{**default_params(n.kind),**n.params}} for n in sorted(a.graph.nodes,key=lambda x:report["nodes"][x.id]["depth"])],
                          "analysis":report,"bounded_value":bounded}
    ids=set();stages=[];has_sl=False;heldout=False;trained=False
    for stage in workflow.stages:
        if stage.id in ids:errors.append("Duplicate stage ID: "+stage.id)
        ids.add(stage.id)
        if stage.kind not in STAGES:errors.append("Unsupported stage: "+stage.kind);continue
        fields=STAGES[stage.kind]["fields"];p={**defaults(stage.kind),**stage.params}
        if set(p)-set(fields):errors.append("Unknown settings for "+stage.kind)
        for key,field in fields.items():
            v=p[key]
            if field["type"]=="number":
                if type(v) not in (int,float) or not field["min"]<=v<=field["max"] or (field["step"]==1 and type(v) is not int):
                    errors.append(f"{stage.kind}: {field['label']} is outside its range.")
            if field["type"]=="text" and (not isinstance(v,str) or not v.strip() or len(v)>field["max"]):
                errors.append(f"{stage.kind}: invalid {field['label']}.")
            if field["type"]=="select" and v not in field["options"]:errors.append(f"{stage.kind}: invalid {field['label']}.")
        if stage.kind=="supervised":
            has_sl=trained=True;heldout=type(p.get("validation_percent")) is int and p["validation_percent"]>0
        if stage.kind=="selfplay":
            trained=True
            if not has_value:errors.append("MCTS self-play requires a scalar value head.")
            if type(p["temperature_plies"]) is int and type(p["max_plies"]) is int and p["temperature_plies"]>p["max_plies"]:errors.append("Temperature plies cannot exceed the max-ply cap.")
        if stage.kind=="evaluate" and not heldout:errors.append("Held-out evaluation needs a previous supervised stage with validation games.")
        if stage.kind=="checkpoint" and not trained and not workflow.start_checkpoint:warnings.append("A checkpoint before learning saves randomly initialized weights.")
        stages.append({"id":stage.id,"kind":stage.kind,"params":p})
    if not trained:errors.append("Add at least one supervised or self-play learning stage.")
    if not any(x.kind=="checkpoint" for x in workflow.stages):warnings.append("A final checkpoint will be written automatically.")
    if any(s.kind=="selfplay" for s in workflow.stages):warnings.append("Self-play is compute intensive. Start with small experiments; truncated games are excluded.")
    if workflow.start_checkpoint:warnings.append("The notebook loads only a trusted, compatible local checkpoint with weights_only=True.")
    return {"valid":not errors,"errors":errors,"warnings":warnings,"stages":stages,"compiled":compiled}


def cell(kind,source,id):
    result={"cell_type":kind,"id":id,"metadata":{"chesslab_generated":True},"source":source.splitlines(keepends=True)}
    if kind=="code":result.update(execution_count=None,outputs=[])
    return result


def export_notebook(workflow):
    report=validate_workflow(workflow)
    if not report["valid"]:raise ValueError("; ".join(report["errors"]))
    config=workflow.model_dump(mode="json")
    config["stages"]=report["stages"]
    if config["architecture"]["kind"]=="graph":
        config["architecture"]["compiled"]=report["compiled"]
        config["architecture"]["bounded_value"]=report["compiled"]["bounded_value"]
    cells=[]
    cells.append(cell("markdown","# ChessLab training workflow\n\nGenerated from a no-code design. Review settings, install Python dependencies yourself (PyTorch, python-chess, NumPy), supply a decompressed local standard-chess PGN from https://database.lichess.org/ if using supervised learning, then set RUN_TRAINING = True and run cells in order. No training has been executed by ChessLab. Models use the SONOX 19-plane / 4672-move adapter. The reference losses supervise policy and optional scalar value only; auxiliary outputs have no separate loss in this trainer. Graph topology may differ but must satisfy this adapter. Held-out accuracy is not Elo; truncated self-play games are excluded. This is a readable reference trainer, not an optimized distributed training system.", "intro"))
    cells.append(cell("code","import json\nRUN_TRAINING = False  # Review the workflow, then explicitly set True when ready.\nCONFIG = json.loads("+repr(json.dumps(config,ensure_ascii=False))+")\nprint('Workflow:',CONFIG['name'],'Enabled:',RUN_TRAINING)","config"))
    cells.append(cell("code",(ROOT/"core"/"engine"/"alphazero"/"encoding.py").read_text(encoding="utf-8"),"encoding"))
    cells.append(cell("code",(ROOT/"core"/"engine"/"alphazero"/"model.py").read_text(encoding="utf-8"),"sonox"))
    cells.append(cell("code",(ROOT/"server"/"notebook_runtime.py").read_text(encoding="utf-8"),"runtime"))
    cells.append(cell("code","run = TrainingRun(CONFIG) if RUN_TRAINING else None\nif run is None: print('Training disabled. Set RUN_TRAINING=True in config when ready.')","initialize"))
    for i,s in enumerate(report["stages"]):
        label=STAGES[s["kind"]]["label"]
        cells.append(cell("markdown",f"## Stage {i+1}: {label}\n{STAGES[s['kind']]['description']}",f"stage-{i+1}-note"))
        cells.append(cell("code",f"if RUN_TRAINING:\n    run.{s['kind']}(CONFIG['stages'][{i}]['params'])\nelse:\n    print('Skipped: {label}')",f"stage-{i+1}"))
    cells.append(cell("code","if RUN_TRAINING:\n    run.checkpoint({'label':'final'})\n    print('Run directory:',run.output)\nelse:\n    print('No training executed.')","final"))
    meta=workflow.model_dump(mode="json")
    source_hash={c["id"]:hashlib.sha256("".join(c["source"]).encode()).hexdigest() for c in cells}
    return {"cells":cells,"metadata":{"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},
     "language_info":{"name":"python","file_extension":".py","mimetype":"text/x-python"},
     "chesslab_training":{"schema_version":1,"workflow":meta,"generated_cell_hashes":source_hash}},"nbformat":4,"nbformat_minor":5}

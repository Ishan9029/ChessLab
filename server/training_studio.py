"""No-code training workflow spec and portable Jupyter notebook export, never execute notebooks."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from server.graph_studio import Graph, analyze, default_params
from server.hub_source import HubSource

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


class DatasetBinding(BaseModel):
    """Metadata for an exact inspected, cleaned local PGN; never a server-side path."""
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    schema_version:Literal[1]=1
    source_filename:str=Field(min_length=1,max_length=180)
    source_sample_sha256:str=Field(pattern=r"^[a-f0-9]{64}$")
    cleaned_sha256:str=Field(pattern=r"^[a-f0-9]{64}$")
    cleaned_bytes:int=Field(ge=1,le=4*1024*1024,strict=True)
    sample_only:bool
    split_seed:int=Field(ge=0,le=2147483647,strict=True)
    validation_percent:int=Field(ge=0,le=50,strict=True)
    train_games:int=Field(ge=1,le=250,strict=True)
    validation_games:int=Field(ge=0,le=250,strict=True)
    train_positions:int=Field(ge=1,le=200000,strict=True)
    validation_positions:int=Field(ge=0,le=200000,strict=True)

    @model_validator(mode="after")
    def consistent(self):
        if self.train_games+self.validation_games>250:
            raise ValueError("Linked sample exceeds the supported game limit.")
        if self.train_positions+self.validation_positions>200000:
            raise ValueError("Linked sample exceeds the supported notebook position limit.")
        if self.train_positions<self.train_games or self.validation_positions<self.validation_games:
            raise ValueError("Linked game and position counts do not agree.")
        if self.validation_percent:
            if not self.validation_games or not self.validation_positions:
                raise ValueError("Choose a split containing validation games before linking.")
        elif self.validation_games or self.validation_positions:
            raise ValueError("A zero-percent validation split cannot contain validation games.")
        return self

class TrainingStage(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    id:str=Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")
    kind:str=Field(max_length=30)
    params:dict[str,int|float|str|bool]=Field(default_factory=dict,max_length=20)
    dataset_binding:DatasetBinding|None=None
    hub_source:HubSource|None=None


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
        if (stage.dataset_binding or stage.hub_source) and stage.kind!="supervised":errors.append("A dataset source can only be linked to supervised learning.")
        if stage.dataset_binding and stage.hub_source:errors.append("Choose either the exact cleaned PGN or a streamed Hub source, not both.")
        if stage.kind=="supervised":
            has_sl=trained=True;heldout=type(p.get("validation_percent")) is int and p["validation_percent"]>0
            hub=stage.hub_source
            if hub:
                if p.get("validation_percent")!=hub.validation_percent:errors.append("The streamed dataset has a different validation percentage. Restore its setting or unlink the source.")
                warnings.append("Hub streaming requires the optional datasets package in your notebook environment and public internet access. The reference trainer buffers up to its configured position limit.")
                if hub.revision=="main":warnings.append("The Hub main revision may change. Pin a dataset commit SHA for stable source identity.")
            binding=stage.dataset_binding
            if binding:
                if p.get("validation_percent")!=binding.validation_percent:errors.append("The linked dataset has a different validation percentage. Restore its setting or unlink the dataset.")
                limit=p.get("max_positions")
                if type(limit) is not int or limit<binding.train_positions+binding.validation_positions:errors.append("The position limit is below the linked dataset size. Increase the limit or unlink the dataset.")
                if not isinstance(p.get("pgn_path"),str) or not p["pgn_path"].lower().endswith(".pgn"):errors.append("Choose the downloaded cleaned .pgn file for the linked dataset.")
                warnings.append("Linked data integrity is verified inside your notebook before training. Its split seed is independent of the model training seed.")
        if stage.kind=="selfplay":
            trained=True
            if not has_value:errors.append("MCTS self-play requires a scalar value head.")
            if type(p["temperature_plies"]) is int and type(p["max_plies"]) is int and p["temperature_plies"]>p["max_plies"]:errors.append("Temperature plies cannot exceed the max-ply cap.")
        if stage.kind=="evaluate" and not heldout:errors.append("Held-out evaluation needs a previous supervised stage with validation games.")
        if stage.kind=="checkpoint" and not trained and not workflow.start_checkpoint:warnings.append("A checkpoint before learning saves randomly initialized weights.")
        stages.append({"id":stage.id,"kind":stage.kind,"params":p,**({"dataset_binding":stage.dataset_binding.model_dump(mode="json")} if stage.dataset_binding else {}),**({"hub_source":stage.hub_source.model_dump(mode="json")} if stage.hub_source else {})})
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
    cells.append(cell("markdown","# ChessLab training workflow\n\nGenerated from a no-code design. Review settings, install Python dependencies yourself (PyTorch, python-chess, NumPy), supply a decompressed local standard-chess PGN from https://database.lichess.org/ if using supervised learning, or place the exact cleaned PGN linked from Data in your notebook directory, then set RUN_TRAINING = True and run cells in order. For a linked public Hugging Face source, install the optional datasets package in your training environment; the notebook streams rows only after you enable training, with no repository code execution or credentials. No training has been executed by ChessLab. Models use the SONOX 19-plane / 4672-move adapter. The reference losses supervise policy and optional scalar value only; auxiliary outputs have no separate loss in this trainer. Graph topology may differ but must satisfy this adapter. Held-out accuracy is not Elo; truncated self-play games are excluded. This is a readable reference trainer, not an optimized distributed training system.", "intro"))
    cells.append(cell("code","import json\nRUN_TRAINING = False  # Review the workflow, then explicitly set True when ready.\nCONFIG = json.loads("+repr(json.dumps(config,ensure_ascii=False))+")\nprint('Workflow:',CONFIG['name'],'Enabled:',RUN_TRAINING)","config"))
    cells.append(cell("code",(ROOT/"core"/"engine"/"alphazero"/"encoding.py").read_text(encoding="utf-8"),"encoding"))
    cells.append(cell("code",(ROOT/"core"/"engine"/"alphazero"/"model.py").read_text(encoding="utf-8"),"sonox"))
    cells.append(cell("code",(ROOT/"server"/"hub_source_runtime.py").read_text(encoding="utf-8"),"hub-source-runtime"))
    cells.append(cell("code",(ROOT/"server"/"notebook_runtime.py").read_text(encoding="utf-8"),"runtime"))
    cells.append(cell("code","if RUN_TRAINING:\n    verify_linked_datasets(CONFIG)\nelse:\n    print('Dataset file preflight disabled with training.')","dataset-preflight"))
    cells.append(cell("code","run = TrainingRun(CONFIG) if RUN_TRAINING else None\nif run is None: print('Training disabled. Set RUN_TRAINING=True in config when ready.')","initialize"))
    for i,s in enumerate(report["stages"]):
        label=STAGES[s["kind"]]["label"]
        cells.append(cell("markdown",f"## Stage {i+1}: {label}\n{STAGES[s['kind']]['description']}",f"stage-{i+1}-note"))
        args=f"CONFIG['stages'][{i}]['params']"
        if s["kind"]=="supervised":args+=f", CONFIG['stages'][{i}].get('dataset_binding'), CONFIG['stages'][{i}].get('hub_source')"
        cells.append(cell("code",f"if RUN_TRAINING:\n    run.{s['kind']}({args})\nelse:\n    print('Skipped: {label}')",f"stage-{i+1}"))
    cells.append(cell("code","if RUN_TRAINING:\n    run.checkpoint({'label':'final'})\n    print('Run directory:',run.output)\nelse:\n    print('No training executed.')","final"))
    meta=workflow.model_dump(mode="json")
    source_hash={c["id"]:hashlib.sha256("".join(c["source"]).encode()).hexdigest() for c in cells}
    return {"cells":cells,"metadata":{"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},
     "language_info":{"name":"python","file_extension":".py","mimetype":"text/x-python"},
     "chesslab_training":{"schema_version":1,"workflow":meta,"generated_cell_hashes":source_hash}},"nbformat":4,"nbformat_minor":5}

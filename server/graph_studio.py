"""Extensible declarative architecture graphs. Shape inference only, no model execution."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from math import prod
from pathlib import Path
from uuid import UUID, uuid4
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


def integer(label, default, low=1, high=4096):
    return {"label":label,"type":"int","default":default,"min":low,"max":high}


def dims(label, default):
    return {"label":label,"type":"dims","default":default,"min":1,"max":65536}


def choice(label, default, values):
    return {"label":label,"type":"choice","default":default,"values":values}


def flag(label, default=True):
    return {"label":label,"type":"bool","default":default}


def op(label, group, inputs, description, **fields):
    return {"label":label,"group":group,"inputs":inputs,"description":description,"fields":fields}


OPERATORS = {
    "input":op("Model input","Sources",0,"Define the numbers coming into the model: board features, a flat vector or a sequence. The batch dimension is not included.",shape=dims("Shape",[19,8,8])),
    "conv2d":op("2D convolution","Spatial",1,"Learn patterns on a board grid using filters. Channels are feature maps; kernel, stride and padding control how filters move across the board.",channels=integer("Output channels",64,1,2048),kernel=integer("Kernel",3,1,15),stride=integer("Stride",1,1,8),padding=integer("Padding",1,0,14),bias=flag("Bias",False)),
    "residual":op("Residual blocks","Spatial",1,"Stack convolution blocks with skip connections, allowing deep networks to pass earlier features forward.",blocks=integer("Blocks",4,1,64)),
    "se":op("Channel attention (SE)","Spatial",1,"Learn how much to emphasize each feature map using squeeze-and-excitation weighting.",hidden=integer("Bottleneck channels",16,1,2048)),
    "maxpool":op("Max pooling","Spatial",1,"Shrink feature maps by keeping the largest response in each window.",kernel=integer("Kernel",2,1,15),stride=integer("Stride",2,1,8),padding=integer("Padding",0,0,7)),
    "avgpool":op("Average pooling","Spatial",1,"Shrink feature maps by averaging each window.",kernel=integer("Kernel",2,1,15),stride=integer("Stride",2,1,8),padding=integer("Padding",0,0,7)),
    "global_avg":op("Global average pooling","Spatial",1,"Average each entire feature map into one number per channel."),
    "embedding":op("Embedding","Sequence",1,"Maps integer token indices [tokens] to learned [tokens,features]. Requires a compatible integer input adapter.",vocab=integer("Vocabulary",256,2,65536),features=integer("Embedding width",128,1,2048)),
    "dense":op("Dense (fully connected)","Core",1,"Combine input features with learned weights to produce the chosen number of output features.",units=integer("Output features",256,1,65536),bias=flag("Bias")),
    "flatten":op("Flatten","Core",1,"Flatten all nonbatch axes into a vector."),
    "reshape":op("Reshape","Core",1,"Change shape without changing the number of elements.",shape=dims("Target shape",[64,19])),
    "transpose":op("Swap axes","Core",1,"Exchange two nonbatch axes.",axis_a=integer("First axis",0,0,3),axis_b=integer("Second axis",1,0,3)),
    "dropout":op("Dropout","Core",1,"Training-time random masking; no trainable parameters.",percent=integer("Drop percentage",10,0,95)),
    "relu":op("ReLU","Activation",1,"Rectified linear unit: keeps positive values, replaces negative values with zero."),
    "gelu":op("GELU","Activation",1,"A smooth nonlinear activation commonly used in transformers."),
    "tanh":op("Tanh","Activation",1,"Smooth activation in [-1,1]."),
    "sigmoid":op("Sigmoid","Activation",1,"Logistic activation in [0,1]."),
    "softmax":op("Softmax","Activation",1,"Convert scores along a chosen dimension into probabilities. Legal chess moves still require a separate mask.",axis=integer("Axis",0,0,3)),
    "batchnorm2d":op("BatchNorm 2D","Normalization",1,"Affine normalization of channels in [C,H,W]."),
    "layernorm":op("LayerNorm","Normalization",1,"Affine normalization over the final dimension."),
    "add":op("Add / skip merge","Connections","many","Elementwise sum of two or more identical shapes."),
    "multiply":op("Multiply / gates","Connections","many","Elementwise multiplication with standard trailing-axis broadcasting."),
    "concat":op("Concatenate","Connections","many","Join tensors on the selected axis; order follows connections.",axis=integer("Axis",0,0,3)),
    "attention":op("Self-attention","Sequence",1,"Let board squares or sequence elements learn relationships with other elements using multiple attention heads.",heads=integer("Heads",8,1,64)),
    "transformer":op("Transformer encoder","Sequence",1,"Combine attention and feedforward layers to learn relationships across board tokens or history.",heads=integer("Heads",8,1,64),ff=integer("Feedforward width",512,1,8192),layers=integer("Encoder layers",4,1,64)),
    "rnn":op("Simple recurrent network (RNN)","Sequence",1,"Process a sequence in order and carry a hidden state between steps.",hidden=integer("Hidden size",128,1,2048),layers=integer("Layers",1,1,8)),
    "gru":op("Gated recurrent unit (GRU)","Sequence",1,"Process ordered sequences with learned gates that control retained information.",hidden=integer("Hidden size",128,1,2048),layers=integer("Layers",1,1,8)),
    "lstm":op("Long short-term memory (LSTM)","Sequence",1,"Use memory cells and gates to learn longer-range sequence dependencies.",hidden=integer("Hidden size",128,1,2048),layers=integer("Layers",1,1,8)),
    "token_mean":op("Mean over tokens","Sequence",1,"Reduce [tokens,features] to a feature vector."),
    "last_token":op("Last token","Sequence",1,"Return the final sequence step."),
    "output":op("Model output","Heads",1,"Choose what the model predicts: move scores, position value, win/draw/loss, or another output. A chess adapter interprets it.",role=choice("Output purpose","custom",["custom","policy","value","wdl","material","moves_left","embedding"])),
}


def default_params(kind):
    return {k:v["default"] for k,v in OPERATORS[kind]["fields"].items()}


class Node(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    id: str=Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")
    kind: str=Field(max_length=30)
    label: str=Field(default="",max_length=80)
    inputs: list[str]=Field(default_factory=list,max_length=16)
    params: dict[str,int|bool|str|list[int]]=Field(default_factory=dict,max_length=12)


class Point(BaseModel):
    model_config=ConfigDict(extra="forbid")
    x: int=Field(ge=0,le=20000,strict=True)
    y: int=Field(ge=0,le=20000,strict=True)


class Graph(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    name: str=Field(min_length=1,max_length=80)
    schema_version: Literal[1]=1
    family: Literal["freeform-graph-v1"]="freeform-graph-v1"
    nodes: list[Node]=Field(max_length=100)
    layout: dict[str,Point]=Field(default_factory=dict,max_length=100)
    parent_id: UUID|None=None


def parameters(node):
    opdef=OPERATORS.get(node.kind)
    if opdef is None:raise ValueError("Unsupported operator: "+node.kind)
    fields=opdef["fields"]
    if set(node.params)-set(fields):raise ValueError("Unknown parameter for "+node.kind)
    p={**default_params(node.kind),**node.params}
    for key,field in fields.items():
        value=p[key]
        typ=field["type"]
        if typ=="int" and (type(value) is not int or not field["min"]<=value<=field["max"]):
            raise ValueError(f"{field['label']} must be an integer {field['min']}–{field['max']}")
        if typ=="bool" and type(value) is not bool:raise ValueError(field["label"]+" must be true or false")
        if typ=="choice" and value not in field["values"]:raise ValueError("Invalid "+field["label"])
        if typ=="dims" and (not isinstance(value,list) or not 1<=len(value)<=4 or any(type(d) is not int or not 1<=d<=65536 for d in value)):
            raise ValueError("Shape must have 1–4 positive dimensions, each at most 65,536")
    return p


def infer(node, incoming):
    p=parameters(node)
    kind=node.kind
    required=OPERATORS[kind]["inputs"]
    if required=="many":
        if len(incoming)<2:raise ValueError("Connect at least two inputs")
    elif len(incoming)!=required:raise ValueError(f"Connect exactly {required} input(s)")
    if kind=="input":
        return tuple(p["shape"]),0
    shape=incoming[0]
    count=0
    if kind in ("conv2d","maxpool","avgpool","residual","se","global_avg","batchnorm2d"):
        if len(shape)!=3:raise ValueError("Requires [channels, height, width]")
        c,h,w=shape
        if kind in ("conv2d","maxpool","avgpool"):
            k,s,pad=p["kernel"],p["stride"],p["padding"]
            oh,ow=(h+2*pad-k)//s+1,(w+2*pad-k)//s+1
            if min(oh,ow)<1:raise ValueError("Kernel/stride/padding gives an empty output")
            if kind in ("maxpool","avgpool") and pad>k//2:raise ValueError("Pooling padding must be at most half kernel")
            channels=p["channels"] if kind=="conv2d" else c
            count=channels*(c*k*k+int(p["bias"])) if kind=="conv2d" else 0
            return (channels,oh,ow),count
        if kind=="global_avg":return (c,),0
        if kind=="batchnorm2d":count=2*c
        if kind=="residual":count=p["blocks"]*(18*c*c+4*c)
        if kind=="se":count=c*p["hidden"]*2+p["hidden"]+c
    elif kind=="embedding":
        if len(shape)!=1:raise ValueError("Embedding requires a vector of integer token indices")
        shape=(*shape,p["features"]);count=p["vocab"]*p["features"]
    elif kind=="dense":
        count=p["units"]*(shape[-1]+int(p["bias"]))
        shape=(*shape[:-1],p["units"])
    elif kind=="flatten":shape=(prod(shape),)
    elif kind=="reshape":
        if prod(shape)!=prod(p["shape"]):raise ValueError("Reshape must preserve element count")
        shape=tuple(p["shape"])
    elif kind=="transpose":
        a,b=p["axis_a"],p["axis_b"]
        if max(a,b)>=len(shape):raise ValueError("Axis is outside input rank")
        order=list(shape);order[a],order[b]=order[b],order[a];shape=tuple(order)
    elif kind=="layernorm":count=2*shape[-1]
    elif kind=="softmax" and p["axis"]>=len(shape):raise ValueError("Axis is outside input rank")
    elif kind=="add":
        if any(x!=shape for x in incoming):raise ValueError("Add requires matching input shapes")
    elif kind=="multiply":
        rank=max(map(len,incoming));padded=[(1,)*(rank-len(x))+x for x in incoming]
        shape=tuple(max(axis) for axis in zip(*padded))
        if any(any(v not in (1,shape[i]) for i,v in enumerate(x)) for x in padded):raise ValueError("Multiply inputs cannot be broadcast")
    elif kind=="concat":
        axis=p["axis"]
        if axis>=len(shape) or any(len(x)!=len(shape) or any(x[j]!=shape[j] for j in range(len(shape)) if j!=axis) for x in incoming):
            raise ValueError("Concat inputs must match on all non-concatenated axes")
        shape=tuple(sum(x[j] for x in incoming) if j==axis else shape[j] for j in range(len(shape)))
    elif kind in ("attention","transformer","rnn","gru","lstm","token_mean","last_token"):
        if len(shape)!=2:raise ValueError("Requires [tokens, features]")
        t,d=shape
        if kind in ("token_mean","last_token"):shape=(d,)
        elif kind in ("attention","transformer"):
            if d%p["heads"]!=0:raise ValueError("Feature width must be divisible by attention heads")
            count=4*d*d+4*d
            if kind=="transformer":
                ff=p["ff"];count=p["layers"]*(count+2*d*ff+ff+d+4*d)
        else:
            gates={"rnn":1,"gru":3,"lstm":4}[kind];hidden=p["hidden"]
            count=sum(gates*hidden*((d if i==0 else hidden)+hidden+2) for i in range(p["layers"]))
            shape=(t,hidden)
    return shape,count


def analyze(graph):
    errors=[]
    by_id={}
    for node in graph.nodes:
        if node.id in by_id:errors.append({"node":node.id,"message":"Duplicate node ID"})
        by_id[node.id]=node
    if not graph.nodes:errors.append({"node":None,"message":"Add an input, layers and an output to begin."})
    if not any(n.kind=="input" for n in graph.nodes):errors.append({"node":None,"message":"Add at least one input"})
    if not any(n.kind=="output" for n in graph.nodes):errors.append({"node":None,"message":"Add at least one output"})
    results={};visiting=set();done=set()
    def walk(nid):
        if nid in results:return results[nid]
        if nid in visiting:
            errors.append({"node":nid,"message":"Cycle detected: connections must form a directed acyclic graph"});return None
        if nid not in by_id:return None
        node=by_id[nid]
        visiting.add(nid)
        incoming=[]
        bad=False
        depth=0
        if len(set(node.inputs))<len(node.inputs):
            errors.append({"node":nid,"message":"Duplicate input connection"});bad=True
        for ref in node.inputs:
            item=walk(ref)
            if item is None:
                errors.append({"node":nid,"message":"Missing or invalid upstream node: "+ref});bad=True
            else:
                incoming.append(tuple(item["shape"]));depth=max(depth,item["depth"]+1)
        try:
            if bad:raise ValueError("Resolve upstream connections")
            shape,count=infer(node,incoming)
            if prod(shape)>4_194_304 or max(shape)>65536:
                raise ValueError("Tensor exceeds the design limit (4,194,304 elements; axis ≤65,536)")
            if count>1_000_000_000:raise ValueError("Layer exceeds one billion parameters")
            result={"id":nid,"shape":list(shape),"parameters":count,"depth":depth}
            results[nid]=result
            return result
        except ValueError as exc:
            errors.append({"node":nid,"message":str(exc)});results[nid]=None;return None
        finally:visiting.discard(nid)
    for node in graph.nodes:walk(node.id)
    reachable=set()
    def mark(nid):
        if nid in reachable or nid not in by_id:return
        reachable.add(nid)
        for i in by_id[nid].inputs:mark(i)
    for node in graph.nodes:
        if node.kind=="output":mark(node.id)
    unused=[n.id for n in graph.nodes if n.id not in reachable]
    if unused:errors.append({"node":None,"message":"Connect all nodes to an output or remove unused nodes: "+", ".join(unused)})
    valid=not errors
    total=sum(x["parameters"] for x in results.values() if x)
    canonical={"schema_version":1,"family":graph.family,"nodes":[{"id":n.id,"kind":n.kind,"inputs":n.inputs,"params":{**(default_params(n.kind) if n.kind in OPERATORS else {}),**n.params}} for n in sorted(graph.nodes,key=lambda n:n.id)]}
    fingerprint=hashlib.sha256(json.dumps(canonical,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return {"valid":valid,"errors":errors,"nodes":results,"total_parameters":total if valid else None,
            "partial_parameters":total,"weights_fp32_mib":round(total*4/1024**2,3) if valid else None,"sha256":fingerprint,
            "outputs":[{"id":n.id,"role":n.params.get("role","custom"),"shape":results.get(n.id,{}).get("shape") if results.get(n.id) else None} for n in graph.nodes if n.kind=="output"]}


def n(id,kind,inputs=(),label="",**params):
    return Node(id=id,kind=kind,inputs=list(inputs),label=label,params=params)


def residual_template(name,planes,channels,blocks,policy,wdl=False,se=False):
    nodes=[n("board","input",shape=[planes,8,8]),n("stem","conv2d",["board"],channels=channels),
           n("bn","batchnorm2d",["stem"]),n("relu","relu",["bn"]),n("tower","residual",["relu"],blocks=blocks)]
    trunk="tower"
    if se:
        nodes.append(n("squeeze","se",[trunk],hidden=32));trunk="squeeze"
    nodes += [n("pconv","conv2d",[trunk],channels=32,kernel=1,padding=0,bias=True),
              n("pflat","flatten",["pconv"]),n("policy","dense",["pflat"],units=policy),n("pout","output",["policy"],role="policy"),
              n("vconv","conv2d",[trunk],channels=32,kernel=1,padding=0,bias=True),n("vflat","flatten",["vconv"]),
              n("hidden","dense",["vflat"],units=256),n("act","relu",["hidden"]),n("value","dense",["act"],units=3 if wdl else 1),
              n("vout","output",["value"],role="wdl" if wdl else "value")]
    return Graph(name=name,nodes=nodes)


def templates():
    # Educational and editable starting graphs, not claimed checkpoint replicas.
    sonox=residual_template("SONOX-inspired chess network",19,128,10,4672)
    sonox.nodes += [n("material","dense",["act"],units=1),n("mout","output",["material"],role="material")]
    transformer=Graph(name="Attention-based chess model",nodes=[n("tokens","input",shape=[64,32]),n("project","dense",["tokens"],units=128),
        n("encoder","transformer",["project"],heads=8,ff=512,layers=6),n("aggregate","token_mean",["encoder"]),
        n("policy","dense",["aggregate"],units=1858),n("policy_out","output",["policy"],role="policy"),
        n("value","dense",["aggregate"],units=3),n("value_out","output",["value"],role="wdl")])
    nnue=Graph(name="Compact position evaluator",nodes=[n("features","input",shape=[768]),n("dense1","dense",["features"],units=256),
        n("relu1","relu",["dense1"]),n("dense2","dense",["relu1"],units=32),n("relu2","relu",["dense2"]),
        n("score","dense",["relu2"],units=1),n("value","output",["score"],role="value")])
    lstm=Graph(name="Move-history model",nodes=[n("history","input",shape=[16,128]),n("lstm","lstm",["history"],hidden=128,layers=2),
        n("last","last_token",["lstm"]),n("out","dense",["last"],units=4672),n("policy","output",["out"],role="policy")])
    rows=[
      ("blank","Start from scratch","Build an empty architecture from individual neural network layers.","No prebuilt design",None,Graph(name="New architecture",nodes=[])),
      ("sonox","SONOX-inspired chess network","Predict promising moves and estimate how favorable a position is. An editable design inspired by ChessLab’s own model, not identical to its fixed architecture.","SONOX: residual convolutional network, move and position-value outputs",None,sonox),
      ("alphazero","Move and position predictor","Predict which move to play and how good the position is using a deep network with skip connections. Educational example, not an original trained AlphaZero model.","AlphaZero-inspired residual policy/value network","https://deepmind.google/research/alphazero-and-muzero/",residual_template("Move and position predictor",119,128,10,4672)),
      ("lc0","Win, draw or loss predictor","Predict promising moves and the chances of winning, drawing or losing. Uses a simplified board-feature representation with attention to useful features; not the exact Leela network.","Leela Chess Zero-inspired residual network with win/draw/loss output","https://lczero.org/dev/old/nn/",residual_template("Win, draw or loss predictor",112,128,10,1858,True,True)),
      ("transformer","Attention-based chess model","Learn relationships between board squares using attention layers. A starting design for experimenting with chess transformers, not a replica of Maia-3.","Transformer encoder; inspired by modern chess transformer research","https://github.com/CSSLab/maia3",transformer),
      ("nnue","Compact position evaluator","Produce a numerical position score with a small dense neural network. Explore efficient evaluation; this simplified design does not implement Stockfish's specialized features or incremental updates.","NNUE (efficiently updatable neural network) concept; not exact Stockfish NNUE","https://stockfishchess.org/blog/2020/introducing-nnue-evaluation/",nnue),
      ("recurrent","Move-history model","Use a sequence of encoded previous positions or moves to learn temporal patterns. Experimental blueprint; a history encoder is required before training.","Long short-term memory (LSTM) recurrent network",None,lstm),
    ]
    return [{"id":id,"title":title,"description":desc,"technical_basis":basis,"source":source,"graph":g.model_dump(mode="json")} for id,title,desc,basis,source,g in rows]


class GraphStore:
    def __init__(self,folder:Path):self.folder=Path(folder)
    def get(self,identifier):
        try:identifier=str(UUID(str(identifier)))
        except (ValueError,TypeError):raise KeyError(identifier) from None
        p=self.folder/(identifier+".json")
        if not p.is_file():raise KeyError(identifier)
        return json.loads(p.read_text(encoding="utf-8"))
    def list(self):
        if not self.folder.is_dir():return []
        records=[]
        for p in self.folder.glob("*.json"):
            try:records.append(self.get(p.stem))
            except (KeyError,ValueError,OSError):pass
        return sorted(records,key=lambda r:r["created_at"],reverse=True)
    def save(self,graph):
        parent=self.get(graph.parent_id) if graph.parent_id else None
        identifier=str(uuid4());analysis=analyze(graph)
        record={"id":identifier,"created_at":datetime.now(timezone.utc).isoformat(),"revision":1 if not parent else parent["revision"]+1,
                "graph":graph.model_dump(mode="json"),"analysis":analysis,"status":"validated" if analysis["valid"] else "draft"}
        self.folder.mkdir(parents=True,exist_ok=True)
        path=self.folder/(identifier+".json");tmp=path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record,indent=2,ensure_ascii=False),encoding="utf-8");tmp.replace(path)
        return record

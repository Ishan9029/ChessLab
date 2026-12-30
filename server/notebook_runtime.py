"""Portable runtime embedded in exported notebooks. Importing these definitions does not train."""
from __future__ import annotations

import copy
from collections import deque
from datetime import datetime, timezone
import json
import hashlib
import io
from pathlib import Path
import random
from uuid import uuid4

import chess
import chess.pgn
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F


class GraphResidual(nn.Module):
    def __init__(self,c):
        super().__init__()
        self.net=nn.Sequential(nn.Conv2d(c,c,3,padding=1,bias=False),nn.BatchNorm2d(c),nn.ReLU(),
                               nn.Conv2d(c,c,3,padding=1,bias=False),nn.BatchNorm2d(c))
    def forward(self,x):return F.relu(x+self.net(x))


class GraphSE(nn.Module):
    def __init__(self,c,h):
        super().__init__()
        self.gate=nn.Sequential(nn.Linear(c,h),nn.ReLU(),nn.Linear(h,c),nn.Sigmoid())
    def forward(self,x):return x*self.gate(x.mean(dim=(2,3)))[:,:,None,None]


class GraphNet(nn.Module):
    """Compile the validated declarative graph; no eval, exec or untrusted imports."""
    def __init__(self,compiled):
        super().__init__()
        self.nodes=compiled["nodes"]
        shape={key:record["shape"] for key,record in compiled["analysis"]["nodes"].items()}
        self.layers=nn.ModuleDict()
        for n in self.nodes:
            k,p,i=n["kind"],n["params"],n["inputs"]
            if not i:continue
            s=shape[i[0]];c=s[0];d=s[-1];layer=None
            if k=="conv2d":layer=nn.Conv2d(c,p["channels"],p["kernel"],stride=p["stride"],padding=p["padding"],bias=p["bias"])
            elif k=="residual":layer=nn.Sequential(*[GraphResidual(c) for _ in range(p["blocks"])])
            elif k=="se":layer=GraphSE(c,p["hidden"])
            elif k=="maxpool":layer=nn.MaxPool2d(p["kernel"],p["stride"],p["padding"])
            elif k=="avgpool":layer=nn.AvgPool2d(p["kernel"],p["stride"],p["padding"])
            elif k=="dense":layer=nn.Linear(d,p["units"],bias=p["bias"])
            elif k=="embedding":layer=nn.Embedding(p["vocab"],p["features"])
            elif k=="batchnorm2d":layer=nn.BatchNorm2d(c)
            elif k=="layernorm":layer=nn.LayerNorm(d)
            elif k=="dropout":layer=nn.Dropout(p["percent"]/100)
            elif k=="attention":layer=nn.MultiheadAttention(d,p["heads"],batch_first=True)
            elif k=="transformer":layer=nn.TransformerEncoder(nn.TransformerEncoderLayer(d,p["heads"],p["ff"],batch_first=True),p["layers"])
            elif k in ("rnn","gru","lstm"):layer={"rnn":nn.RNN,"gru":nn.GRU,"lstm":nn.LSTM}[k](d,p["hidden"],num_layers=p["layers"],batch_first=True)
            if layer is not None:self.layers["node_"+n["id"]]=layer
    def forward(self,x):
        values={};outputs={}
        for n in self.nodes:
            k,p,nid=n["kind"],n["params"],n["id"]
            if k=="input":v=x
            else:
                args=[values[i] for i in n["inputs"]];a=args[0]
                if k=="attention":v=self.layers["node_"+nid](a,a,a,need_weights=False)[0]
                elif k in ("rnn","gru","lstm"):v=self.layers["node_"+nid](a)[0]
                elif k=="embedding":v=self.layers["node_"+nid](a.long())
                elif "node_"+nid in self.layers:v=self.layers["node_"+nid](a)
                elif k=="global_avg":v=a.mean((2,3))
                elif k=="flatten":v=a.flatten(1)
                elif k=="reshape":v=a.reshape(a.shape[0],*p["shape"])
                elif k=="transpose":v=a.transpose(p["axis_a"]+1,p["axis_b"]+1)
                elif k=="relu":v=F.relu(a)
                elif k=="gelu":v=F.gelu(a)
                elif k=="tanh":v=torch.tanh(a)
                elif k=="sigmoid":v=torch.sigmoid(a)
                elif k=="softmax":v=F.softmax(a,dim=p["axis"]+1)
                elif k=="add":v=sum(args[1:],a)
                elif k=="concat":v=torch.cat(args,dim=p["axis"]+1)
                elif k=="multiply":
                    rank=max(t.ndim for t in args)
                    aligned=[t.reshape(t.shape[0],*(1,)*(rank-t.ndim),*t.shape[1:]) for t in args]
                    v=aligned[0]
                    for t in aligned[1:]:v=v*t
                elif k=="token_mean":v=a.mean(dim=1)
                elif k=="last_token":v=a[:,-1,:]
                elif k=="output":v=a;outputs[p["role"]]=a
                else:raise ValueError("Unsupported operator: "+k)
            values[nid]=v
        return outputs


def build_training_model(config):
    if config["architecture"]["kind"]=="sonox":
        a=config["architecture"]
        return AlphaZeroNet(channels=a["channels"],num_blocks=a["blocks"])
    return GraphNet(config["architecture"]["compiled"])


def policy_value(model,boards,config):
    out=model(boards)
    if isinstance(out,tuple):return out[0],out[1].view(-1)
    v=out.get("value")
    if v is not None:
        v=v.view(-1)
        if not config["architecture"].get("bounded_value",False):v=torch.tanh(v)
    return out["policy"],v


def result_value(result,turn):
    return 0.0 if result=="1/2-1/2" else (1.0 if (result=="1-0")==bool(turn) else -1.0)


def _linked_pgn_bytes(filename,binding):
    """Read the exact prepared dataset once; prevent silent substitution or oversize files."""
    expected=binding["cleaned_bytes"]
    if type(expected) is not int or not 1<=expected<=4*1024*1024:
        raise ValueError("Invalid linked dataset size.")
    try:
        with open(filename,"rb") as f:
            raw=f.read(expected+1)
    except OSError as exc:
        raise ValueError(f"Linked dataset file is missing or unreadable: {filename}. Download the cleaned PGN and place it at the configured path.") from exc
    if len(raw)!=expected or hashlib.sha256(raw).hexdigest()!=binding["cleaned_sha256"]:
        raise ValueError("Linked dataset fingerprint does not match. Use the exact downloaded cleaned PGN or explicitly unlink it in ChessLab.")
    return raw


def verify_linked_datasets(config):
    """Check every linked input before model initialization when the notebook is enabled."""
    for stage in config["stages"]:
        binding=stage.get("dataset_binding")
        if binding:
            _linked_pgn_bytes(stage["params"]["pgn_path"],binding)
            print("Verified prepared dataset for",stage["id"],binding["cleaned_sha256"][:12])


def _pgn_samples_stream(f,limit,validation_percent,seed):
    train=[];valid=[];rng=random.Random(seed)
    while len(train)+len(valid)<limit:
        game=chess.pgn.read_game(f)
        if game is None:break
        result=game.headers.get("Result")
        if game.errors or result not in ("1-0","0-1","1/2-1/2") or type(game.board()) is not chess.Board:continue
        board=game.board()
        target=valid if rng.random()<validation_percent/100 else train
        for move in game.mainline_moves():
            idx=move_to_index(move,board)
            if idx is not None:target.append((encode_board(board),idx,result_value(result,board.turn)))
            board.push(move)
            if len(train)+len(valid)>=limit:break
    if not train:raise ValueError("No eligible training positions; check the local PGN path and game results.")
    if validation_percent and not valid:raise ValueError("No validation games selected. Increase position limit or dataset size.")
    return train,valid


def pgn_samples(filename,limit,validation_percent,seed,binding=None):
    """Stream standard PGN, or exactly verify a bounded prepared dataset and its recorded split."""
    if binding is None:
        with open(filename,encoding="utf-8",errors="replace") as f:
            return _pgn_samples_stream(f,limit,validation_percent,seed)
    if validation_percent!=binding["validation_percent"] or limit<binding["train_positions"]+binding["validation_positions"]:
        raise ValueError("Notebook settings differ from the prepared dataset split.")
    raw=_linked_pgn_bytes(filename,binding)
    train,valid=_pgn_samples_stream(io.StringIO(raw.decode("utf-8")),limit,validation_percent,binding["split_seed"])
    if (len(train),len(valid))!=(binding["train_positions"],binding["validation_positions"]):
        raise ValueError("Encoded positions differ from the prepared dataset counts. Reinspect the dataset and its training adapter.")
    return train,valid

def choose_optimizer(model,p):
    if p["optimizer"]=="sgd":return torch.optim.SGD(model.parameters(),lr=p["learning_rate"],momentum=0.9,weight_decay=p["weight_decay"])
    return torch.optim.AdamW(model.parameters(),lr=p["learning_rate"],weight_decay=p["weight_decay"])


def train_epoch(model,samples,optimizer,batch_size,device,config,soft=False):
    if not samples:return None
    model.train();order=list(range(len(samples)));random.shuffle(order);loss_total=0.;seen=0
    for start in range(0,len(order),batch_size):
        subset=[samples[i] for i in order[start:start+batch_size]]
        x=torch.from_numpy(np.stack([s[0] for s in subset])).to(device)
        z=torch.tensor([s[2] for s in subset],dtype=torch.float32,device=device)
        logits,value=policy_value(model,x,config)
        if soft:
            target=torch.zeros((len(subset),4672),device=device)
            for i,(_,dist,_) in enumerate(subset):
                for index,prob in dist:target[i,index]=prob
            policy_loss=-(target*F.log_softmax(logits,dim=1)).sum(dim=1).mean()
        else:policy_loss=F.cross_entropy(logits,torch.tensor([s[1] for s in subset],dtype=torch.long,device=device))
        loss=policy_loss+(F.mse_loss(value,z) if value is not None else 0)
        optimizer.zero_grad(set_to_none=True);loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),5.0);optimizer.step()
        loss_total+=float(loss.detach())*len(subset);seen+=len(subset)
    return loss_total/max(1,seen)


@torch.inference_mode()
def evaluate_holdout(model,samples,batch_size,device,config):
    if not samples:return {"positions":0,"policy_top1":None,"value_mse":None}
    model.eval();correct=0;mse=0.;has_value=False
    for start in range(0,len(samples),batch_size):
        subset=samples[start:start+batch_size]
        x=torch.from_numpy(np.stack([s[0] for s in subset])).to(device)
        target=torch.tensor([s[1] for s in subset],device=device)
        logits,value=policy_value(model,x,config)
        correct+=int((logits.argmax(1)==target).sum())
        if value is not None:
            has_value=True
            z=torch.tensor([s[2] for s in subset],dtype=torch.float32,device=device)
            mse+=float(F.mse_loss(value,z,reduction="sum"))
    return {"positions":len(samples),"policy_top1":correct/len(samples),"value_mse":mse/len(samples) if has_value else None}


class SearchNode:
    def __init__(self,prior=1.0):
        self.prior=prior;self.visits=0;self.total=0.;self.children={}
    @property
    def value(self):return self.total/self.visits if self.visits else 0.


@torch.inference_mode()
def expand(node,board,model,device,config):
    final=board.outcome(claim_draw=True)
    if final is not None:return 0. if final.winner is None else (1. if final.winner==board.turn else -1.)
    pairs=legal_moves_with_indices(board)
    if not pairs:raise RuntimeError("No encoded legal moves")
    logits,v=policy_value(model,torch.from_numpy(encode_board(board))[None].to(device),config)
    if v is None:raise ValueError("Self-play requires a scalar position value")
    indices=[idx for _,idx in pairs]
    probs=F.softmax(logits[0,indices],dim=0).detach().cpu().numpy()
    node.children={move:SearchNode(float(prob)) for (move,_),prob in zip(pairs,probs)}
    return float(v[0].clamp(-1,1))


@torch.inference_mode()
def mcts_policy(model,board,simulations,cpuct,noise,device,config):
    model.eval();root=SearchNode()
    expand(root,board,model,device,config)
    if not root.children:raise ValueError("Position is terminal")
    if noise:
        mix=np.random.dirichlet(np.full(len(root.children),0.3))
        for child,eps in zip(root.children.values(),mix):child.prior=(1-noise)*child.prior+noise*float(eps)
    for _ in range(simulations):
        b=board.copy(stack=True);node=root;path=[node]
        while node.children:
            move,node=max(node.children.items(),key=lambda item:-item[1].value+cpuct*item[1].prior*np.sqrt(max(1,path[-1].visits))/(1+item[1].visits))
            b.push(move);path.append(node)
        value=expand(node,b,model,device,config)
        for item in reversed(path):
            item.visits+=1;item.total+=value;value=-value
    moves=list(root.children);counts=np.array([root.children[m].visits for m in moves],dtype=np.float64)
    probs=counts/counts.sum() if counts.sum() else np.full(len(moves),1/len(moves))
    return moves,probs


def selfplay_game(model,p,device,config):
    board=chess.Board();history=[]
    while board.ply()<p["max_plies"] and board.outcome(claim_draw=True) is None:
        moves,probs=mcts_policy(model,board,p["simulations"],p["cpuct"],p["root_noise"],device,config)
        visits=[(move_to_index(m,board),float(prob)) for m,prob in zip(moves,probs) if prob>0]
        history.append((encode_board(board),visits,board.turn))
        index=int(np.random.choice(len(moves),p=probs)) if board.ply()<p["temperature_plies"] else int(np.argmax(probs))
        board.push(moves[index])
    final=board.outcome(claim_draw=True)
    if final is None:return [],"truncated"
    samples=[(x,policy,result_value(final.result(),turn)) for x,policy,turn in history]
    return samples,final.result()


class TrainingRun:
    def __init__(self,config):
        self.config=config
        seed=config["seed"];random.seed(seed);np.random.seed(seed);torch.manual_seed(seed)
        requested=config["device"];self.device=torch.device("cuda" if requested=="auto" and torch.cuda.is_available() else "cpu" if requested=="auto" else requested)
        if self.device.type=="cuda" and not torch.cuda.is_available():raise RuntimeError("CUDA selected but not available")
        self.model=build_training_model(config).to(self.device)
        if config.get("start_checkpoint"):
            ckpt=torch.load(config["start_checkpoint"],map_location="cpu",weights_only=True)
            self.model.load_state_dict(ckpt.get("model_state_dict",ckpt),strict=True)
        self.validation=[];self.optimizer=None;self.metrics=[]
        self.output=Path(config["output_dir"])/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+uuid4().hex[:8]);self.output.mkdir(parents=True,exist_ok=False)
        (self.output/"workflow.json").write_text(json.dumps(config,indent=2),encoding="utf-8")
    def supervised(self,p,binding=None,hub_source=None,archive_source=None):
        if archive_source:
            train,self.validation=archive_pgn_samples(archive_source,p["max_positions"])
        elif hub_source:
            train,self.validation=hub_pgn_samples(hub_source,p["max_positions"])
        else:
            train,self.validation=pgn_samples(p["pgn_path"],p["max_positions"],p["validation_percent"],self.config["seed"],binding)
        self.optimizer=choose_optimizer(self.model,p)
        for epoch in range(p["epochs"]):
            loss=train_epoch(self.model,train,self.optimizer,p["batch_size"],self.device,self.config)
            metrics={"stage":"supervised","epoch":epoch+1,"positions":len(train),"loss":loss,**evaluate_holdout(self.model,self.validation,p["batch_size"],self.device,self.config)}
            self.metrics.append(metrics);print(metrics)
    def selfplay(self,p):
        replay=deque(maxlen=p["replay_capacity"]);self.optimizer=choose_optimizer(self.model,p)
        for iteration in range(p["iterations"]):
            outcomes={}
            for _ in range(p["games_per_iteration"]):
                samples,outcome=selfplay_game(self.model,p,self.device,self.config);replay.extend(samples)
                outcomes[outcome]=outcomes.get(outcome,0)+1
            if not replay:raise RuntimeError("No finished self-play games. Increase the ply cap or review model/search settings.")
            for _ in range(p["epochs"]):
                loss=train_epoch(self.model,list(replay),self.optimizer,p["batch_size"],self.device,self.config,soft=True)
            record={"stage":"selfplay","iteration":iteration+1,"outcomes":outcomes,"replay_positions":len(replay),"loss":loss}
            self.metrics.append(record);print(record);self.checkpoint({"label":f"selfplay-{iteration+1:03}"})
    def evaluate(self,p):
        result=evaluate_holdout(self.model,self.validation,p["batch_size"],self.device,self.config)
        self.metrics.append({"stage":"heldout_evaluation",**result});print(result)
    def checkpoint(self,p):
        # Unique run directory plus monotonic suffix; never overwrite earlier checkpoint.
        safe="".join(c if c.isalnum() or c in "-_" else "_" for c in p["label"])[:60] or "checkpoint"
        target=self.output/(safe+"-"+uuid4().hex[:8]+".pt")
        torch.save({"model_state_dict":self.model.state_dict(),"optimizer_state_dict":self.optimizer.state_dict() if self.optimizer else None,
                    "architecture":self.config["architecture"],"workflow":self.config,"metrics":self.metrics},target)
        (self.output/"metrics.json").write_text(json.dumps(self.metrics,indent=2),encoding="utf-8")
        print("Saved",target)
        return target

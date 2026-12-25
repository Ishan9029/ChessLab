import copy
import hashlib
import json
import base64

import pytest
from pydantic import ValidationError

from server.datasets import DatasetRequest, inspect_dataset
from server.training_studio import DatasetBinding, Workflow, PRESETS, export_notebook, validate_workflow


def linked_workflow(tmp_path):
    pgn = '[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 1-0\n\n[Result "0-1"]\n\n1. d4 d5 2. c4 e6 0-1\n\n'
    raw=pgn.encode()
    d=inspect_dataset(DatasetRequest(filename="sample.pgn",sample=base64.b64encode(raw).decode(),source_bytes=len(raw)))
    cleaned=d["exports"]["clean"].encode()
    f=tmp_path/"cleaned.pgn";f.write_bytes(cleaned)
    b=DatasetBinding(source_filename="sample.pgn",source_sample_sha256=d["source"]["sample_sha256"],
        cleaned_sha256=d["clean_sha256"],cleaned_bytes=len(cleaned),sample_only=False,
        split_seed=42,validation_percent=20,train_games=d["split"]["train"]["games"],
        validation_games=d["split"]["validation"]["games"],train_positions=d["split"]["train"]["positions"],
        validation_positions=d["split"]["validation"]["positions"])
    w=Workflow(**copy.deepcopy(PRESETS[0]["workflow"]))
    w.seed=1 # Deliberately different from the prepared dataset's seed.
    stage=w.stages[0]
    stage.dataset_binding=b
    stage.params.update(pgn_path=str(f),max_positions=10,validation_percent=20)
    return w,f,d


def disabled_notebook(book):
    ns={"__name__":"chesslab_generated_test"}
    for cell in book["cells"]:
        if cell["cell_type"]=="code":
            exec(compile("".join(cell["source"]),cell["id"],"exec"),ns)
    assert ns["RUN_TRAINING"] is False and ns["run"] is None
    return ns


def test_linked_notebook_exact_file_and_independent_split(tmp_path):
    w,f,d=linked_workflow(tmp_path)
    assert validate_workflow(w)["valid"]
    b=w.stages[0].dataset_binding
    book=export_notebook(w)
    assert book["metadata"]["chesslab_training"]["workflow"]["stages"][0]["dataset_binding"]==b.model_dump(mode="json")
    assert hashlib.sha256(f.read_bytes()).hexdigest()==b.cleaned_sha256
    ns=disabled_notebook(book)
    assert ns["CONFIG"]["seed"]==1
    ns["verify_linked_datasets"](ns["CONFIG"])
    train,valid=ns["pgn_samples"](f,10,20,1,b.model_dump())
    assert (len(train),len(valid))==(b.train_positions,b.validation_positions)
    assert [x[2] for x in train]==[1,-1,1,-1]  # seed 42 puts first game in training.
    assert [x[2] for x in valid]==[-1,1,-1,1]
    f.write_bytes(f.read_bytes().replace(b"e4",b"d4",1))
    with pytest.raises(ValueError,match="fingerprint"):
        ns["verify_linked_datasets"](ns["CONFIG"])
    with pytest.raises(ValueError,match="fingerprint"):
        ns["pgn_samples"](f,10,20,1,b.model_dump())
    with pytest.raises(ValueError,match="missing or unreadable"):
        ns["pgn_samples"](tmp_path/"missing.pgn",10,20,1,b.model_dump())


def test_inconsistent_settings_and_invalid_binding(tmp_path):
    w,_,_=linked_workflow(tmp_path)
    stage=w.stages[0]
    stage.params["validation_percent"]=30
    assert not validate_workflow(w)["valid"]
    stage.params["validation_percent"]=20
    stage.params["max_positions"]=2
    assert not validate_workflow(w)["valid"]
    stage.params["max_positions"]=10
    stage.params["pgn_path"]="wrong.zip"
    assert not validate_workflow(w)["valid"]
    stage.params["pgn_path"]="cleaned.pgn"
    assert validate_workflow(w)["valid"]
    w.stages[1].dataset_binding=stage.dataset_binding
    assert not validate_workflow(w)["valid"]
    w.stages[1].dataset_binding=None
    with pytest.raises(ValidationError):
        DatasetBinding(**{**stage.dataset_binding.model_dump(),"validation_games":0})
    with pytest.raises(ValidationError):
        DatasetBinding(**{**stage.dataset_binding.model_dump(),"cleaned_sha256":"not a hash"})
    stage.dataset_binding=None
    assert validate_workflow(w)["valid"]


def test_legacy_workflow_and_preflight_disabled_with_missing_file(tmp_path):
    legacy=copy.deepcopy(PRESETS[0]["workflow"])
    for st in legacy["stages"]:
        st.pop("dataset_binding",None)
    assert validate_workflow(Workflow(**legacy))["valid"]
    w,f,_=linked_workflow(tmp_path)
    w.stages[0].params["pgn_path"]=str(tmp_path/"not-downloaded.pgn")
    disabled_notebook(export_notebook(w))
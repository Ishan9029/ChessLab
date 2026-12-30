from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from server.studio import Design, DesignStore, inspect_design
from server import main


@pytest.mark.parametrize("channels,blocks", [(16,0),(64,4),(128,10),(192,16),(256,20)])
def test_studio_counts_match_actual_pytorch_architecture(channels,blocks):
    import torch
    from core.engine.alphazero.model import AlphaZeroNet
    design=Design(name="Test",channels=channels,blocks=blocks)
    result=inspect_design(design)
    with torch.device("meta"):
        model=AlphaZeroNet(channels=channels,num_blocks=blocks).eval()
        policy,value,material=model(torch.zeros(2,19,8,8))
    assert result["total_parameters"]==sum(p.numel() for p in model.parameters())
    assert list(policy.shape)==[2,4672]
    assert list(value.shape)==list(material.shape)==[2,1]


@pytest.mark.parametrize("kwargs", [{"channels":15},{"channels":999},{"channels":33},{"channels":"128"},{"blocks":25},{"blocks":-1},{"family":"arbitrary-python"},{"code":"import os"}])
def test_invalid_design_is_rejected(kwargs):
    with pytest.raises(ValidationError):
        Design(**{"name":"Test","channels":128,"blocks":10,**kwargs})


def test_revision_save_and_reload(tmp_path):
    store=DesignStore(tmp_path)
    first=store.save(Design(name="Baseline",channels=64,blocks=4))
    second=store.save(Design(name="Variant",channels=64,blocks=5,parent_id=first["id"]))
    assert second["revision"]==2
    assert first["analysis"]["sha256"]!=second["analysis"]["sha256"]
    assert DesignStore(tmp_path).get(first["id"])==first
    assert second["design"]["parent_id"]==first["id"]
    assert len(store.list())==2
    with pytest.raises(KeyError):
        store.get("../private")
    rename=inspect_design(Design(name="Rename only",channels=64,blocks=4))
    assert rename["sha256"]==first["analysis"]["sha256"]


def test_studio_api_validation_and_export(monkeypatch,tmp_path):
    monkeypatch.setattr(main,"studio",DesignStore(tmp_path))
    c=TestClient(main.app)
    assert c.get("/api/studio/templates").status_code==200
    spec={"name":"Browser design","channels":64,"blocks":4}
    assert c.post("/api/studio/validate",json=spec).json()["valid"]
    assert c.post("/api/studio/validate",json={**spec,"channels":27}).status_code==422
    r=c.post("/api/studio/designs",json=spec)
    assert r.status_code==201
    row=r.json()
    assert c.get("/api/studio/designs/"+row["id"]).json()==row
    assert c.get("/api/studio/designs").json()["designs"]==[row]
    assert c.post("/api/studio/designs",json={**spec,"parent_id":"00000000-0000-0000-0000-000000000000"}).status_code==404

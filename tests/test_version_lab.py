from types import SimpleNamespace
import threading
import pytest
from scripts.version_lab import VersionLab, LabError, Instance, TAG


def fake_lab():
    lab=VersionLab.__new__(VersionLab)
    lab.lock=threading.RLock()
    lab.current=Instance("v1.0","a"*40,12345,SimpleNamespace(poll=lambda:None))
    lab.versions=lambda:[{"version":"v1.0","commit":"a"*40},{"version":"v1.5","commit":"b"*40}]
    return lab


def test_untrusted_tag_rejected():
    lab=fake_lab()
    with pytest.raises(LabError,match="Unknown"):
        lab.select("../../private")
    assert not TAG.fullmatch("v1.0^{}")


def test_active_release_not_stopped_during_game(monkeypatch):
    lab=fake_lab()
    old=lab.current
    lab.busy=lambda _:True
    lab.stop=lambda _:pytest.fail("Active release must not stop")
    lab.prepare=lambda _:pytest.fail("Must not prepare until safe")
    with pytest.raises(LabError,match="game or experiment"):
        lab.select("v1.5")
    assert lab.current is old


def test_unreachable_release_not_stopped(monkeypatch):
    lab=fake_lab()
    old=lab.current
    def unavailable(_):
        raise OSError("unreachable")
    lab.busy=unavailable
    lab.stop=lambda _:pytest.fail("Unverified release must not stop")
    with pytest.raises(LabError,match="Cannot confirm"):
        lab.select("v1.5")
    assert lab.current is old

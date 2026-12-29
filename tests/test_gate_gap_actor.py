"""gate_gap：不带线名（GUJI_ACTOR）拒跑；带了把读库来源头设成「<线名>/gate_gap」（12-25 读量，GM4）。"""
import os

from guji_manager.ops import gate_gap as G


def test_refuses_without_actor(monkeypatch, capsys):
    monkeypatch.delenv("GUJI_ACTOR", raising=False)
    monkeypatch.delenv("GUJI_SRC", raising=False)
    assert G.main(["wsx"]) == 2
    assert "GUJI_ACTOR" in capsys.readouterr().err
    assert "GUJI_SRC" not in os.environ


def test_actor_sets_source_header(monkeypatch):
    monkeypatch.setenv("GUJI_ACTOR", "GM2 / 线")
    monkeypatch.delenv("GUJI_SRC", raising=False)
    assert G._need_actor() == "GM2"
    assert os.environ["GUJI_SRC"] == "GM2/gate_gap"


def test_ledger_pull_failure_falls_back(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise G.subprocess.CalledProcessError(1, "db pull")
    monkeypatch.setattr(G.subprocess, "run", boom)
    assert G._ledger_dir("wsx", tmp_path) is None

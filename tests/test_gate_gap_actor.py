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


def test_git_mode_book_reads_books_and_events_from_book_repo(tmp_path, monkeypatch):
    """书仓为真源的书：books/、feedback/events 从书仓读，不读中心库 events 表（01-02 每日档史記 GitModeError）。"""
    import json
    from guji_manager.datastore import archived, gitmode
    from guji_manager.ops import gate_gap as G
    seen = {}

    def fake_copy(ws, root, *, paths=()):
        seen["a"] = (ws, paths)
        (root / ".git").mkdir(parents=True)
        ev = root / "feedback" / "events"
        ev.mkdir(parents=True)
        (ev / "a.jsonl").write_text(json.dumps({"id": "e1", "payload": {"level": "human"}}) + "\\n" + json.dumps({"id": "e2", "payload": {"level": "ai"}}) + "\\n")
        return "abc"
    monkeypatch.setattr(archived, "git_books", lambda conn=None: {"wgit"})
    monkeypatch.setattr(gitmode, "lender_copy", fake_copy)
    root = G._git_repo("wgit", tmp_path)
    assert seen["a"] == ("wgit", ("books", "feedback/events", "feedback/uid"))
    assert [e["id"] for e in G._repo_events(root)] == ["e1"]
    assert G._git_repo("wother", tmp_path) is None

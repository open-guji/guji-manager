"""submit_gate._local_no_rev_n：读本机决定表副本数「人裁锚里没 source_rev」的条数（GM4 12-23）。"""
import json
from pathlib import Path

import pytest

from guji_manager import decisions_sync as DS
from guji_manager.jobs import submit_gate as G


def _row(i, rev, level="human", book="01"):
    anchor = {"source_rev": rev} if rev is not None else {}
    return {"id": f"w_{i}", "book": book, "level": level, "kind": "confirm", "value": "字", "cell_key": f"{book}:1:1:{i}",
            "extra": {"_ev": {"target": {"anchor": anchor}}}}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(DS, "pull", lambda *a, **k: {})
    return tmp_path


def _setup(ws, rows, seq=5, raw=None):
    root, _ = DS._dirs(Path("."), ws, "main")
    root.mkdir(parents=True, exist_ok=True)
    DS._save_state(root, {"ws": ws, "branch": "main", "seq": seq})
    p = root / f"{DS._safe_book('01')}.jsonl"
    p.write_text(raw if raw is not None else "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def test_no_copy_means_none(home):
    assert G._local_no_rev_n("wsX", "01") is None          # 没拉过：不能当 0


def test_zero_when_all_have_rev(home):
    _setup("wsX", [_row(1, 10), _row(2, 11), _row(3, None, level="ai")])
    assert G._local_no_rev_n("wsX", "01") == 0


def test_counts_human_without_rev_only(home):
    _setup("wsX", [_row(1, None), _row(2, 11), _row(3, None, level="ai"), _row(4, None, book="02")])
    assert G._local_no_rev_n("wsX", "01") == 1


def test_bad_line_falls_back(home):
    _setup("wsX", [], raw='{"id": "w_1"\n')
    assert G._local_no_rev_n("wsX", "01") is None


def test_seq_zero_is_unusable(home):
    _setup("wsX", [_row(1, 10)], seq=0)
    assert G._local_no_rev_n("wsX", "01") is None


def test_nonzero_rechecked_online(home, monkeypatch):
    _setup("wsX", [_row(1, None)])
    calls = []

    class DC:
        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=1000):
            calls.append((ws, level, book))
            return [], 0, False                              # 在线已没有这条（被撤了）
    monkeypatch.setattr("guji_manager.decisions_client.DecisionsClient", DC)
    assert G.central_no_rev_n("wsX", "01") == 0
    assert calls == [("wsX", "human", "01")]

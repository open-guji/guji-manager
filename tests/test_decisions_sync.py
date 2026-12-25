"""decisions_sync：本机 decisions/ 与中心库 text_decision 的搬运（用本机假 Worker 验：按 rowid 增量、整刷读者票、pending 推送与并入）。

需要 cv 带 core.decision_rows（cv#2799 起）；旧 cv 整个文件跳过。"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

pytest.importorskip("open_guji_cv.core.decision_rows")

from guji_manager import decisions_sync as ds  # noqa: E402
from guji_manager.decisions_client import DecisionsClient  # noqa: E402

TABLE: list[dict] = []            # 假库：按落库先后
CALLS: list[dict] = []


def _row(i, book="01", level="human", confirmed=1, **kw):
    return {"ws": "w1", "id": f"e{i}", "book": book, "unit": "cell", "u": i, "u2": None, "cell_key": f"{book}:1:2:{i}", "sub": None,
            "kind": "confirm", "value": "字", "item": None, "item_ver": None, "level": level, "submitted_by": "x", "source": "", "batch": "B",
            "ts": f"2026-12-0{1 + i % 9}T00:00:00Z", "note": "", "extra": {}, "confirmed": confirmed, "confirmed_by": "auto" if confirmed else None,
            "confirmed_at": None, "consumed": None, "consumed_ver": None, "consumed_at": None, **kw}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        CALLS.append({"m": "GET", "q": q})
        since = int(q.get("since_seq", 0)); limit = int(q.get("limit", 500))
        hits = [dict(r, seq=i + 1) for i, r in enumerate(TABLE) if i + 1 > since and (not q.get("level") or r["level"] == q["level"])][:limit]
        self._send(200, {"rows": hits, "next_seq": hits[-1]["seq"] if hits else since, "more": len(hits) >= limit})

    def do_POST(self):
        u = urlparse(self.path); body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        CALLS.append({"m": "POST", "path": u.path, "body": body})
        ids = {r["id"] for r in TABLE}
        n = 0
        for d in body["decisions"]:
            if d["id"] not in ids:
                TABLE.append(_row(len(TABLE) + 1, book=d["book"], id=d["id"], level=d.get("level", "machine")))
                n += 1
        self._send(200, {"submitted": len(body["decisions"]), "inserted": n, "ids": [d["id"] for d in body["decisions"]]})


VOID: list[tuple] = []             # 假撤销留档：(seq, id, restored_at)


@pytest.fixture(autouse=True)
def _fake_void_log(monkeypatch):
    """撤销留档走只读 SQL（d1conn），测试里换成本机假表。"""
    VOID.clear()
    monkeypatch.setattr(ds, "_void_max", lambda ws, branch="main": max([v[0] for v in VOID], default=0))

    def since(ws, s, branch="main"):
        rows = [v for v in VOID if v[0] > s]
        return [i for _, i, rest in rows if not rest], max([v[0] for v in rows], default=s)
    monkeypatch.setattr(ds, "_void_since", since)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_DECISIONS_CHANGES", "0")      # 本文件验旧路（rowid 增量＋撤销留档＋整刷读者票）；变更流见 test_decisions_changes.py
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    TABLE.clear(); CALLS.clear()
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path))
    yield DecisionsClient(base=f"http://127.0.0.1:{s.server_port}", token="t"), tmp_path
    s.shutdown()


def _lines(p):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def test_pull_is_incremental_by_seq_and_groups_by_book(env):
    dc, home = env
    TABLE.extend([_row(1), _row(2, book="02"), _row(3)])
    r = ds.pull(home, "w1", client=dc)
    root = home / "main" / "w1" / "feedback" / "decisions"
    assert r["new_rows"] == 3 and r["seq"] == 3
    assert [x["id"] for x in _lines(root / "01.jsonl")] == ["e1", "e3"] and [x["id"] for x in _lines(root / "02.jsonl")] == ["e2"]
    assert "seq" not in _lines(root / "01.jsonl")[0]
    TABLE.append(_row(4))
    CALLS.clear()
    r = ds.pull(home, "w1", client=dc)
    assert r["new_rows"] == 1 and CALLS[0]["q"]["since_seq"] == "3"        # 只取新落库的
    assert [x["id"] for x in _lines(root / "01.jsonl")] == ["e1", "e3", "e4"]


def test_pull_refreshes_reader_rows_when_confirmed(env):
    dc, home = env
    TABLE.extend([_row(1), _row(2, level="reader", confirmed=0)])
    ds.pull(home, "w1", client=dc)
    root = home / "main" / "w1" / "feedback" / "decisions"
    assert _lines(root / "01.jsonl")[1]["confirmed"] == 0
    TABLE[1]["confirmed"] = 1; TABLE[1]["confirmed_by"] = "A2000002"          # editor 确认：rowid 不动
    ds.pull(home, "w1", client=dc)
    assert _lines(root / "01.jsonl")[1]["confirmed"] == 1


def test_push_pending_submits_then_merges_into_book_file_and_deletes_pending(env):
    from open_guji_cv.core import decision_rows as dr
    dc, home = env
    root = home / "main" / "w1" / "feedback" / "decisions"
    ev = {"id": "evt_new_1", "ts": "2026-12-12T00:00:00Z", "batch": "NB", "seq": 1, "actor": "user", "kind": "confirm",
          "target": {"step": "web", "unit": "cell", "key": "01:5:6:7", "anchor": {"u": 77}}, "payload": {"v": "confirm", "shape": "己", "level": "human", "by": "Sheldon"}}
    row = dr.event_dict_to_row(ev, "w1")
    (root / "pending").mkdir(parents=True)
    (root / "pending" / "NB.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    dry = ds.push_pending(home, "w1", client=dc, dry_run=True)
    assert dry["rows"] == 1 and not CALLS and (root / "pending" / "NB.jsonl").exists()
    r = ds.push_pending(home, "w1", client=dc)
    assert r["inserted"] == 1 and r["failed"] == []
    sent = CALLS[0]["body"]["decisions"][0]
    assert sent["id"] == "evt_new_1" and sent["level"] == "human" and sent["confirmed"] is True and sent["extra"]["_ev"]["actor"] == "user"
    assert not (root / "pending" / "NB.jsonl").exists()
    assert [x["id"] for x in _lines(root / "01.jsonl")] == ["evt_new_1"]        # 立刻可读
    # 再推一次：没有 pending，不再请求
    CALLS.clear()
    assert ds.push_pending(home, "w1", client=dc)["files"] == 0 and not CALLS


def test_push_failure_keeps_pending(env):
    dc, home = env
    root = home / "main" / "w1" / "feedback" / "decisions"
    (root / "pending").mkdir(parents=True)
    (root / "pending" / "B.jsonl").write_text(json.dumps({"id": "x"}) + "\n", encoding="utf-8")      # 缺 ws／book／kind：入参转换失败
    r = ds.push_pending(home, "w1", client=dc)
    assert r["failed"] and (root / "pending" / "B.jsonl").exists()


def test_check_keys_reports_missing():
    import pytest
    from guji_manager.decisions_sync import check_keys
    check_keys([{"id": "a", "cellKey": "02:1:1:1a"}])
    with pytest.raises(ValueError, match="缺 cellKey"):
        check_keys([{"id": "a", "cellKey": "02:1:1:1a"}, {"id": "b", "cellKey": ""}])


def test_push_pending_fills_empty_ws(env):
    """cv 写 decisions/pending 行时 ws 是空串（events.py 写死 ws=""）：推送要补成当前工作区，不能让 Worker 报「ws 无效」。"""
    from open_guji_cv.core import decision_rows as dr
    dc, home = env
    root = home / "main" / "w1" / "feedback" / "decisions"
    ev = {"id": "evt_new_2", "ts": "2026-12-13T00:00:00Z", "batch": "NB2", "seq": 1, "actor": "model", "kind": "confirm",
          "target": {"step": "web", "unit": "cell", "key": "01:5:6:7", "anchor": {"u": 78}}, "payload": {"v": "confirm", "shape": "己", "level": "ai", "by": "x"}}
    row = dr.event_dict_to_row(ev, "")
    assert row["ws"] == ""
    (root / "pending").mkdir(parents=True)
    (root / "pending" / "NB2.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    CALLS.clear()
    r = ds.push_pending(home, "w1", client=dc)
    assert r["failed"] == [] and r["inserted"] == 1
    assert CALLS[0]["body"]["decisions"][0]["ws"] == "w1"


def test_full_pull_prunes_rows_deleted_in_central(env):
    """中心库里撤掉（删除）的决定：增量 pull 剔不掉本机旧行，full pull 要剔掉（整册没了的文件也删）。"""
    dc, home = env
    TABLE.extend([_row(1), _row(2, book="02"), _row(3)])
    ds.pull(home, "w1", client=dc)
    root = home / "main" / "w1" / "feedback" / "decisions"
    del TABLE[2]                                   # 撤掉 e3
    del TABLE[1]                                   # 撤掉 e2（02 册没了）
    ds.pull(home, "w1", client=dc)
    assert [x["id"] for x in _lines(root / "01.jsonl")] == ["e1", "e3"]      # 增量：旧行还在
    r = ds.pull(home, "w1", client=dc, full=True)
    assert r["pruned"] == 2
    assert [x["id"] for x in _lines(root / "01.jsonl")] == ["e1"] and not (root / "02.jsonl").exists()


def _pend_rows(root, ids):
    from open_guji_cv.core import decision_rows as dr
    rows = []
    for i, n in enumerate(ids):
        ev = {"id": n, "ts": "2026-12-22T00:00:00Z", "batch": "RJ", "seq": i + 1, "actor": "user", "kind": "confirm",
              "target": {"step": "web", "unit": "cell", "key": f"01:5:6:{i + 1}", "anchor": {"u": 90 + i}}, "payload": {"v": "confirm", "shape": "己", "level": "human", "by": "S"}}
        rows.append(dr.event_dict_to_row(ev, "w1"))
    (root / "pending").mkdir(parents=True)
    (root / "pending" / "RJ.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def test_push_pending_keeps_rejected_rows(env, monkeypatch):
    """Worker 回 rejected（PR 261 partial）：被拒行留在 pending 并报出，其余并入本机，不丢行。"""
    dc, home = env
    root = home / "main" / "w1" / "feedback" / "decisions"
    _pend_rows(root, ["evt_ok", "evt_bad"])
    monkeypatch.setattr(dc, "submit_many", lambda *a, **k: {"submitted": 2, "inserted": 1, "rejected": [{"id": "evt_bad", "reason": "book≠格键首段"}]})
    r = ds.push_pending(home, "w1", client=dc)
    assert r["rejected"][0]["id"] == "evt_bad" and r["failed"]
    assert [x["id"] for x in _lines(root / "pending" / "RJ.jsonl")] == ["evt_bad"]
    assert [x["id"] for x in _lines(root / "01.jsonl")] == ["evt_ok"]


def test_submit_events_raises_on_rejected(env, monkeypatch):
    dc, home = env
    monkeypatch.setattr(dc, "submit_many", lambda *a, **k: {"submitted": 1, "inserted": 0, "rejected": [{"id": "e1"}]})
    ev = {"id": "e1", "ts": "2026-12-22T00:00:00Z", "batch": "B", "seq": 1, "actor": "user", "kind": "confirm",
          "target": {"step": "web", "unit": "cell", "key": "01:5:6:7", "anchor": {"u": 77}}, "payload": {"v": "confirm", "shape": "己", "level": "human", "by": "S"}}
    with pytest.raises(ValueError, match="被中心库拒收"):
        ds.submit_events("w1", [ev], client=dc)


def _books(root):
    out = set()
    for f in root.glob("*.jsonl"):
        out |= {json.loads(ln)["id"] for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()}
    return out


def test_incremental_pull_drops_rows_voided_in_log(env):
    """撤销留档做增量删除：中心库硬删的行，增量拉库按留档剔本机旧行；恢复过的不剔；游标往前走。"""
    client, tmp = env
    TABLE.extend([_row(1), _row(2, book="02"), _row(3)])
    ds.pull(tmp, "w1", client=client)
    root, _ = ds._dirs(tmp, "w1", "main")
    assert _books(root) == {"e1", "e2", "e3"}
    del TABLE[0:2]                                 # 中心库硬删 e1、e2
    VOID.extend([(1, "e1", None), (2, "e2", None), (3, "e3", "2026-12-23T00:00:00Z")])    # e3 撤了又恢复：不剔
    CALLS.clear()
    r = ds.pull(tmp, "w1", client=client)
    assert _books(root) == {"e3"} and r["void_dropped"] == 2 and r["void_seq"] == 3
    assert not (root / "02.jsonl").exists()          # 整册没了删文件
    assert not any(c.get("q", {}).get("since_seq") == 0 for c in CALLS)     # 没有退回整表
    assert ds.pull(tmp, "w1", client=client)["void_dropped"] == 0            # 游标已前进


def test_old_workspace_without_void_seq_replays_log_not_full(env):
    """没有 void_seq 的旧工作区：重放整张留档剔旧行，不整表重拉；新工作区直接记当前 seq。"""
    client, tmp = env
    TABLE.extend([_row(1), _row(2)])
    VOID.append((1, "e1", None))                      # 拉库前就撤了 e1 的留档：新工作区不该再剔别的
    ds.pull(tmp, "w1", client=client)
    root, _ = ds._dirs(tmp, "w1", "main")
    st = json.loads((root / ds.STATE).read_text(encoding="utf-8")); assert st["void_seq"] == 1
    st.pop("void_seq"); (root / ds.STATE).write_text(json.dumps(st), encoding="utf-8")
    del TABLE[0]
    CALLS.clear()
    r = ds.pull(tmp, "w1", client=client)
    assert _books(root) == {"e2"} and r["void_dropped"] == 1 and "重放" in r["void_note"]
    assert not any(c.get("q", {}).get("since_seq") == 0 and not c["q"].get("level") for c in CALLS)     # 没整表
    assert json.loads((root / ds.STATE).read_text(encoding="utf-8"))["void_seq"] == 1


def test_void_log_unreadable_does_not_advance_cursor(env, monkeypatch):
    client, tmp = env
    TABLE.append(_row(1))
    ds.pull(tmp, "w1", client=client)
    monkeypatch.setattr(ds, "_void_since", lambda ws, s, branch="main": None)
    r = ds.pull(tmp, "w1", client=client)
    assert "读撤销留档失败" in r["void_note"] and r["void_seq"] == 0


def test_from_events_explains_decision_row_files(tmp_path):
    """补依据写出的是决定行（feedback/decisions/pending）；from-events 读到它直接说清用 decision push，不报缺 cellKey（SJ 12-25）。"""
    import json as _j
    f = tmp_path / "r59~u~basis.jsonl"
    f.write_text(_j.dumps({"id": "x", "book": "01", "u": 1, "value": "揚", "cell_key": "01:3:4:13", "extra": {"_ev": {}}}) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="decision push"):
        __import__("guji_manager.decisions_sync", fromlist=["x"]).divert_event_files("988g3f0wsu", [str(f)], dry_run=True)

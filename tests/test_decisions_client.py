"""decisions_client：薄客户端只转发 /v1/decision/*（用本机假 Worker 验：查询串、翻页游标、submit 请求体、401 换令牌）。"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from guji_manager.decisions_client import DecisionError, DecisionsClient

CALLS: list[dict] = []
PAGES = {None: ([{"id": "a"}, {"id": "b"}], "t1|b"), "t1|b": ([{"id": "c"}], None)}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        CALLS.append({"m": "GET", "path": u.path, "q": q, "auth": self.headers.get("authorization"), "ua": self.headers.get("user-agent")})
        if self.headers.get("authorization") == "Bearer bad":
            return self._send(401, {"error": "unauthorized", "message": "令牌无效"})
        rows, nxt = PAGES[q.get("after")]
        self._send(200, {"decisions": rows, "next": nxt})

    def do_POST(self):
        u = urlparse(self.path); body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        CALLS.append({"m": "POST", "path": u.path, "body": body})
        if u.path.endswith("/submit-many"):
            return self._send(200, {"submitted": len(body["decisions"]), "inserted": len(body["decisions"]), "ids": []})
        if self.headers.get("authorization") == "Bearer ro":
            return self._send(403, {"error": "forbidden", "message": "只读"})
        if u.path.endswith("/confirm"):
            return self._send(409, {"error": "already_confirmed", "message": "已确认"})
        self._send(201, {"decision": {"id": "x", **body}})


@pytest.fixture()
def server():
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    CALLS.clear()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


def test_iter_pages_and_query(server):
    dc = DecisionsClient(base=server, token="tok")
    assert [d["id"] for d in dc.iter("w1", book="02", confirmed=True)] == ["a", "b", "c"]
    assert CALLS[0]["q"]["ws"] == "w1" and CALLS[0]["q"]["book"] == "02" and CALLS[0]["q"]["confirmed"] == "1" and "after" not in CALLS[0]["q"]
    assert CALLS[1]["q"]["after"] == "t1|b"
    assert CALLS[0]["auth"] == "Bearer tok" and CALLS[0]["ua"]


def test_submit_body_is_script_caller_and_idempotent_id(server):
    dc = DecisionsClient(base=server, token="tok")
    d = dc.submit("w1", "02", u=None, kind="confirm", value="於", cell_key="02:1:2:3", by="land-web", id="evt_1", extra={"_ev": {"actor": "user"}})
    b = CALLS[0]["body"]
    assert b["caller"] == {"kind": "script", "id": "land-web"} and b["id"] == "evt_1" and b["cellKey"] == "02:1:2:3" and b["extra"] == {"_ev": {"actor": "user"}}
    assert "u" not in b and d["id"] == "evt_1"


def test_confirm_conflict_raises(server):
    dc = DecisionsClient(base=server, token="tok")
    with pytest.raises(DecisionError) as e:
        dc.confirm("w1", "evt_1", member_id="M1", role="editor")
    assert e.value.status == 409 and e.value.code == "already_confirmed"


def test_401_switches_to_next_token(server):
    dc = DecisionsClient(base=server, token="bad")
    dc.tokens = ["bad", "good"]
    dc.list_page("w1")
    assert [c["auth"] for c in CALLS] == ["Bearer bad", "Bearer good"]


def test_submit_level_confirmed_and_submit_many_chunks(server):
    dc = DecisionsClient(base=server, token="tok")
    dc.submit("w1", "02", u=3, kind="confirm", value="己", by="sheldon", level="human", confirmed=True, confirmed_by="M1", id="e1")
    b = CALLS[0]["body"]
    assert b["level"] == "human" and b["confirmed"] is True and b["confirmedBy"] == "M1" and b["by"] == "sheldon"
    r = dc.submit_many([{"ws": "w1", "book": "02", "unit": "cell", "u": i, "kind": "confirm", "value": "己", "id": f"x{i}"} for i in range(1201)])
    assert r == {"submitted": 1201, "inserted": 1201}
    assert [len(c["body"]["decisions"]) for c in CALLS[1:]] == [500, 500, 201]


def test_write_403_tries_next_token(server):
    dc = DecisionsClient(base=server, token="ro")
    dc.tokens = ["ro", "main"]
    dc.submit("w1", "02", u=3, kind="confirm", value="己", id="e1")
    assert dc.token == "main"


def test_void_sends_by_and_reason_and_log_restore_paths(server):
    dc = DecisionsClient(base=server, token="tok")
    dc.void("w1", ids=["a"], dry_run=False, by="QTW", reason="抽查撤放行", ticket="GUJI-900", approval="用户卡 cmsg_x")
    assert CALLS[0]["path"] == "/v1/decision/void"
    assert CALLS[0]["body"] == {"ws": "w1", "ids": ["a"], "dry_run": False, "by": "QTW",
                                "reason": "抽查撤放行｜删单 GUJI-900｜批准 用户卡 cmsg_x"}     # 删单号、批准出处随原因进留档（CV0 12-25）
    dc.void("w1", ids=["a"])                                    # 缺省演练、不带 by／reason
    assert CALLS[1]["body"] == {"ws": "w1", "ids": ["a"], "dry_run": True}
    dc.restore("w1", void_batch="v-1")
    assert CALLS[2]["path"] == "/v1/decision/restore" and CALLS[2]["body"] == {"ws": "w1", "void_batch": "v-1", "dry_run": True}


def test_book_must_match_cell_key_head():
    import pytest
    from guji_manager.decisions_client import check_book_matches_key as chk
    chk({"id": "a", "book": "26", "cellKey": "26:3:1:2"})
    chk({"id": "a", "book": "003", "cellKey": "003:3:1:2"})      # 位数不假定
    chk({"id": "a", "book": "05"})                              # 无格键不查
    for bad in ({"book": "988g89tszv", "cellKey": "26:3:1:2"}, {"book": "004", "cellKey": "04:63:1:8"}):
        with pytest.raises(ValueError, match="不一致"):
            chk({"id": "a", **bad})


def test_submit_many_autofixes_book(capsys):
    from guji_manager.decisions_client import fix_book_from_key
    d = {"id": "a", "book": "988g89tszv", "cellKey": "26:3:1:2"}
    assert fix_book_from_key(d) and d["book"] == "26"
    assert "自动改成" in capsys.readouterr().out
    assert not fix_book_from_key({"id": "b", "book": "26", "cellKey": "26:3:1:2"})


def test_check_target_ints():
    """12-23：extra._ev.target 的 page／col／slot 必须是整数，字符串（如 '8a'）拒写；没有 _ev 的照常。"""
    import pytest
    from guji_manager.decisions_client import check_target_ints
    check_target_ints({"extra": {}})
    check_target_ints({"extra": {"_ev": {"target": {"page": 1, "col": 2, "slot": 8}}}})
    for bad in ("8a", "7", True):
        with pytest.raises(ValueError):
            check_target_ints({"id": "x", "extra": {"_ev": {"target": {"slot": bad}}}})


def test_normalize_book_old_name_to_current():
    from guji_manager.decisions_client import normalize_book
    d = {"ws": "w", "id": "x", "book": "002", "cellKey": "002:5:4:9",
         "extra": {"_ev": {"target": {"book": "002", "key": "002:5:4:9"}}}}
    assert normalize_book(d, names=["1", "2", "3"]) is True
    assert d["book"] == "2" and d["cellKey"] == "2:5:4:9"
    assert d["extra"]["_ev"]["target"] == {"book": "2", "key": "2:5:4:9"}


def test_normalize_book_leaves_current_and_unknown():
    from guji_manager.decisions_client import normalize_book
    for names, book in ((["001", "002"], "002"), (["1", "2"], "9"), (["02", "2"], "002")):
        d = {"ws": "w", "id": "x", "book": book, "cellKey": f"{book}:1:1:1"}
        assert normalize_book(d, names=names) is False and d["book"] == book


def test_check_target_required():
    """信封 target 缺 step／key 拒写（12-24 殿本 collect 连败：target 只剩 anchor，cv 读口 EventTarget 校验失败）。"""
    from guji_manager.decisions_client import check_target_required
    check_target_required({"extra": {}})
    check_target_required({"id": "a", "extra": {"x": 1}})                            # 没信封（网站票）不查
    check_target_required({"id": "b", "extra": {"_ev": {"target": {"step": "web", "key": "05:1:1:1"}}}})
    for t in ({"anchor": {"u": 9187, "source_rev": 5}}, {"step": "web"}, {"key": "05:1:1:1"}, {}):
        with pytest.raises(ValueError, match="缺必填字段"):
            check_target_required({"id": "x", "extra": {"_ev": {"target": t}}})


def test_list_page_single_cell_unions_book_spellings(monkeypatch):
    """12-28：册在库里有 25／025 两种写法，单格查两种都要取（用户本人票在 '25'、匿名票在 '025'）。"""
    from guji_manager.decisions_client import DecisionsClient
    dc = DecisionsClient.__new__(DecisionsClient)
    seen = []

    def fake(method, path, query=None, **kw):
        seen.append(query["book"])
        return {"decisions": [{"id": "x" + query["book"], "book": query["book"]}], "next": None}
    monkeypatch.setattr(dc, "_call", fake, raising=False)
    monkeypatch.setattr(dc, "_drop_held", lambda ws, rows: rows, raising=False)
    rows, nxt = dc.list_page("w", book="25", u=1)
    assert {r["book"] for r in rows} == {"25", "025"} and nxt is None

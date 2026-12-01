"""老文意裁定回填 level=ai／machine（CV0 12-01，接 cv #2461）。"""
import json

from guji_manager.datastore import ai_ctx_backfill as B


def _ev(model=None, batch="b", **kw):
    p = {"cell": "1:1:1:1", **({"model": model} if model is not None else {}), **kw.pop("payload", {})}
    return {"actor": kw.pop("actor", "model"), "batch": batch, "id": "e1", "kind": "ctx_ruling", "payload": p, **kw}


def test_classify():
    assert B.classify(_ev("claude-opus-5-5")) == ("ai", "claude-opus-5-5")
    assert B.classify(_ev("session(两路独立会话)")) == ("ai", "session(两路独立会话)")
    assert B.classify(_ev("ZM-wenyi-AI")) == ("ai", "ZM-wenyi-AI")
    assert B.classify(_ev("src-text-text_layer")) == ("machine", "src-text-text_layer")
    assert B.classify(_ev(payload={"prompt_ver": "src-2"})) == ("machine", "src-2")
    # 留 unknown
    assert B.classify(_ev("src-text-code_table")) is None
    assert B.classify(_ev("claude-session", batch="jian-ref-gap-20261127~x")) is None
    assert B.classify(_ev("claude-session", batch="wang-sheldon-20261127")) is None
    assert B.classify(_ev("user-quick-page")) is None
    assert B.classify(_ev("claude-x", actor="user")) is None
    assert B.classify(_ev("claude-x", payload={"level": "unknown"})) is None
    assert B.classify(_ev("某人")) is None
    assert B.classify(_ev(None)) is None


def test_plan_and_revert_roundtrip():
    lines = [json.dumps(_ev("claude-opus-5-5"), ensure_ascii=False), json.dumps(_ev("src-text-code_table"), ensure_ascii=False), ""]
    raw = "\n".join(lines).encode()
    p = B.plan_files({"feedback/rulings/b.jsonl": raw, "feedback/other.jsonl": raw})
    assert [r["level"] for r in p["rows"]] == ["ai"] and list(p["changed"]) == ["feedback/rulings/b.jsonl"]
    d = json.loads(p["changed"]["feedback/rulings/b.jsonl"].decode().split("\n")[0])
    assert d["payload"]["level"] == "ai" and d["payload"]["by"] == "claude-opus-5-5" and d["actor"] == "model"
    assert B.plan_files({"feedback/rulings/b.jsonl": p["changed"]["feedback/rulings/b.jsonl"]})["rows"] == []   # 重跑空操作
    back = B.plan_files({"feedback/rulings/b.jsonl": p["changed"]["feedback/rulings/b.jsonl"]}, revert=True)
    assert back["changed"]["feedback/rulings/b.jsonl"] == raw                                                       # 撤回逐字节还原

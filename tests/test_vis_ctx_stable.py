"""vis_ctx_stable（cv #2375）：写端取稳定窗口并写 ctx.src；无此字段照旧；读端新旧并查。"""
from guji_manager.final_review.pack import Win, vis_windows
from guji_manager.ctx_ruling import build_events


def _cell(cid, ev):
    return {"id": cid, "evidence": ev}


def test_stable_preferred_with_src_and_old():
    seq = [_cell("1:1:1:1", {"vis_ctx": {"left": "旧左", "right": "旧右", "ref": "字"},
                               "vis_ctx_stable": {"left": "稳左", "right": "稳右", "src": "ref_or_3a"}})]
    w = vis_windows(seq, {}, 20)["1:1:1:1"]
    assert tuple(w) == ("稳左", "稳右", "字") and w.src == "ref_or_3a" and w.old == ("旧左", "旧右")


def test_old_when_no_stable():
    seq = [_cell("1:1:1:1", {"vis_ctx": {"left": "旧左", "right": "旧右", "ref": "字"}})]
    w = vis_windows(seq, {}, 20)["1:1:1:1"]
    assert tuple(w) == ("旧左", "旧右", "字") and getattr(w, "src", None) is None


def test_build_events_writes_src_only_when_stable():
    rows = [{"id": "1:1:1:1", "char": "字", "conf": "high", "why": "x"}, {"id": "1:1:1:2", "char": "字", "conf": "high", "why": "x"}]
    win = {"1:1:1:1": Win("a", "b", "字", src="ref_or_3a"), "1:1:1:2": ("a", "b", "字")}
    evs, _ = build_events(rows, win, batch="t", subclass="L04", model="m")
    assert evs[0].payload["ctx"]["src"] == "ref_or_3a"
    assert "src" not in evs[1].payload["ctx"]
    assert evs[0].payload["ctx"]["hash"] == evs[1].payload["ctx"]["hash"]

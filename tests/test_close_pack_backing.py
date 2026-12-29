"""关卡对包核「整理本同字／机器首选同字」、点名的整簇点选按第 2 档结案（来信 #151，GM 12-28）。"""
import pytest

from guji_manager import ai_hold as AH
from guji_manager import basis_class as BC
from guji_manager.review import settle_sync as SS


def _ev(batch="b-named", bc=BC.MACHINE_SAME, **kw):
    return {"id": "evt_x", "u": 7, "key": "26:20:2:13", "lv": "ai", "batch": batch, "shape": "甲", "bc": bc, **kw}


@pytest.fixture
def pack(monkeypatch):
    got = {"ref": "甲", "mach": "甲"}
    monkeypatch.setattr(SS, "_PACK_BATCHES", {"b-named"})
    monkeypatch.setattr(AH, "pack_ref_char", lambda *a: got["ref"])
    monkeypatch.setattr(AH, "pack_machine_char", lambda *a: got["mach"])
    monkeypatch.setattr(AH, "pack_candidate_scores", lambda *a: {"甲": 0.9})
    return got


def _run(e):
    return SS._pack_backed([e], "988gws", "26", {7: "甲"})[0]


def test_named_batch_bare_event_is_backed_by_pack(pack):
    assert SS.ai_second_basis(_run(_ev())) == BC.MACHINE_SAME


def test_bare_event_of_other_batch_stays_unbacked(pack):
    assert SS.ai_second_basis(_run(_ev(batch="other"))) is None


def test_self_reported_value_is_not_trusted(pack):
    pack["mach"] = "乙"
    e = _run(_ev(batch="other", machine="甲"))
    assert SS.ai_second_basis(e) is None and e["pack_why"]


def test_unreadable_pack_fails_closed(pack):
    pack["ref"] = pack["mach"] = None
    assert SS.ai_second_basis(_run(_ev(bc=BC.REF_SAME, ref="甲"))) is None


def test_input_events_are_not_changed(pack):
    e = _ev(machine="乙")
    _run(e)
    assert e["machine"] == "乙"


def test_tier2_only_named_events(monkeypatch):
    monkeypatch.setattr(SS, "_TIER2_OK", {"evt_named"})
    from guji_manager import answerer as A
    monkeypatch.setattr(A, "own_tier", lambda row: 2)
    base = {"lv": "human", "shown": True, "u": 1}
    assert SS.effective_level(dict(base, id="evt_named")) == "human2"
    assert SS.effective_level(dict(base, id="evt_other")) == "ai"
    assert SS.effective_level(dict(base, id="evt_named", shown=False)) == "ai"


def test_shipped_lists_agree():
    """点名准结案的事件：必须同时核过「展示过」并追到本人点选（第 2 档）。"""
    from pathlib import Path
    from guji_manager import answerer as A
    cfg = Path(SS.__file__).resolve().parent.parent / "config"
    rows = lambda n: [ln.split("\t")[0] for ln in (cfg / n).read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    named = rows("tier2_close_ok.tsv")
    assert named and set(named) <= set(rows("cluster_shown.txt"))
    assert all(A._tiers().get(i) == 2 for i in named)


def test_dry_run_says_why_when_a_later_filter_drops_a_card():
    st = {}
    SS._drop_why(st, [{"item": {"id": "a"}}, {"item": {"id": "b"}}], [{"item": {"id": "b"}}], "整册本轮不结案")
    assert st["why_open"] == {"a": "整册本轮不结案"}


def test_unreadable_skip_registry_is_named(monkeypatch):
    def boom():
        raise SS.SkipRegistryUnreadable("读不到")
    monkeypatch.setattr(SS, "skip_items", boom)
    st = {}
    assert SS.plan([{"id": "i1", "state": "open", "u": 1, "cell": "1:1:1"}], [], stats=st) == []
    assert "保护名单读不到" in st["why_open"]["i1"]

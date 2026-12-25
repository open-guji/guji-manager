"""补框（uid anchor-fill --ai）的排除规则与「无框无 u」单列（CV4／CV0 12-24）。"""
import json
from types import SimpleNamespace as NS

from guji_manager import u_migrate as M


def _ev(eid, u=None, batch=None, bbox=None, level="ai"):
    a = {}
    if u is not None:
        a["u"] = u
    if bbox:
        a["bbox"] = bbox
    return NS(id=eid, kind="confirm", batch=batch, payload={"level": level},
              target=NS(unit="cell", key="1:2:3:4", anchor=a))


def test_boxless_ai_nou_lists_events_without_u_and_box():
    evs = [_ev("e1"), _ev("e2", u=5), _ev("e3", bbox=[1, 2, 3, 4]), _ev("e4", level="human")]
    out = M.boxless_ai_nou(evs, set(), lambda e: True)
    assert [e.id for e in out] == ["e1"]
    assert [e.id for e in M.boxless_ai_pins(evs, set(), lambda e: True)] == ["e2"]


def test_anchor_exclude_reads_file_not_code(tmp_path, monkeypatch):
    f = tmp_path / "ex.json"
    f.write_text(json.dumps({"batches": ["M-qtw-ctxredo-1222", "Z-*"], "events": ["evt_R-x-zuzi_000013"], "books": ["09"]}), encoding="utf-8")
    monkeypatch.setenv("GUJI_ANCHOR_EXCLUDE_FILE", str(f))
    r = M.anchor_exclude_rules(tmp_path / "fb")
    void = {"evt_void_000001"}
    why = lambda e, b="1": M.why_anchor_excluded(e, b, r, void)
    assert why(_ev("evt_M-qtw-ctxredo-1222_000015", u=1))                    # 按批名
    assert why(_ev("evt_Z-abc_000001", u=1))                                 # 批名前缀
    assert why(_ev("evt_R-x-zuzi_000013", u=1))                              # 按单条事件
    assert why(_ev("evt_other_000001", u=1), "09")                           # 整册
    assert why(_ev("evt_void_000001", u=1)) == "事件已作废"
    assert why(_ev("evt_other_000001", u=1)) is None


def test_anchor_exclude_missing_file_means_no_rules(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_ANCHOR_EXCLUDE_FILE", str(tmp_path / "nope.json"))
    r = M.anchor_exclude_rules(tmp_path)
    assert not (r["batches"] or r["events"] or r["books"])


def test_missing_exclude_file_is_flagged(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_ANCHOR_EXCLUDE_FILE", str(tmp_path / "nope.json"))
    assert M.anchor_exclude_rules(tmp_path).get("missing")
    f = tmp_path / "ok.json"
    f.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("GUJI_ANCHOR_EXCLUDE_FILE", str(f))
    assert not M.anchor_exclude_rules(tmp_path).get("missing")      # 存在但没条目＝正常


def test_central_global_list_used_when_no_env(tmp_path, monkeypatch):
    monkeypatch.delenv("GUJI_ANCHOR_EXCLUDE_FILE", raising=False)
    r = M.anchor_exclude_rules(tmp_path, central=lambda: json.dumps({"events": ["evt_a_000001"]}))
    assert r["events"] == ["evt_a_000001"] and not r.get("missing")
    assert M.anchor_exclude_rules(tmp_path, central=lambda: None).get("missing")        # 读不到＝没读到
    assert M.anchor_exclude_rules(tmp_path, central=lambda: "not json").get("missing")

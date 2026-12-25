"""产物标 human、中心库／事件里查不到人裁或 AI 事件的格＝来源不明，不当人裁（GM2 12-25，CV2 口径；没写 level 的旧事件仍是人裁）。"""
from guji_manager import pin_level as PL
from guji_manager.machine_audit import audit_cells


def test_human_kind_unverified():
    ai, hum = frozenset({"01:1:1:2"}), frozenset({"01:1:1:3"})
    assert PL.human_kind("01:1:1:1", True, ai, None, hum) == PL.UNVERIFIED          # 两个名单里都没有
    assert PL.human_kind("01:1:1:2", True, ai, None, hum) == "ai"
    assert PL.human_kind("01:1:1:3", True, ai, None, hum) == "human"
    assert PL.human_kind("01:1:1:1", True, ai, "human", hum) == "human"             # 产物自带级别＝human 照认
    assert PL.human_kind("01:1:1:1", True, ai, "library", hum) == PL.UNVERIFIED     # library＝级别未知
    assert PL.human_kind("01:1:1:1", True, ai, None, None) == "human"               # 没给人裁名单＝老行为
    assert PL.human_kind("01:1:1:1", True, None, None, hum) == PL.HUMAN_UNSPLIT
    assert PL.human_kind("01:1:1:1", False, ai, None, hum) is None


def test_human_pin_keys_by_key_and_u():
    class DC:
        def rows_page(self, ws, since_seq=0, level=None):
            rows = {"human": [{"kind": "confirm", "unit": "cell", "cell_key": "01:1:1:3", "book": "01", "u": 7},
                              {"kind": "confirm", "unit": "cell", "cell_key": None, "book": "01", "u": 9}],
                    "reader": []}[level]
            return rows, 1, False
    keys = PL.human_pin_keys("ws", client=DC(), addr_of_u=lambda b, u: {7: "1:1:3", 9: "2:2:2"}.get(u))
    assert keys == {"01:1:1:3", "01:2:2:2"}


def test_audit_counts_unverified_as_machine_change():
    old, new = {"1:1:1": "甲"}, {"1:1:1": "乙"}
    sig = {"1:1:1": {"prov": "human", "ref": "丙", "channel": "human"}}
    r = audit_cells("01", old, new, sig, lambda a, b: False, frozenset(), frozenset())
    assert r["n_human"] == 0 and r["n_human_unverified"] == 1 and len(r["rows"]) == 1


def test_voided_cell_not_human():
    ai, hum, vd = frozenset(), frozenset({"01:1:1:3"}), frozenset({"01:1:1:1", "01:1:1:3"})
    assert PL.human_kind("01:1:1:1", True, ai, None, hum, vd) == PL.VOIDED
    assert PL.human_kind("01:1:1:3", True, ai, None, hum, vd) == "human"      # 作废了但另有现行人裁
    assert PL.human_kind("01:1:1:9", True, ai, None, hum, vd) == PL.UNVERIFIED


def test_voided_cell_keys():
    rows = [[1, '{"kind":"confirm","unit":"cell","cell_key":"01:1:1:1"}'],
            [2, '{"kind":"confirm","unit":"cell","book":"01","u":9}']]
    calls = []
    def q(sql, p):
        calls.append(p)
        return rows if p[1] == 0 else []
    assert PL.voided_cell_keys("ws", query=q, addr_of_u=lambda b, u: "2:2:2") == {"01:1:1:1", "01:2:2:2"}


def test_same_u_other_volume_not_confused():
    """u 只在册内唯一：另一册的同 u 作废行/人裁行不影响本册格（键带册号）。"""
    rows = [[1, '{"kind":"confirm","unit":"cell","book":"25","u":5969}']]
    q = lambda sql, p: rows if p[1] == 0 else []
    keys = PL.voided_cell_keys("ws", query=q, addr_of_u=lambda b, u: {"25": "34:4:2a", "05": "37:1:7"}[b])
    assert "05:37:1:7" not in keys and "25:34:4:2a" in keys


def test_workspace_ai_pins_unions_voided_without_human(monkeypatch, tmp_path):
    (tmp_path / "workspace.yaml").write_text("id: wsx\n", encoding="utf-8")
    monkeypatch.setattr(PL, "ai_pin_keys", lambda ws, events_dir=None: frozenset({"01:1:1:1"}))
    monkeypatch.setattr(PL, "voided_cell_keys", lambda ws, **k: frozenset({"01:2:2:2", "01:3:3:3"}))
    monkeypatch.setattr(PL, "human_pin_keys", lambda ws, **k: frozenset({"01:3:3:3"}))
    import guji_manager.datastore.workcopy as WC
    monkeypatch.setattr(WC, "data_dir", lambda ws: tmp_path)
    assert PL.workspace_ai_pins(tmp_path) == {"01:1:1:1", "01:2:2:2"}
    monkeypatch.setattr(PL, "voided_cell_keys", lambda ws, **k: None)
    assert PL.workspace_ai_pins(tmp_path) == {"01:1:1:1"}


def test_vision_source_actor_user_no_level_not_human_truth():
    from guji_manager.feedback.levels import is_human_truth
    e = {"actor": "user", "kind": "confirm", "payload": {"v": "confirm", "shape": "字", "source": "vision"}}
    assert not is_human_truth(e)

from datetime import date

from guji_manager import ai_basis as A


_BASE = dict(A.table())


def _p(**k):
    return {"v": "confirm", "level": "ai", "shape": "曰", **k}


def test_unregistered_basis_refused_free_text_and_empty():
    assert "必须是登记过的类别" in A.basis_problem(_p(basis="AI 字＝现行包整理本字", basis_class="整理本同字"))
    assert "ref_same" in A.basis_problem(_p(basis="整理本同字＋文意", basis_class="整理本同字"))
    assert "必须是登记过的类别" in A.basis_problem(_p())
    assert A.basis_problem({"v": "confirm", "level": "human", "shape": "曰"}) is None      # 人裁不走


def test_wenyi_payload_values_checked():
    ok = _p(basis="wenyi_2lu", ref="曰", machine="日")
    assert A.basis_problem(ok) is None
    assert "ref" in A.basis_problem({**ok, "ref": ""})                 # 键在、值空：旧闸放过，现在拒
    assert "ref" in A.basis_problem({**ok, "ref": "曰日"})
    assert "machine" in A.basis_problem({**ok, "machine": "〓"})
    assert A.basis_problem({**ok, "ref": "", "no_cand_ok": True}) is None


def test_ref_same_machine_same_and_user_rule():
    assert A.basis_problem(_p(basis="ref_same", ref="曰", pair_kind="无异字")) is None
    assert A.basis_problem(_p(basis="ref_same", ref="日", pair_kind="无异字"))
    assert A.basis_problem(_p(basis="machine_same", machine="曰", pair_kind="无异字")) is None
    assert A.basis_problem(_p(basis="machine_same", machine="日"))
    assert A.basis_problem(_p(basis="user_rule", basis_note="用户口径"))
    assert A.basis_problem(_p(basis="user_rule", basis_note="用户 12-24 口径 cmsg_ab12"))is None


def test_mode_warn_does_not_block_enforce_does(monkeypatch, capsys):
    p = _p(basis="自由文本")
    monkeypatch.setattr(A, "table", lambda: {**_BASE, "mode": "warn", "warn_until": "2099-01-01"})
    assert A.mode() == "warn" and A.gate(p, where="k") is None and "警告档" in capsys.readouterr().err
    monkeypatch.setattr(A, "table", lambda: {**_BASE, "mode": "warn", "warn_until": "2020-01-01"})
    assert A.mode(date(2026, 12, 28)) == "warn" and A.overdue(date(2026, 12, 28)) and A.gate(p) is None     # 到期不自动转拦，只升级告警（总管 12-28）
    monkeypatch.setattr(A, "table", lambda: {**_BASE, "mode": "enforce"})
    assert A.gate(p)


def test_registry_covers_codes_used_in_guard():
    """闸里写死比较的 basis 代码都要登记，防登记表落后于代码。"""
    import re
    from pathlib import Path
    src = (Path(A.__file__).parent / "release_write_guard.py").read_text(encoding="utf-8")
    used = set(re.findall(r'basis"\)\s*(?:==|in \()\s*\(?"([a-z_0-9]+)"', src)) | {"ai_nochar", "nochar_ack"}
    assert not [b for b in used if A.code_of(b) is None], used


def test_basis_supplement_writes_registered_code():
    from guji_manager import ai_basis as AB, basis_supplement as BS, basis_class as BC
    for cls in BC.ALL_CLASSES:
        assert AB.code_of(BS._basis_code(cls)) is not None, cls


def test_pair_kind_recomputed_not_trusted():
    # 日曰是混用字组：自报「形近异义」会被复算顶回，自报「混用」也不放（走文意规则）
    assert A.pair_kind("曰", "日曰") == "混用"
    w = A.basis_problem(_p(basis="ref_same", ref="曰", cand="日曰", pair_kind="形近异义"))
    assert w and "不符" in w
    assert "混用" in A.basis_problem(_p(basis="ref_same", ref="曰", cand="日曰", pair_kind="混用"))
    assert A.pair_kind("曰", "曰") == "无异字"
    assert A.basis_problem(_p(basis="ref_same", ref="曰", cand="曰", pair_kind="无异字")) is None
    assert "pair_kind" in A.basis_problem(_p(basis="ref_same", ref="曰"))


def test_revert_needs_event_ids_and_reason():
    ok = _p(basis="revert", revert_of=["evt_1"], revert_reason="撤回：读错")
    assert A.basis_problem(ok) is None
    assert A.basis_problem({**ok, "revert_of": []}) and A.basis_problem({**ok, "revert_reason": ""})


def test_pair_kind_uses_same_competitive_rule_as_overwrite_hold():
    # 日曰（混用）：排第 4 且分数低 → 不计；排第 2／分数贴近 → 计（和补 □ 拦同一条规则）
    base = _p(basis="ref_same", ref="曰", pair_kind="无异字")
    assert A.basis_problem({**base, "cand": "曰曰丑日"}) is None
    assert A.basis_problem({**base, "cand": "曰日子丑"}) and "不符" in A.basis_problem({**base, "cand": "曰日子丑"})
    assert A.basis_problem({**base, "cand": "曰丑日", "cand_scores": {"曰": 0.9, "日": 0.5}}) is None
    assert A.basis_problem({**base, "cand": "曰丑日", "cand_scores": {"曰": 0.9, "日": 0.895}})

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
    assert A.basis_problem(_p(basis="ref_same", ref="曰")) is None
    assert A.basis_problem(_p(basis="ref_same", ref="日"))
    assert A.basis_problem(_p(basis="machine_same", machine="曰")) is None
    assert A.basis_problem(_p(basis="machine_same", machine="日"))
    assert A.basis_problem(_p(basis="user_rule", basis_note="用户口径"))
    assert A.basis_problem(_p(basis="user_rule", basis_note="用户 12-24 口径 cmsg_ab12"))is None


def test_mode_warn_does_not_block_enforce_does(monkeypatch, capsys):
    p = _p(basis="自由文本")
    monkeypatch.setattr(A, "table", lambda: {**_BASE, "mode": "warn", "warn_until": "2099-01-01"})
    assert A.mode() == "warn" and A.gate(p, where="k") is None and "警告档" in capsys.readouterr().err
    monkeypatch.setattr(A, "table", lambda: {**_BASE, "mode": "warn", "warn_until": "2020-01-01"})
    assert A.mode(date(2026, 12, 28)) == "enforce" and A.gate(p)                   # 到期自动从严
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

import json

from guji_manager.feedback import seg_shown as S


def _cfg(tmp_path):
    """自带假数据，不依赖线上配置（线上 skip 会随用户答复清空）。"""
    f = tmp_path / "seg_shown_pending.json"
    f.write_text(json.dumps({
        "skip": [
            {"id": "e1", "book": "78", "u": 14502, "char": "士", "card": "pi_a"},
            {"id": "e2", "book": "43", "u": 127, "char": "以", "card": "pi_b", "hold": True},
            {"id": "e3", "book": "30", "u": 70, "char": "第", "card": "pi_c"},
        ],
        "allow": ["pi_c"],
    }, ensure_ascii=False), encoding="utf-8")
    return f


def test_default_blocks_and_switch_releases_except_hold(monkeypatch, tmp_path):
    f = _cfg(tmp_path)
    monkeypatch.delenv("GUJI_SEG_SHOWN_LAND", raising=False)
    assert S.blocked("78", 14502, "士", f)
    assert S.blocked("43", 127, "以", f)
    monkeypatch.setenv("GUJI_SEG_SHOWN_LAND", "1")
    assert S.blocked("78", 14502, "士", f) == ""
    assert S.blocked("43", 127, "以", f)      # hold 行仍拦
    assert S.blocked("30", 70, "第", f) == ""  # 卡号在 allow 里放行


def test_allow_releases_without_switch(monkeypatch, tmp_path):
    f = _cfg(tmp_path)
    monkeypatch.delenv("GUJI_SEG_SHOWN_LAND", raising=False)
    assert S.blocked("30", 70, "第", f) == ""

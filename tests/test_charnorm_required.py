import json

import pytest

from guji_manager.charnorm import NormMissing, required_norm


def test_required_norm_stops_when_registered_table_missing(tmp_path):
    (tmp_path / ".norm_expected.json").write_text(json.dumps({"expected": ["config/codepoints.yaml"]}), encoding="utf-8")
    with pytest.raises(NormMissing):
        required_norm(tmp_path, "01")
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "codepoints.yaml").write_text("codepoints:\n  刪: 删\n", encoding="utf-8")
    assert required_norm(tmp_path, "01").map == {"刪": "删"}


def test_land_text_swap_collect_use_required_norm():
    """落字入口（land_text／swap booktext／collect）读本书归一表一律走 required_norm，不再 codepoints_of 悄悄退字面比。"""
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1] / "guji_manager"
    for rel in ("land_text.py", "swap/booktext.py", "collect.py"):
        s = (root / rel).read_text(encoding="utf-8")
        assert "required_norm" in s and "codepoints_of(" not in s, rel

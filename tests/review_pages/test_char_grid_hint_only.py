"""char_grid hint_only（GM2 12-22，表格页）：预填字只提示、不默认选中；缺省行为不变。"""
import json
import re

from guji_manager.review_pages import build as B

PNG = "data:image/png;base64,iVBORw0KGgo="


def _data(html):
    return json.loads(re.search(r"const D=(\{.*?\});const NOF", html, re.S).group(1))


def _build(tmp_path, **kw):
    out = tmp_path / "p.html"
    B.build("char_grid", [{"id": "05:1:100001:1", "pre": "一", "cov": 0.5, "img": PNG}], "05", str(out), **kw)
    return out.read_text(encoding="utf-8")


def test_hint_only_flag(tmp_path):
    assert _data(_build(tmp_path, hint_only=True)).get("hint_only") is True
    assert "hint_only" not in _data(_build(tmp_path))

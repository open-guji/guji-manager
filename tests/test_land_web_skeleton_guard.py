"""land-web 骨架目录不得重置真工作区的 .central-state.json（史記 12-23：base 只剩 44 条）。"""
import json

import pytest

from guji_manager import land_web


def _state(data, base, **kw):
    data.mkdir(parents=True, exist_ok=True)
    (data / ".central-state.json").write_text(json.dumps({"ws": "w", "rev": 1, "base": base, **kw}), encoding="utf-8")


def test_real_workspace_refused(tmp_path):
    _state(tmp_path, {"books/a.yaml": "x", "anchors/04.jsonl": "y", "products/p": "z"})
    with pytest.raises(SystemExit) as e:
        land_web._refuse_real_workspace(tmp_path)
    assert "真工作区" in str(e.value)
    assert "anchors/04.jsonl" in json.loads((tmp_path / ".central-state.json").read_text())["base"]


def test_skeleton_dirs_allowed(tmp_path):
    land_web._refuse_real_workspace(tmp_path)                       # 没有状态
    _state(tmp_path, {})                                            # 旧骨架（无标记、空基准）
    land_web._refuse_real_workspace(tmp_path)
    _state(tmp_path, {"books/a.yaml": "x", "config/codepoints.yaml": "y", "feedback/events/a.jsonl": "z"})   # 旧骨架拉过
    land_web._refuse_real_workspace(tmp_path)
    _state(tmp_path, {"anchors/x": "y"}, land_web_skeleton=True)    # 带骨架标记
    land_web._refuse_real_workspace(tmp_path)

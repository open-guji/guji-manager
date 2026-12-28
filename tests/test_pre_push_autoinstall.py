"""测试启动自动装推前钩子（12-28 总管：新克隆的仓库 .git/hooks 是空的，dev 的 import 环红着也能推）。
只在没有 pre-push、没设 core.hooksPath 时装；已有的个人钩子不动。"""
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _repo(tmp_path):
    r = tmp_path / "r"
    (r / "scripts").mkdir(parents=True)
    shutil.copy(ROOT / "scripts" / "install_pre_push.sh", r / "scripts" / "install_pre_push.sh")
    subprocess.run(["git", "init", "-q", str(r)], check=True)
    return r


def test_installs_when_missing_and_keeps_personal_hook(tmp_path):
    from tests.conftest import _ensure_pre_push_hook
    r = _repo(tmp_path)
    hook = r / ".git" / "hooks" / "pre-push"
    assert not hook.exists()
    _ensure_pre_push_hook(str(r))
    assert hook.exists() and "test_import_cycles" in hook.read_text(encoding="utf-8")
    hook.write_text("#!/bin/sh\necho mine\n", encoding="utf-8")        # 个人钩子：再跑一次不能被盖掉
    _ensure_pre_push_hook(str(r))
    assert "echo mine" in hook.read_text(encoding="utf-8")


def test_respects_core_hooks_path(tmp_path):
    from tests.conftest import _ensure_pre_push_hook
    r = _repo(tmp_path)
    subprocess.run(["git", "-C", str(r), "config", "core.hooksPath", str(tmp_path / "elsewhere")], check=True)
    _ensure_pre_push_hook(str(r))
    assert not (r / ".git" / "hooks" / "pre-push").exists()

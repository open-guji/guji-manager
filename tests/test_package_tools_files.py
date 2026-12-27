"""打包检查（GM3 审查 12-27）：tools/dianjiao 下除 archive 外的每个文件都必须被 pyproject 的 package-data 收进安装包，
装成 wheel 后 ``guji_manager`` 里按 ``parents[1]/tools/dianjiao`` 找名单和脚本才找得到（旧版 wheel 整个没有 tools/，
write_notes.py、release_bench.py、停落名单等在 wheel 装法下读不到）。"""
import fnmatch
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DJ = ROOT / "tools" / "dianjiao"


def _tree():
    return [p.relative_to(DJ).as_posix() for p in DJ.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and "archive" not in p.relative_to(DJ).parts and p.suffix != ".pyc"]


def test_every_dianjiao_file_matches_package_data():
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]
    pats = cfg["package-data"]["tools.dianjiao"]
    files = _tree()
    assert files
    # fnmatch 的 * 会跨目录，和 setuptools 的 glob 比略宽，所以下面另有真实打 wheel 的测试
    missing = [f for f in files if not any(fnmatch.fnmatch(f, pat) for pat in pats)]
    assert not missing, f"这些 tools/dianjiao 文件没进安装包（pyproject package-data）：{missing}"
    assert "tools.dianjiao*" in cfg["packages"]["find"]["include"]


@pytest.mark.slow
def test_built_wheel_contains_every_dianjiao_file(tmp_path):
    pytest.importorskip("setuptools")
    r = subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "-q", str(ROOT), "-w", str(tmp_path)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip(f"本机打不了 wheel：{r.stderr[-200:]}")
    whl = next(tmp_path.glob("*.whl"))
    inside = {n[len("tools/dianjiao/"):] for n in zipfile.ZipFile(whl).namelist() if n.startswith("tools/dianjiao/")}
    missing = [f for f in _tree() if f not in inside]
    assert not missing, f"wheel 里缺：{missing}"

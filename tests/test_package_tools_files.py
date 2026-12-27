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


#: 必带文件（缺了测试就红）：停落类读取处缺登记表＝读不出＝全停（GM2 12-27 放行硬条件），装包若漏了它线上整本不落字。
REQUIRED = ["ai_hold/账校准登记表.tsv", "ai_hold/停落名单-页.tsv", "ai_hold/停落名单-u.tsv", "ai_hold/换图待核.tsv", "ai_hold/已按页核过册.tsv"]


def test_required_registry_files_exist_and_are_packaged():
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]
    pats = cfg["package-data"]["tools.dianjiao"]
    gone = [f for f in REQUIRED if not (DJ / f).is_file()]
    assert not gone, f"必带文件不在仓里：{gone}（旧三份名单撤掉前不许删；要撤先改本列表并经 GM2 签字）"
    unpacked = [f for f in REQUIRED if not any(fnmatch.fnmatch(f, pat) for pat in pats)]
    assert not unpacked, f"必带文件没被 package-data 收进安装包：{unpacked}"


def test_registry_readable_from_checkout():
    """检出装法：默认路径能读到登记表且读得出（读不出＝全停，GM2 12-27）。"""
    from guji_manager import account_registry as R
    rows = R.read()
    assert rows and R.REGISTRY_F.is_file()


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
    assert not [f for f in REQUIRED if f not in inside], "wheel 里缺必带的登记表／名单"


@pytest.mark.slow
def test_registry_readable_from_installed_wheel(tmp_path):
    """wheel 装法：把 wheel 解到干净目录，只靠它 import account_registry，用默认路径读登记表。"""
    pytest.importorskip("setuptools")
    r = subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "-q", str(ROOT), "-w", str(tmp_path / "w")],
                       capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip(f"本机打不了 wheel：{r.stderr[-200:]}")
    site = tmp_path / "site"
    zipfile.ZipFile(next((tmp_path / "w").glob("*.whl"))).extractall(site)
    code = ("import sys; sys.path.insert(0, %r); from guji_manager import account_registry as R; "
            "import pathlib; assert str(pathlib.Path(R.__file__)).startswith(%r), R.__file__; rows = R.read(); print(len(rows))") % (str(site), str(site))
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd=str(tmp_path))
    assert out.returncode == 0, f"wheel 装法读不到登记表：{out.stderr[-300:]}"
    assert int(out.stdout.strip()) > 0

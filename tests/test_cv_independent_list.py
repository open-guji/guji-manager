"""tests/cv_independent.txt 里列的文件都还在（深度清理二期 12-07）。

名单由 scripts/cv_core_split.py 串行跑覆盖率生成（约 5 分钟），太慢不进 CI；挪了、改名、删了测试文件却没重算名单时，
这里先红：名单里的旧路径不再匹配任何文件，cv 仓 `--cv-core` 就会多跑（安全方向），但名单已悄悄过期。
修法：`python scripts/cv_core_split.py` 重算名单。"""
from pathlib import Path

_TESTS = Path(__file__).resolve().parent
_ROOT = _TESTS.parent


def test_cv_independent_paths_exist():
    lines = [ln.strip() for ln in (_TESTS / "cv_independent.txt").read_text(encoding="utf-8").splitlines()]
    paths = [ln for ln in lines if ln and not ln.startswith("#")]
    assert paths, "名单是空的"
    missing = [p for p in paths if not (_ROOT / p).is_file()]
    assert not missing, f"cv_independent.txt 里这些文件已不在，跑 python scripts/cv_core_split.py 重算：{missing}"
    assert len(paths) == len(set(paths)), "名单有重复行"

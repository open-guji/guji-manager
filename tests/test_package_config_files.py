"""打包检查（SGW／GM4 12-25）：guji_manager/config 下每个文件都必须被 pyproject 的 package-data 收进安装包，逐个和仓里比对，不手写名单。
0.8.146 及以前 blank_pages.json、zero_text_known.json、auto_land_hold.json、non_variant_pairs.json、pair_clf_stopped.json 没进安装包，
装好的 manager 读不到，读不到又当空名单，闸就漏拦。"""
import fnmatch
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_every_config_file_is_in_package_data():
    pats = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]["package-data"]["guji_manager"]
    files = [p.relative_to(ROOT / "guji_manager").as_posix() for p in (ROOT / "guji_manager" / "config").rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    assert files
    missing = [f for f in files if not any(fnmatch.fnmatch(f, pat) for pat in pats)]
    assert not missing, f"这些 config 文件没进安装包（pyproject package-data）：{missing}"


def test_auto_land_hold_unreadable_fails_closed(monkeypatch, tmp_path):
    import guji_manager.online_lists as OL
    real = Path.read_text

    def boom(self, *a, **k):
        if self.name == "auto_land_hold.json":
            raise FileNotFoundError(self)
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", boom)
    why = OL.auto_land_held(str(tmp_path / "anyws"))
    assert why and "读不到" in why

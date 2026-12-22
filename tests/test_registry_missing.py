"""guji corpus/model/font registry：旧表登记的文件本机缺了，cv 抛 RegistryMissingFiles → 一行 ✗、退出码非零；--drop-missing 才删条目；旧 cv 照跑。"""
import argparse

import pytest

from guji_manager.cli_model import rewrite_registry


class RegistryMissingFiles(RuntimeError):
    def __init__(self, registry, kept):
        self.registry, self.kept = registry, kept
        super().__init__("缺")


def test_missing_files_is_one_line_error():
    def build(**kw):
        raise RegistryMissingFiles("config/model-registry.json", ["models/a.pt", "models/b.pt"])
    with pytest.raises(SystemExit) as ei:
        rewrite_registry(build, argparse.Namespace(drop_missing=False))
    msg = str(ei.value)
    assert msg.startswith("✗") and "models/a.pt" in msg and "models/b.pt" in msg and "--drop-missing" in msg and "\n" not in msg


def test_drop_missing_passed_and_old_cv_still_runs():
    seen = {}

    def build(drop_missing=False):
        seen["d"] = drop_missing
        return {"items": 1}
    assert rewrite_registry(build, argparse.Namespace(drop_missing=True)) == {"items": 1} and seen["d"] is True
    assert rewrite_registry(lambda: {"items": 2}, argparse.Namespace(drop_missing=False)) == {"items": 2}   # 旧 cv 的 build_registry 没有参数
    with pytest.raises(SystemExit, match="太旧"):
        rewrite_registry(lambda: {}, argparse.Namespace(drop_missing=True))
    with pytest.raises(RuntimeError):                       # 别的 RuntimeError 不吞
        rewrite_registry(lambda **k: (_ for _ in ()).throw(RuntimeError("别的")), argparse.Namespace(drop_missing=False))

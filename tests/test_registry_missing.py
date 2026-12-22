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


def test_rulings_dir_missing_is_not_zero(tmp_path, monkeypatch, capsys):
    """文意裁定在中心库 ctx_ruling 表，本机 feedback/rulings 没拉下来而库里这册有裁定：不能当 0 条放行（12-22）。"""
    from types import SimpleNamespace
    from guji_manager import collect as C
    d = tmp_path / "main" / "99k3i35yww" / "feedback" / "rulings"
    st = SimpleNamespace(log=SimpleNamespace(events_dir=d))
    monkeypatch.setattr(C, "_central_ruling_rows", lambda ws, book: 1)
    with pytest.raises(SystemExit, match="没有文意裁定文件"):
        C._rulings_dir_check(st, "4")
    monkeypatch.setattr(C, "_central_ruling_rows", lambda ws, book: 0)          # 库里确实没有：照常
    C._rulings_dir_check(st, "4")
    monkeypatch.setattr(C, "_central_ruling_rows", lambda ws, book: None)       # 问不到：也报错，不当 0 条
    with pytest.raises(SystemExit, match="不能当 0 条裁定放行"):
        C._rulings_dir_check(st, "4")
    monkeypatch.setenv("GUJI_RULINGS_OPTIONAL", "1")
    monkeypatch.setattr(C, "_central_ruling_rows", lambda ws, book: 1)
    C._rulings_dir_check(st, "4")
    d.mkdir(parents=True)
    (d / "x.jsonl").write_text("{}\n")
    monkeypatch.delenv("GUJI_RULINGS_OPTIONAL")
    C._rulings_dir_check(st, "4")                                                # 目录有文件：不查库

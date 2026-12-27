"""登记表缺失／空／乱码时，停落类读取处必须从严（GM3 12-27；GM2 签发条件「登记表读不出时，暂缓册按全部暂缓」）。
现状（dev 7c695b8）缺失＝放开，故先标 xfail(strict=True)：GM4 改成从严后这些测试会翻成「意外通过」而红，届时删掉 xfail 标记即可。"""
import pytest

from guji_manager import account_registry as R
from guji_manager import online_lists as O

BAD = ("missing", "empty", "garbage")


def _path(tmp_path, kind):
    p = tmp_path / "reg.tsv"
    if kind == "empty":
        p.write_text("", encoding="utf-8")
    elif kind == "garbage":
        p.write_text("garbage\nnot\ta\ttable\n", encoding="utf-8")
    return p


@pytest.mark.xfail(strict=True, reason="登记表缺失＝放开（GM4 待改成统一抛 RegistryUnreadable）")
@pytest.mark.parametrize("kind", ["missing"])
@pytest.mark.parametrize("fn", ["load", "holds", "vol_holds", "covered"])
def test_missing_registry_must_raise(tmp_path, kind, fn):
    p = _path(tmp_path, kind)
    args = {"load": (p,), "holds": ("auto_land_hold", p), "vol_holds": ("skip_vol_hold", "988g89tszv", p), "covered": ("settle_skip", p)}[fn]
    with pytest.raises(Exception):
        getattr(R, fn)(*args)


@pytest.mark.xfail(strict=True, reason="登记表空文件时 holds/vol_holds/covered 抛 IndexError（应统一抛明确的 RegistryUnreadable）")
@pytest.mark.parametrize("fn", ["holds", "vol_holds", "covered"])
def test_empty_registry_raises_clear_error(tmp_path, fn):
    p = _path(tmp_path, "empty")
    args = {"holds": ("auto_land_hold", p), "vol_holds": ("skip_vol_hold", "988g89tszv", p), "covered": ("settle_skip", p)}[fn]
    with pytest.raises(getattr(R, "RegistryUnreadable", ValueError)):
        getattr(R, fn)(*args)

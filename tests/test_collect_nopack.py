# -*- coding: utf-8 -*-
"""无包册跳过（12-25）：只有查到「确实没有 ★main」才跳；取包信息出错不跳。"""
from guji_manager.collect import no_pack_vols


def test_nopack_only_when_missing_not_on_error():
    labels = {"02": "main-x", "03": None, "04": ""}

    def f(b):
        if b == "05":
            raise OSError("boom")
        return labels.get(b)
    got = no_pack_vols(["02", "03", "04", "05"], f)
    assert sorted(got) == ["03", "04"] and "无产物包" in got["03"]


def test_all_have_pack():
    assert no_pack_vols(["1", "2"], lambda b: "m") == {}

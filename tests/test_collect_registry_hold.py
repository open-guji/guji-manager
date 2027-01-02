from guji_manager.collect import registry_held_vols


def test_registry_hold_skips_whole_vol_before_votes():
    """collect_hold 登记停收的册在收票之前整册跳过（GM4 干跑 52352807386：脉经 1–6 仍会收票并计划写 160 条人裁事件）；没登记的册照收。"""
    hold = lambda ws, b: "登记停收（x）" if (ws, b) in {("W", "02"), ("W", "6")} else None   # noqa: E731
    got = registry_held_vols("W", ["01", "02", "6", "07"], hold)
    assert set(got) == {"02", "6"} and "登记停收" in got["02"]


def test_registry_unreadable_holds_every_vol():
    def boom(ws, b):
        raise OSError("登记表读不出")
    got = registry_held_vols("W", ["01", "02"], boom)
    assert set(got) == {"01", "02"} and "未检停" in got["01"]


def test_real_registry_holds_mai_jing_and_sanguozhi_vols():
    """用现行登记表：脉经 1–6、三国志 01/02/07/13 被挡（新包账未入），其余不被登记挡。"""
    got = registry_held_vols("99k3i35yww", ["1", "2", "3", "4", "5", "6", "7"])
    assert set(got) == {"1", "2", "3", "4", "5", "6"}
    got = registry_held_vols("988g44mdch", ["01", "02", "03", "06", "07", "11", "13", "14"])
    assert set(got) == {"01", "02", "07"}     # 01-01 10:16Z：03 05 06 08 09 10 11 14 已入账放开；22:00Z 13 入账读回一致放开
    assert set(registry_held_vols("988g25ri0x", ["01", "03"])) == set()


def test_hanshu_only_07_held():
    assert set(registry_held_vols("988g89tszv", ["06", "07", "08"])) == {"07"}

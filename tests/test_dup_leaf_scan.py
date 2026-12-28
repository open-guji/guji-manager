# -*- coding: utf-8 -*-
from __future__ import annotations

import json

from guji_manager.ops import dup_leaf_scan as D


def _t(seed: str, n: int = 160) -> str:
    import random
    chars = "天地玄黃宇宙洪荒日月盈昃辰宿列張寒來暑往秋收冬藏閏餘成歲律呂調陽雲騰致雨露結為霜金生麗水玉出崑岡劍號巨闕珠稱夜光果珍李柰菜重芥薑"
    r = random.Random(seed)
    return "".join(r.choice(chars) for _ in range(n))


def test_identical_leaf_across_volumes_is_strong_and_registered_is_skipped():
    a = _t("甲")
    texts = {("059", 181): a, ("060", 94): a, ("060", 95): _t("乙"), ("061", 3): _t("丙")}
    r = D.scan(texts)
    assert [(p["a"], p["b"], p["档"]) for p in r["pairs"]] == [(("059", 181), ("060", 94), "强")]
    assert D.scan(texts, {("060", 94)})["pairs"] == []              # 已登 text_skip_pages 的放过


def test_same_title_different_body_is_weak_and_short_or_blank_pages_ignored():
    head, tail = "天地玄黃宇宙洪荒日月盈昃辰宿", "列張寒來暑往秋收冬藏閏餘成歲"
    a = head + _t("甲", 100) + tail
    b = head + _t("乙", 100) + tail      # 首尾同、中间不同：同题重出的样子
    r = D.scan({("078", 18): a, ("105", 35): b})
    assert all(p["档"] == "弱" for p in r["pairs"])
    assert D.scan({("1", 1): "短短短", ("1", 2): "短短短"})["pairs"] == []
    z = "□" * 20 + _t("丁", 60) + "□" * 20
    assert D.scan({("1", 1): z, ("1", 2): z})["pairs"] == []           # 首尾串里 □ 太多不比


def test_big_bucket_is_reported_not_compared():
    a = _t("甲")
    r = D.scan({("1", i): a for i in range(1, 12)}, max_bucket=8)
    assert r["pairs"] == [] and r["big_buckets"]


def test_load_volume_orders_columns(tmp_path):
    f = tmp_path / "01.char.json"
    f.write_text(json.dumps({"pages": [{"page": 3, "columns": [{"col": 2, "cells": [{"c": "乙"}]}, {"col": 1, "cells": [{"c": "甲"}, {"c": "丙"}]}]}]}))
    assert D.load_volume(f) == {3: "甲丙乙"}

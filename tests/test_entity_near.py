"""专名一字之差检查（tools/dianjiao/entity_near.py）：判法三条，和「标出的专名」定位到格。"""
import collections
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools" / "dianjiao"))
import entity_near as EN  # noqa: E402

NAMES = {"裘曰修", "程庭玉", "素問"}


class _LM:
    groups = ["日曰", "王玉", "大太"]

    def __init__(self, pick, p):
        self.pick, self.p = pick, p

    def groups_of(self, cs):
        return [i for i, g in enumerate(self.groups) if cs[0] in g]

    def judge(self, g, left, right):
        return SimpleNamespace(char=self.pick, p=self.p)


def test_verdict_rules():
    cnt = collections.Counter({"素間": 1, "素問": 90, "韓玉": 4, "韓王": 58})
    v = EN.verdict
    assert v("裘日修", "裘曰修", True, .97, NAMES, cnt) == "N1"
    assert v("素間", "素問", True, .95, set(), cnt) == "N1"           # 名表没有，靠次数
    assert v("韓玉", "韓王", True, .995, {"韓玉", "韓王"}, cnt) == "N1"
    assert v("裘日修", "裘曰修", True, .995, NAMES | {"裘日修"}, cnt) == "N2"  # 名表两种都有
    assert v("程庭王", "程庭玉", False, .5, NAMES, cnt) == "N3"       # 目录页，模型没主意
    assert v("素間", "素問", False, .5, NAMES, cnt) is None           # 两字名不单靠名表
    assert v("裘曰修", "裘日修", False, .5, NAMES, cnt) is None


def _book(tmp_path, text, ents):
    d = tmp_path / "bk" / "default"
    d.mkdir(parents=True)
    cells = [{"a": f"1:1:{i + 1}", "u": 100 + i, "c": c} for i, c in enumerate(text)]
    (d / "01.char.json").write_text(json.dumps({"pages": [{"columns": [{"cells": cells}]}]}), encoding="utf-8")
    es = [{"id": str(i), "type": "people", "u_start": 100 + a, "u_end": 100 + z} for i, (a, z) in enumerate(ents)]
    (d / "01.entity.json").write_text(json.dumps({"entities": es}), encoding="utf-8")
    return str(d / "01.entity.json")


def test_locates_cell(tmp_path):
    cnt, ents = EN.load_volume(_book(tmp_path, "尚書臣裘日修歷任", [(3, 5), (0, 0)]))
    assert dict(cnt) == {"裘日修": 1}                                  # 单字的不看
    (r,) = EN.check(ents, NAMES, cnt, _LM("曰", .99))
    assert r[:10] == ("bk", "01", "1:1:5", 104, "people", "裘日修", 2, "日", "曰", "N1")
    assert r[-1] == "尚書臣裘【日】修歷任"


def test_only_tagged_names_and_noisy_groups(tmp_path):
    cnt, ents = EN.load_volume(_book(tmp_path, "金玉滿堂大尉", [(4, 5)]))
    names = {"王滿堂", "太尉"}
    assert EN.check(ents, names, cnt, _LM("太", .99)) == []             # 没标成专名的不套；大太缺省不报
    assert [r[9] for r in EN.check(ents, names, cnt, _LM("太", .99), all_groups=True)] == ["N1"]


def test_variant_pairs_not_reported(tmp_path):
    cnt, ents = EN.load_volume(_book(tmp_path, "尚書臣裘日修歷任", [(3, 5)]))
    assert EN.check(ents, NAMES, cnt, _LM("曰", .99), variants={frozenset("日曰")}) == []

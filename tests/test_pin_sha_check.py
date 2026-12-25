"""钉版借库刻例图对中心库 patch_sha 复核；借库旧名别名；借到 0 行报错。"""
import pytest

from guji_manager.datastore.workcopy import parse_borrow
from guji_manager.ops import pin_sha_check as P


class _Src:
    def __init__(self, rows):
        self.rows_ = rows

    def rows(self, tbl, ws, cols=None, **kw):
        assert tbl == "glyph_instances"
        return self.rows_.get(ws, [])


def test_borrow_old_name_alias():
    assert parse_borrow("siku-zongmu").name == "96mid1ogzk"
    assert parse_borrow({"from": "siku-zongmu", "pin": 3}).name == "96mid1ogzk"
    assert parse_borrow("995ejelvk0").name == "995ejelvk0"


def test_central_diff_reports_changed_and_gone():
    items = [{"root": "borrow:siku-zongmu@g14", "path": "patches/a_1.png", "sha256": "aa", "type": "png"},
             {"root": "borrow:siku-zongmu@g14", "path": "patches/b_1.png", "sha256": "bb", "type": "png"},
             {"root": "borrow:siku-zongmu@g14", "path": "patches/c_1.png", "sha256": "cc", "type": "png"},
             {"root": "own", "path": "patches/z.png", "sha256": "zz", "type": "png"}]
    src = _Src({"96mid1ogzk": [{"instance_id": "a:1", "patch_sha": "aa"}, {"instance_id": "b:1", "patch_sha": "b2"}]})
    r = P.central_diff(items, src, prefix="borrow:")
    v = r["siku-zongmu@g14"]
    assert v["ws"] == "96mid1ogzk" and v["n"] == 3 and len(v["diff"]) == 2 and v["gone"] == 1
    assert "不一致" in P.refuse_text(r, "出号")


def test_central_diff_all_same_is_empty():
    items = [{"root": "borrow:96mid1ogzk", "path": "patches/a_1.png", "sha256": "aa", "type": "png"}]
    r = P.central_diff(items, _Src({"96mid1ogzk": [{"instance_id": "a:1", "patch_sha": "aa"}]}), prefix="borrow:")
    assert not any(v["diff"] for v in r.values())

"""glyph_restore_patch：按名单、按来源快照恢复刻例图的写前守卫与干跑（殿本 12-06 刷图换错 125 条）。"""
import hashlib
import sqlite3

import cv2
import numpy as np

from guji_manager.ops import glyph_restore_patch as R


def _png(v):
    img = np.full((32, 32), 255, np.uint8)
    img[8:24, 8 + v:24] = 0
    return cv2.imencode(".png", img)[1].tobytes()


def _db(tmp_path, rows):
    p = tmp_path / "g.db"
    c = sqlite3.connect(p)
    c.executescript("""
    create table instances(instance_id text primary key, patch_png blob);
    create table glyphs(glyph_id integer primary key, char text);
    create table exemplars(glyph_id integer, instance_id text);
    create table admissions(instance_id text, provenance text);""")
    for iid, png in rows:
        c.execute("insert into instances values (?,?)", (iid, png))
    c.commit()
    c.close()
    return p


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def test_read_list_sha_and_dup(tmp_path):
    f = tmp_path / "l.tsv"
    f.write_text("实例号\t刻例字\t现库(g27)图sha256\nv2:vol1:2:3:4\t甲\tabc\n", encoding="utf-8")
    rows, sha = R.read_list(f)
    assert rows[0]["key"] == "v2:vol1:2:3:4" and rows[0]["list_cur"] == "abc" and len(sha) == 64
    f.write_text("实例号\nx\nx\n", encoding="utf-8")
    try:
        R.read_list(f)
        raise AssertionError("重复实例号应拒")
    except SystemExit:
        pass


def test_patch_path_both_encodings():
    assert R.patch_path("v2:vol01:12:7:10") == ["patches/v2_vol01_12_7_10.png", "patches/v2~vol01~12~7~10.png"]


def test_plan_states(tmp_path):
    good, bad, other = _png(0), _png(4), _png(8)
    p = _db(tmp_path, [("v2:a:1:1:1", bad), ("v2:a:1:1:2", good), ("v2:a:1:1:3", other), ("v2:a:1:1:4", bad)])
    man = {"items": [{"path": "patches/v2_a_1_1_1.png", "sha256": _sha(good)}, {"path": "patches/v2_a_1_1_2.png", "sha256": _sha(good)},
                     {"path": "patches/v2_a_1_1_3.png", "sha256": _sha(good)}]}
    rows = [{"key": "v2:a:1:1:1", "char": "甲", "list_cur": _sha(bad), "list_src": _sha(good), "eye": "300px看过：g24图是甲、现库图不是"},
            {"key": "v2:a:1:1:2", "char": "甲", "list_cur": _sha(bad), "list_src": "", "eye": ""},          # 现库已经是来源图
            {"key": "v2:a:1:1:3", "char": "甲", "list_cur": _sha(bad), "list_src": "", "eye": ""},          # 名单之后被改过
            {"key": "v2:a:1:1:4", "char": "甲", "list_cur": _sha(bad), "list_src": "", "eye": ""},          # 清单里没有来源图
            {"key": "v2:zz", "char": "乙", "list_cur": "", "list_src": "", "eye": ""}]
    res = R.plan(p, rows, man, lambda shas: {s: good for s in shas})
    st = {r["key"]: (r["state"], r["klass"]) for r in res}
    assert st["v2:a:1:1:1"] == ("ready", "restore_src")
    assert st["v2:a:1:1:2"][0] == "already"
    assert st["v2:a:1:1:3"][0] == "changed_since_list"
    assert st["v2:a:1:1:4"][0] == "no_src_in_manifest"
    assert st["v2:zz"][0] == "no_instance"


def test_apply_needs_list_sha_confirm(tmp_path):
    try:
        R.apply(tmp_path / "x.db", [], tmp_path, list_sha="a" * 64, confirm="", src="g24", rev=1, reason="t")
        raise AssertionError("没带 --confirm 应拒")
    except SystemExit:
        pass
    try:
        R.apply(tmp_path / "x.db", [], tmp_path, list_sha="a" * 64, confirm="b" * 12, src="g24", rev=1, reason="t")
        raise AssertionError("confirm 对不上名单 sha 应拒")
    except SystemExit:
        pass

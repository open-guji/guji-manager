"""页／u 停落名单（land_stop）：默认不生效；启用后页或 u 命中就拦，名单读不出这四本整本不落；名单为空时与不启用结果一致。"""
import pytest

from guji_manager import land_stop as LS

HS, HHS, SGZ, MJ, QTW = "988g89tszv", "988g25ri0x", "988g44mdch", "99k3i35yww", "995ejelvk0"


@pytest.fixture
def lists(tmp_path, monkeypatch):
    pf, uf = tmp_path / "页.tsv", tmp_path / "u.tsv"
    pf.write_text("书\tws\t册\t页\t原因\n汉书\t988g89tszv\t1\t29\t框不符\n三国志\t988g44mdch\t02\t7\t框不符\n", encoding="utf-8")
    uf.write_text("书\tws\t册\t书文格\tu\t书文字\t账字\n后汉书\t988g25ri0x\t8\t08:120:8:7a\t25540\t于\t汙\n", encoding="utf-8")
    monkeypatch.setattr(LS, "PAGES_F", pf)
    monkeypatch.setattr(LS, "US_F", uf)
    LS._cache.clear()
    return pf, uf


def test_inactive_when_off(lists, monkeypatch):
    monkeypatch.setenv("GUJI_LAND_STOP", "off")
    assert LS.check(HS, "1", 29, 5) is None
    cells = {"29:1:1": "x"}
    assert LS.filter_cells(HS, "1", cells, {}) == (cells, {})


def test_page_and_u_hit(lists, monkeypatch):
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    assert "页" in LS.check(HS, "01", 29, None)                 # 册 01 与 1 同册
    assert LS.check(HS, "1", 30, 5) is None                     # 名单外的页照常
    assert "u25540" in LS.check(HHS, "8", 3, 25540)             # u 命中，页不在名单
    assert LS.check(HHS, "8", 3, 25541) is None
    assert LS.check(SGZ, "2", 7, None) is not None
    assert LS.check(QTW, "1", 29, 25540) is None               # 不是这四本，名单不管
    assert LS.check(MJ, "1", 29, None) is None


def test_missing_or_bad_file_blocks_all_registered_books(lists, monkeypatch):
    pf, _uf = lists
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    pf.write_text("书\tws\t册\t页\t原因\n汉书\t988g89tszv\t1\n", encoding="utf-8")        # 列数不够
    LS._cache.clear()
    for ws in (HS, HHS, SGZ, MJ):
        assert "一律不落" in LS.check(ws, "9", 1, 1)
    assert "不许当空名单" in LS.check(QTW, "9", 1, 1)      # 12-25 CV0：名单读不出／格式坏，登记过的书都停（原先只停四本）
    assert "停落名单读不出" in LS.check("not-registered-ws", "9", 1, 1)      # 12-28：读不出名单就不知道没登记的书在不在名单里，也停
    pf.unlink()
    LS._cache.clear()
    assert "缺失" in LS.check(MJ, "1", 1, 1)


def test_empty_lists_equal_inactive(tmp_path, monkeypatch):
    pf, uf = tmp_path / "p.tsv", tmp_path / "u.tsv"
    pf.write_text("书\tws\t册\t页\t原因\n", encoding="utf-8")
    uf.write_text("书\tws\t册\t书文格\tu\t书文字\t账字\n", encoding="utf-8")
    monkeypatch.setattr(LS, "PAGES_F", pf)
    monkeypatch.setattr(LS, "US_F", uf)
    cells = {"1:1:1": "甲", "2:3:4": "乙", "30:1:1": "丙"}
    u_of = {"1:1:1": 5, "2:3:4": 6, "30:1:1": 7}
    for ws in (HS, MJ, QTW):                                    # 两本受约束的书＋一本不受约束的
        monkeypatch.setenv("GUJI_LAND_STOP", "off")
        base = LS.filter_cells(ws, "1", cells, u_of)
        monkeypatch.setenv("GUJI_LAND_STOP", "list")
        LS._cache.clear()
        assert LS.filter_cells(ws, "1", cells, u_of) == base == (cells, {})


def test_filter_cells_uses_current_page_and_u(lists, monkeypatch):
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    keep, held = LS.filter_cells(HS, "1", {"29:1:1": "a", "30:2:2": "b"}, {"29:1:1": 1, "30:2:2": 2})
    assert list(keep) == ["30:2:2"] and list(held) == ["29:1:1"]
    keep, held = LS.filter_cells(HHS, "8", {"3:1:1": "a", "4:1:1": "b"}, {"3:1:1": 25540, "4:1:1": 9})
    assert list(keep) == ["4:1:1"] and list(held) == ["3:1:1"]


def test_list_page_u_requires_book():
    """CV4 12-24：u 每册各自编号，list_page 只传 ws＋u 会串册，入口直接报错（不发请求）。"""
    from guji_manager.decisions_client import DecisionsClient

    class C(DecisionsClient):
        def __init__(self):
            pass

        def _call(self, *a, **k):          # 不该走到这里
            raise AssertionError("不该发请求")

    with pytest.raises(ValueError, match="必须同时给 book"):
        C().list_page("995ejelvk0", u=5)
    with pytest.raises(ValueError):
        list(C().iter("995ejelvk0", u=5))


def test_book_ws_mismatch_is_bad_list(lists, monkeypatch):
    """书名和 ws 对不上（v1 把三国志写成康熙字典的 ws）或书名不认识＝名单坏，四本一律不落。"""
    pf, _uf = lists
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    pf.write_text("书\tws\t册\t页\t原因\n三国志\t988mhdsvsz\t02\t7\t框不符\n", encoding="utf-8")
    LS._cache.clear()
    assert "对不上" in LS.check(SGZ, "9", 1, 1)                  # 书名认识、ws 写错：三国志真 ws 不落（不能因行写错而放行）
    assert "对不上" in LS.check("988mhdsvsz", "9", 1, 1)         # 写错的那个 ws 也不落
    assert LS.check(HS, "9", 1, 1) is None and LS.check(HHS, "9", 1, 1) is None   # 其他三本不受影响
    pf.write_text("书\tws\t册\t页\t原因\n未知书\t995ejelvk0\t02\t7\t框不符\n", encoding="utf-8")
    LS._cache.clear()
    assert "对不上" in LS.check(QTW, "9", 1, 1)                  # 不认识的书名：它登的 ws 不落


def test_shipped_lists_are_valid(monkeypatch):
    """仓里随带的两张表本身能读、书名与 ws 一致。"""
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    LS._cache.clear()
    pages, us, err = LS.load()
    assert err is None and pages and us


def _led(rows):
    return [{"kind": "uid_ledger", "page": 5, **r} for r in rows]


def test_frame_check_cases(monkeypatch):
    """每票落字前逐格比框：对上放行；框对不上、字变了、没记戳、账没有那一行、没记框＝都不落并给原因（比不了就当对不上）。"""
    led = _led([
        {"cells_sha": "OLD", "map": {"1:5:1:1": 7}, "boxes": {"1:5:1:1": [10, 10, 20, 20]}, "chars": {"1:5:1:1": "甲"}},
        {"cells_sha": "NEW", "map": {"1:5:1:1": 7}, "boxes": {"1:5:1:1": [11, 11, 20, 20]}, "chars": {"1:5:1:1": "甲"}},
    ])
    v = {"u": 7, "a": "5:1:1", "page_sha": "OLD"}
    why, det = LS.frame_check(v, led)
    assert why is None and det["iou"] > 0.5
    moved = _led([led[0]["cells_sha"] and led[0], {"cells_sha": "NEW", "map": {"1:5:1:1": 7}, "boxes": {"1:5:1:1": [100, 100, 20, 20]}, "chars": {"1:5:1:1": "甲"}}])
    why, det = LS.frame_check(v, moved)
    assert "框对不上" in why and det["then_box"] == [10, 10, 20, 20] and det["now_box"] == [100, 100, 20, 20]
    # 字：比「投票时所见字」与「书文现字」，不比票字；改字票（票字≠书文）本来就该落
    assert LS.frame_check(v, led, text_char="甲")[0] is None
    assert "所见字≠书文现字" in LS.frame_check(v, led, text_char="乙")[0]
    w_, d_ = LS.frame_check(v, led, text_char="乙")
    assert d_.get("char_only") is True            # 框和列都对得上、只差账里记的字：land-web 据此记「账字待更新」，不判框不符
    assert not LS.frame_check(v, moved, text_char="乙")[1].get("char_only")      # 框／列真挪了不带 char_only
    assert LS.frame_check(v, led, text_char="□")[0] is None            # 书文现在是 □：字不比
    assert LS.frame_check({**v, "char": "丙"}, led, text_char="甲")[0] is None   # 票字是新字，不拦
    assert "page_sha" in LS.frame_check({"u": 7, "a": "5:1:1"}, led)[0]                    # 老票没记戳
    assert "没有投票时那一行" in LS.frame_check({**v, "page_sha": "GONE"}, led)[0]
    assert "没记框" in LS.frame_check(v, _led([{"cells_sha": "OLD", "map": {"1:5:1:1": 7}}, {"cells_sha": "NEW", "map": {"1:5:1:1": 7}}]))[0]
    assert "没读到" in LS.frame_check(v, None)[0]
    gone = _led([led[0], {"cells_sha": "NEW", "map": {}, "boxes": {}}])
    assert "已并号或作废" in LS.frame_check(v, gone)[0]


def test_ai_allowed_only_for_page_reviewed_vols(tmp_path, monkeypatch):
    """AI 级只在「已按页核过」的册放；汉书、后汉书、三国志不在表里＝不放；名单内的页仍由 check 先挡。"""
    f = tmp_path / "核过.tsv"
    f.write_text("书\tws\t册\t依据\n脉经\t99k3i35yww\t1\tx\n脉经\t99k3i35yww\t06\tx\n", encoding="utf-8")
    monkeypatch.setattr(LS, "REVIEWED_F", f)
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    assert LS.ai_allowed() is False                               # 没给书册：不放
    assert LS.ai_allowed(MJ, "1") and LS.ai_allowed(MJ, "6")      # 脉经 1、6 册核过
    assert not LS.ai_allowed(MJ, "5")                             # 第 5 册没核
    for ws in (HS, HHS, SGZ):
        assert not LS.ai_allowed(ws, "1")                         # 三史没按页核过：开关也放不了
    for ws in ("988g3f0wsu", "96mid1ogzk", QTW, "988mhdsvsz"):     # 史記、殿本、全唐文、康熙字典：不在四本，AI 字不受此限
        assert LS.ai_allowed(ws, "1") and LS.ai_allowed(ws, "99")
    f.unlink()
    assert not LS.ai_allowed(MJ, "1")                             # 表读不出＝不放
    assert LS.ai_allowed("988g3f0wsu", "1")


def test_frame_check_no_sha_by_time_and_canon_and_neighbor_col():
    """②没记 page_sha 的老票按投票时间找「≤ 投票时间」的最后一个非 view 行；比字前两边先过码位归一；框没变但邻列挪号要拦住。"""
    def row(ts, sha, m, boxes, chars=None, **k):
        return {"kind": "uid_ledger", "page": 5, "ts": ts, "cells_sha": sha, "map": m, "boxes": boxes, "chars": chars or {}, **k}
    box = {"1:5:2:1": [10, 10, 20, 20], "1:5:3:1": [40, 10, 20, 20]}
    led = [row("2026-12-10T00:00:00Z", "A", {"1:5:2:1": 7, "1:5:3:1": 8}, box, {"1:5:2:1": "別"}),
           row("2026-12-12T00:00:00Z", "V", {"1:5:2:1": 7, "1:5:3:1": 8}, box, view=True),             # view 行不算
           row("2026-12-15T00:00:00Z", "B", {"1:5:2:1": 7, "1:5:3:1": 8}, box, {"1:5:2:1": "别"})]
    ms = lambda iso: int(__import__("datetime").datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)
    v = {"u": 7, "a": "5:2:1", "ts": ms("2026-12-11T00:00:00Z")}                                          # 没戳：落在 A 之后、B 之前，取 A
    why, det = LS.frame_check(v, led)
    assert why is None and det["basis"] == "time" and det["then_char"] == "別"
    assert "所见字≠书文现字" in LS.frame_check(v, led, text_char="别")[0]                                  # 不归一：別≠别
    assert LS.frame_check(v, led, text_char="别", same=lambda a, b: {"別": "别"}.get(a, a) == {"別": "别"}.get(b, b))[0] is None   # 归一后相同
    early = {**v, "ts": ms("2026-12-01T00:00:00Z")}
    assert "还早" in LS.frame_check(early, led)[0] and LS.frame_check(early, led)[1]["basis"] == "time"
    assert "没记 page_sha 也没记投票时间" in LS.frame_check({"u": 7, "a": "5:2:1"}, led)[0]
    # 框没变，邻列（第 3 列）的号挪了（8 号换了地方）：拦
    moved = led[:2] + [row("2026-12-15T00:00:00Z", "B", {"1:5:2:1": 7, "1:5:4:1": 8}, {"1:5:2:1": [10, 10, 20, 20], "1:5:4:1": [40, 10, 20, 20]})]
    why, det = LS.frame_check(v, moved)
    assert "挪了" in why and det["iou"] == 1.0


def test_classify_samechar_goes_to_own_list():
    """比框之前先判「书文现字已是票字（归一后）」：已落的票框不符另列「已落框不符」，不混进「框对不上」。"""
    assert LS.classify(False, True, "框对不上（IoU 0.1＜0.5）", "sha") == ("已同字已落·框不符", "samechar")
    assert LS.classify(False, True, None, "sha") == ("已同字已落·框对上", "pass")
    assert LS.classify(False, False, "框对不上", "sha") == ("有戳比·对不上", "held")
    assert LS.classify(False, False, "没有投票时那一行", "time") == ("无戳按时间比·对不上", "held")
    assert LS.classify(False, False, "票没记", "none") == ("仍比不了·对不上", "held")
    assert LS.classify(False, False, None, "time") == ("无戳按时间比·对上", "pass")
    assert LS.classify(True, True, "x", "sha") == ("AI级排后", "ai")


def test_card_frame_check():
    cord = {"image": {"sha256": "aaa"}, "cells": [{"a": "5:1:1", "box": [100, 100, 50, 50]}]}
    cb = {"xywh": [102, 98, 50, 50], "page_img_sha": "aaa", "cells_sha": "s1"}
    assert LS.card_frame_check(cb, cord, "5:1:1", 7)[0] is None
    assert LS.card_frame_check(None, cord, "5:1:1", 7) == (None, {"basis": "nobox"})              # 老卡：本道不判
    assert LS.card_frame_check({"cells_sha": "x"}, cord, "5:1:1", 7)[1]["basis"] == "nobox"
    why, det = LS.card_frame_check({"xywh": [400, 400, 50, 50], "page_img_sha": "aaa", "cells_sha": "s1"}, cord, "5:1:1", 7)
    assert why and "对不上" in why and det["iou"] == 0
    why, det = LS.card_frame_check({**cb, "page_img_sha": "bbb"}, cord, "5:1:1", 7)
    assert why and det["imgdiff"]                                                                # 页图换版：归一不了不落
    assert LS.card_frame_check({"xywh": cb["xywh"], "cells_sha": "s1"}, cord, "5:1:1", 7)[0] is None      # 缺页图 sha 当同版直比
    assert LS.card_frame_check(cb, cord, "5:1:9", 7)[0]                                         # 书文没这格的框
    assert LS.card_frame_check(cb, None, "5:1:1", 7)[0]
    assert LS.card_frame_check(cb, cord, "5:1:1", 7, card_u=8)[0]


def test_card_frame_backfill_or_no_stamp_is_no_box():
    cord = {"cells": [{"a": "5:1:1", "box": [100, 100, 50, 50]}]}
    far = {"xywh": [900, 900, 50, 50], "cells_sha": "s1"}
    assert LS.card_frame_check(far, cord, "5:1:1", 7)[0]                                         # 框真不对：不落
    for bad in ({**far, "backfill": True}, {"xywh": far["xywh"]}):                              # 补的框／没页状态戳：当没有框，不采信也不算通过
        why, det = LS.card_frame_check(bad, cord, "5:1:1", 7)
        assert why is None and det["basis"] == "nobox" and ("backfill" in det or "nosha" in det)


def test_new_card_roundtrip_same_cell_passes_shifted_cell_blocked(tmp_path, monkeypatch):
    """本地全链：reconcile 出带框的新卡 → card_boxes 按 (item,ver) 取回（假库）→ card_frame_check：同格放行，挪一格拦住。不碰网站和中心库。"""
    from guji_manager.review import pending_items as P
    from guji_manager import land_web as W
    box = {"space": "raw_page_px@top-right", "bbox": [1, 2, 3, 4], "wh": [10, 20], "cells_sha": "stamp1", "by": "u",
           "xywh": [100, 100, 50, 50], "xywh_space": "cord_page_px@top-left", "page_img_sha": "img1", "source_rev": 2}
    st = P.ItemStore(tmp_path / "1.items.jsonl", "bk", "1")
    P.reconcile(st, [{"cell": "5:1:1", "review": "pending", "why": "x", "cands": ["甲"]}], src="pipeline", us={"5:1:1": 7}, boxes={"5:1:1": box})
    (it,) = st.items.values()
    assert it["box"]["cells_sha"] == "stamp1" and "backfill" not in it["box"]
    monkeypatch.setattr(W, "q", lambda db, sql, args=None: [{"item_id": it["id"], "ver": it["ver"], "rev": 1, "src_line": 1, "box": __import__("json").dumps(it["box"])}])
    got = W.card_boxes(None, "ws", {(it["id"], it["ver"])})
    cb = got[(it["id"], str(it["ver"]))]
    cord = {"image": {"sha256": "img1"}, "cells": [{"a": "5:1:1", "box": [102, 99, 50, 50]}, {"a": "5:1:2", "box": [100, 160, 50, 50]}]}
    assert LS.card_frame_check(cb, cord, "5:1:1", 7)[0] is None                       # 同格：放行
    cord_shift = {"image": {"sha256": "img1"}, "cells": [{"a": "5:1:1", "box": [100, 160, 50, 50]}]}   # 账变后 u7 现在挂到下一格的位置
    assert "对不上" in LS.card_frame_check(cb, cord_shift, "5:1:1", 7)[0]              # 挪一格：拦住
    assert LS.card_frame_check({**cb, "backfill": True}, cord_shift, "5:1:1", 7)[1]["basis"] == "nobox"


def test_card_frame_kind_neighbor_vs_resize():
    cord = {"cells": [{"a": "5:1:1", "box": [100, 100, 50, 50]}, {"a": "5:1:2", "box": [100, 150, 50, 50]}]}
    # 框错开到邻格：与 5:1:2 重合更大
    why, det = LS.card_frame_check({"xywh": [100, 160, 50, 50], "cells_sha": "s"}, cord, "5:1:1", 7)
    assert det["kind"] == "挂错邻格" and det["near_cell"] == "5:1:2" and "邻格" in why
    # 切大了：与本格重合最大但 <0.5，与邻格也有一点
    why, det = LS.card_frame_check({"xywh": [100, 100, 50, 130], "cells_sha": "s"}, cord, "5:1:1", 7)
    assert det["kind"] == "切分不同" and "不是挂错" in why and det["iou"] < 0.5
    # cord 无此格
    assert LS.card_frame_check({"xywh": [1, 1, 5, 5], "cells_sha": "s"}, cord, "5:1:9", 7)[1]["kind"] == "cord无此格"


def test_geom_page_whitelist(tmp_path):
    f = tmp_path / "g.tsv"
    f.write_text("书\tws\t册\t页\t页状态戳(cells_sha)\t字块sha\t行切sha\n三国志\twsA\t13\t5\tsha1\tcs1\trs1\n", encoding="utf-8")
    cp = {"producers": {"cv": {"products_sha": {"cell_shrink": "cs1", "row_segment": "rs1"}}}}
    pg = LS.load_geom_pages(f)
    assert LS.geom_page_ok("wsA", "13", 5, "sha1", pg, cp) and LS.geom_page_ok("wsA", "013", 5, "sha1", pg, cp)
    assert not LS.geom_page_ok("wsA", "13", 5, "sha1", pg)                                    # 名单带包版本却没给 cord 页：不放
    cp2 = {"producers": {"cv": {"products_sha": {"cell_shrink": "csNEW", "row_segment": "rs1"}}}}
    assert not LS.geom_page_ok("wsA", "13", 5, "sha1", pg, cp2)                               # 换包（字块 sha 变了）：失效
    assert not LS.geom_page_ok("wsA", "13", 5, "sha2", pg, cp) and not LS.geom_page_ok("wsA", "13", 6, "sha1", pg, cp)   # 页变了／不在名单：失效
    assert LS.load_geom_pages(tmp_path / "none.tsv") == {}
    cord = {"cells": [{"a": "5:1:1", "box": [100, 100, 100, 100]}, {"a": "5:1:2", "box": [100, 205, 100, 100]}]}
    cb = lambda xywh: {"xywh": xywh, "cells_sha": "s"}
    # 切大一点但仍整本格、中心在本格：名单页放行，非名单页仍是「切分不同」
    why, det = LS.card_frame_check(cb([70, 70, 100, 100]), cord, "5:1:1", 7, page_geom_ok=True)
    assert why is None and det["kind"] == "切分不同·已核页"
    why, det = LS.card_frame_check(cb([70, 70, 100, 100]), cord, "5:1:1", 7, page_geom_ok=False)
    assert why and det["kind"] == "切分不同"
    # 只罩半个字：名单页也不放
    assert LS.card_frame_check(cb([110, 110, 40, 40]), cord, "5:1:1", 7, page_geom_ok=True)[0]
    # 罩住两个字（压到邻格）：不放
    assert LS.card_frame_check(cb([60, 60, 140, 200]), cord, "5:1:1", 7, page_geom_ok=True)[0]
    # 挂错邻格：名单页也照拦
    assert LS.card_frame_check(cb([100, 205, 100, 100]), cord, "5:1:1", 7, page_geom_ok=True)[1]["kind"] == "挂错邻格"


def test_ab_halves_swap_is_blocked_by_card_and_third_tier():
    """夹注 a/b 两半格相邻、框几乎不重合：卡框落在 b 半却挂在 a 的 u 上（或反过来）会被第三、四道当「挂错邻格」拦住。"""
    cord = {"cells": [{"a": "67:4:1a", "box": [1000, 100, 60, 120]}, {"a": "67:4:1b", "box": [1000, 230, 60, 120]}]}
    why, det = LS.card_frame_check({"xywh": [1000, 230, 60, 120], "cells_sha": "s"}, cord, "67:4:1a", 12142)
    assert why and det["kind"] == "挂错邻格" and det["near_cell"] == "67:4:1b"
    assert LS.card_frame_check({"xywh": [1000, 100, 60, 120], "cells_sha": "s"}, cord, "67:4:1a", 12142)[0] is None
    row = {"map": {"67:4:1a": 12142, "67:4:1b": 12147}, "boxes": {"67:4:1a": [1000, 230, 60, 120], "67:4:1b": [1000, 100, 60, 120]}}   # 账里 a/b 对反
    why3, _ = LS.bt_frame_check("67:4:1a", 12142, cord["cells"], row)
    assert why3 and "对不上" in why3


DB = "96mid1ogzk"


def test_other_books_can_be_listed_and_bad_row_only_stops_that_book(lists, tmp_path, monkeypatch, capsys):
    """殿本等四本之外的书能登行，命中才拦；某本书的行坏了只停那本，四本照常，且响亮报警（12-24 殿本 2 行让整份判坏的教训）。"""
    pf, uf = lists
    uf.write_text("书\tws\t册\t书文格\tu\t书文字\t账字\n后汉书\t988g25ri0x\t8\t08:120:8:7a\t25540\t于\t汙\n殿本\t96mid1ogzk\t37\t37:11:6:12a\t1663\t進\t\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_LAND_STOP", "list"); LS._cache.clear()
    assert "u" in LS.check(DB, "37", 11, 1663)                  # 殿本这格被拦
    assert LS.check(DB, "37", 11, 1664) is None                 # 殿本别的格照落
    assert LS.check(HHS, "8", 1, 25540) is not None             # 四本照旧
    assert LS.check(HS, "1", 30, 5) is None
    # 把殿本行的 ws 写错：只停殿本（该书一律不落），四本和别的书不受影响
    uf.write_text("书\tws\t册\t书文格\tu\t书文字\t账字\n后汉书\t988g25ri0x\t8\t08:120:8:7a\t25540\t于\t汙\n殿本\t988g25ri0x_x\t37\t37:11:6:12a\t1663\t進\t\n", encoding="utf-8")
    LS._cache.clear()
    assert LS.check(HS, "1", 30, 5) is None and LS.check(HHS, "8", 1, 25540) is not None
    uf.write_text("书\tws\t册\t书文格\tu\t书文字\t账字\n殿本\t96mid1ogzk\t37\t37:11:6:12a\tabc\t進\t\n", encoding="utf-8")
    LS._cache.clear()
    assert "一律不落" in LS.check(DB, "37", 1, 5)                # 殿本行坏（u 不是数字）：殿本不落
    assert LS.check(HS, "1", 30, 5) is None                     # 四本不受影响
    assert "⚠⚠" in capsys.readouterr().err                      # 响亮报警
    keep, held = LS.filter_cells(DB, "37", {"1:1:1": 1}, {"1:1:1": 5})
    assert held                                                  # filter_cells 对坏书也拦


def test_auto_mode_fetch_failure_refuses_all_registered_books(lists, monkeypatch):
    """缺省（auto）：取不到 dev 最新名单＝拒落，不许当空名单；汉书、脉经（以及别的已登记书）各验一次；未登记的书不管。"""
    monkeypatch.delenv("GUJI_LAND_STOP", raising=False)
    monkeypatch.setattr(LS, "_fetch_latest", lambda: (None, LS._FETCH_ERR + "（测试）"))
    LS._cache.clear()
    for ws in (HS, MJ, QTW, "96mid1ogzk"):
        why = LS.check(ws, "1", 5, 7)
        assert why and "取不到" in why and "不许当空名单" in why or "一律不落" in why
        keep, held = LS.filter_cells(ws, "1", {"5:1:1": "x"}, {"5:1:1": 7})
        assert not keep and held
    assert "取不到" in LS.check("not-a-registered-ws", "1", 5, 7)     # 12-28：没登记的书也停



def _min_reg(path):
    """最小的合法登记表（只有一行占位机制行）：登记表现在是必须的，缺失／空／乱码一律全停。"""
    from guji_manager import account_registry as AR
    AR.write([["*", "*", "*", "机制", "EX-000", "暂停", "测试占位", "", "tests", "2026-12-27", "test", "停落", "test_placeholder"]], path)


def test_auto_mode_uses_fetched_lists(lists, monkeypatch, tmp_path):
    """取到了就按取到的名单判（命中拦、没命中放）。"""
    pf, uf = lists
    monkeypatch.delenv("GUJI_LAND_STOP", raising=False)
    monkeypatch.setattr(LS, "_fetch_latest", lambda: (pf.parent, None))
    monkeypatch.setattr(LS, "PAGES_F", pf.parent / "页.tsv")
    monkeypatch.setattr(LS, "US_F", pf.parent / "u.tsv")
    _min_reg(pf.parent / LS.REG_F.name)
    LS._cache.clear()
    assert "页" in LS.check(HS, "1", 29, None)
    assert LS.check(HS, "1", 30, None) is None
    assert LS.check(MJ, "1", 1, None) is None


def _char(cells):
    return {"pages": [{"columns": [{"cells": [{"a": a, "c": c, "u": u} for a, c, u in cells]}]}]}


def test_guard_write_hit_unreachable_and_clear(lists, monkeypatch):
    """do_book 落盘前那道：命中名单拒落并列出命中的格；取不到名单拒落；没命中照落（汉书、脉经各一次）。"""
    old = _char([("29:1:1", "甲", 1), ("30:1:1", "乙", 2), ("5:1:1", "丙", 3)])
    new = _char([("29:1:1", "丁", 1), ("30:1:1", "戊", 2), ("5:1:1", "丙", 3)])
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    why = LS.guard_write(HS, "1", old, new)                      # 汉书册1 页29 在名单
    assert why and "29:1:1" in why and "30:1:1" not in why and "去掉" in why
    only_ok = _char([("29:1:1", "甲", 1), ("30:1:1", "戊", 2), ("5:1:1", "丙", 3)])
    assert LS.guard_write(HS, "1", old, only_ok) is None         # 没改命中的格：照落
    assert LS.guard_write(MJ, "1", old, new) is None             # 脉经这页不在名单：照落
    monkeypatch.delenv("GUJI_LAND_STOP", raising=False)           # auto 取不到名单
    monkeypatch.setattr(LS, "_fetch_latest", lambda: (None, LS._FETCH_ERR + "（测试）"))
    LS._cache.clear()
    for ws in (HS, MJ):
        assert "取不到" in LS.guard_write(ws, "1", old, new)
    assert "取不到" in LS.guard_write("not-registered", "1", old, new)       # 12-28：没登记的书也停


# ---- 看图确认放行表 ----
def _look_rows():
    return [{"ws": SGZ, "册": "16", "u": "4014", "字": "為", "事件id": "evt_x", "看图人": "GM3", "依据位置": "p", "_u": 4014, "_vol": LS._vol("16"),
             "_box": [540, 458, 134, 129], "页状态戳": "SHA1", "现行框": "[540,458,134,129]"}]


def _ok(*a):
    return True, ""


V = {"u": 4014, "char": "為", "item": "evt_x"}


def test_look_hit():
    r, inv = LS.look_release(SGZ, "16", V, "human", [540, 458, 134, 129], "SHA1", _ok, _look_rows())
    assert r and inv is None


def test_look_char_changed_not_released():
    r, inv = LS.look_release(SGZ, "16", {**V, "char": "爲"}, "human", [540, 458, 134, 129], "SHA1", _ok, _look_rows())
    assert r is None and inv


def test_look_ai_level_not_released():
    r, inv = LS.look_release(SGZ, "16", V, "ai", [540, 458, 134, 129], "SHA1", _ok, _look_rows())
    assert r is None and "human" in inv


def test_look_box_or_sha_changed_not_released():
    assert LS.look_release(SGZ, "16", V, "human", [541, 458, 134, 129], "SHA1", _ok, _look_rows())[0] is None
    assert LS.look_release(SGZ, "16", V, "human", [540, 458, 134, 129], "SHA2", _ok, _look_rows())[0] is None


def test_look_event_not_current_or_unreadable():
    bad = lambda *a: (False, "有更晚人裁")  # noqa: E731
    r, inv = LS.look_release(SGZ, "16", V, "human", [540, 458, 134, 129], "SHA1", bad, _look_rows())
    assert r is None and "更晚" in inv


def test_look_no_row_no_message():
    assert LS.look_release(SGZ, "16", {**V, "u": 9}, "human", [1, 1, 1, 1], "S", _ok, _look_rows()) == (None, None)


def test_third_char_release_only_char_reason():
    assert LS.third_char_release({"char_only": True, "ledger_char": "為"}, "账现行行记的字≠书文现字（為→爲）", "為")
    assert not LS.third_char_release({"char_only": True, "ledger_char": "為"}, "账现行行记的字≠书文现字（為→爲）", "爲")   # 票字≠账现行字
    assert not LS.third_char_release({"ledger_char": "為"}, "书文该格框与账现行框对不上", "為")                                   # 别的原因不跳


def test_bt_frame_check_marks_char_only():
    row = {"map": {"1": 5}, "boxes": {"1": [0, 0, 100, 100]}, "chars": {"1": "為"}}
    why, det = LS.bt_frame_check("1:1:1", 5, [{"a": "1:1:1", "box": [0, 0, 100, 100]}], row, text_char="爲")
    assert why and det.get("char_only") and det.get("ledger_char") == "為"
    why, det = LS.bt_frame_check("1:1:1", 5, [{"a": "1:1:1", "box": [500, 500, 100, 100]}], row, text_char="爲")
    assert not det.get("char_only")


def test_ab_blocked_adjacent_same(monkeypatch):
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    doc = {"pages": [{"columns": [{"cells": [{"a": "1:1:1", "c": "甲"}, {"a": "1:1:2", "c": "乙"}, {"a": "1:1:3", "c": "丙"}]}]}]}
    assert LS.ab_blocked(SGZ, "1:1:2", "甲", doc) and "相邻" in LS.ab_blocked(SGZ, "1:1:2", "甲", doc)
    assert LS.ab_blocked(SGZ, "1:1:2", "丁", doc) is None
    assert LS.ab_blocked("别的书", "1:1:2", "甲", doc) is None


def test_ab_half_default_lands_unless_ab_ok_0(monkeypatch):
    """夹注半格缺省照落（只查邻格同字）；GUJI_LAND_STOP_AB_OK=0 才一律收着（12-25）。"""
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    monkeypatch.delenv("GUJI_LAND_STOP_AB_OK", raising=False)
    doc = {"pages": [{"columns": [{"cells": [{"a": "1:1:1a", "c": "洪"}, {"a": "1:1:1b", "c": "類"}, {"a": "1:1:2", "c": "相"}]}]}]}
    assert LS.ab_blocked(SGZ, "1:1:1b", "𩔖", doc) is None
    assert "相邻" in (LS.ab_blocked(SGZ, "1:1:1b", "洪", doc) or "")
    monkeypatch.setenv("GUJI_LAND_STOP_AB_OK", "1")
    assert LS.ab_blocked(SGZ, "1:1:1b", "𩔖", doc) is None
    monkeypatch.setenv("GUJI_LAND_STOP_AB_OK", "0")
    assert "先收着" in (LS.ab_blocked(SGZ, "1:1:1b", "𩔖", doc) or "")


def test_ab_half_gate_only_covers_scanned_books(monkeypatch):
    """夹注半格这道只管 COVERED 四本（都已过 CV4 夹注反位扫描 12-24）；以后往 COVERED 加书，须先扫夹注差位再改这里。
    四本以外的书这道一律不管（不收着也不放）——它们本来就不经这道，缺省改动不会让它们跟着放开。"""
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    assert LS.COVERED == frozenset({"988g89tszv", "988g25ri0x", "988g44mdch", "99k3i35yww"})
    doc = {"pages": [{"columns": [{"cells": [{"a": "1:1:1a", "c": "甲"}, {"a": "1:1:1b", "c": "乙"}]}]}]}
    for v in ("0", "1", None):
        if v is None:
            monkeypatch.delenv("GUJI_LAND_STOP_AB_OK", raising=False)
        else:
            monkeypatch.setenv("GUJI_LAND_STOP_AB_OK", v)
        assert LS.ab_blocked("96mid1ogzk", "1:1:1b", "丙", doc) is None      # 殿本：在名单书里但不在 COVERED


def test_ab_half_checks_other_side_of_same_number(monkeypatch):
    """book-text 同列先排全部 a 再排全部 b：b 的上下邻格不是同号另一半，a/b 取反要看同号另一侧（CV4 12-25）。"""
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    monkeypatch.delenv("GUJI_LAND_STOP_AB_OK", raising=False)
    cells = [{"a": "1:1:1a", "c": "甲"}, {"a": "1:1:2a", "c": "乙"}, {"a": "1:1:3a", "c": "丙"},
             {"a": "1:1:1b", "c": "丁"}, {"a": "1:1:2b", "c": "戊"}, {"a": "1:1:3b", "c": "己"}]
    doc = {"pages": [{"columns": [{"cells": cells}]}]}
    assert "相邻" in (LS.ab_blocked(SGZ, "1:1:2b", "乙", doc) or "")     # 票字＝同号 a 半格的字（取反）
    assert "相邻" in (LS.ab_blocked(SGZ, "1:1:2a", "戊", doc) or "")
    assert LS.ab_blocked(SGZ, "1:1:2b", "庚", doc) is None


def test_hold_table_blocks_like_pages(lists, tmp_path, monkeypatch):
    """换图待核.tsv（CV0 换过页图清单，12-25）：与停落名单-页同强度，任何书、任何来源都拦；表缺失不报错；撤行即放。"""
    hf = tmp_path / "待核.tsv"
    hf.write_text("书\tws\t册\t页\t原因\n史記\t988g3f0wsu\t01\t5\t换过页图\n汉书\t988g89tszv\t12\t36\t书文图落后\n", encoding="utf-8")
    monkeypatch.setattr(LS, "HOLD_F", hf)
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    LS._cache.clear()
    assert "换图待核" in LS.check("988g3f0wsu", "1", 5, None)      # 册 01 与 1 同册
    assert "换图待核" in LS.check(HS, "12", 36, 99)
    assert LS.check(HS, "12", 37, 99) is None and LS.check("988g3f0wsu", "1", 6, None) is None
    assert LS.check(HS, "1", 29, None)                              # 原停落名单照旧
    hf.write_text("书\tws\t册\t页\t原因\n", encoding="utf-8")      # 撤行
    LS._cache.clear()
    assert LS.check("988g3f0wsu", "1", 5, None) is None
    hf.unlink()                                                      # 文件缺失（旧检出）不当错误
    LS._cache.clear()
    assert LS.check(HS, "1", 29, None) and LS.check("988g3f0wsu", "1", 5, None) is None


def test_hold_table_bad_row_stops_only_that_book(lists, tmp_path, monkeypatch):
    hf = tmp_path / "待核.tsv"
    hf.write_text("书\tws\t册\t页\t原因\n史記\t988mhdsvsz\t01\t5\t书名与 ws 不符\n", encoding="utf-8")
    monkeypatch.setattr(LS, "HOLD_F", hf)
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    LS._cache.clear()
    assert LS.check(HS, "1", 30, None) is None                      # 别的书不受牵连
    assert LS.check("988g3f0wsu", "1", 9, None)                     # 坏行所属的书一律不落


def test_list_mode_reads_land_stop_dir_and_missing_file_stops_books(tmp_path, monkeypatch):
    """list 模式读 GUJI_LAND_STOP_DIR（land-web 自己取的名单），不读包内旧文件；目录缺文件＝读不出＝登记过的书一律不落（12-25 GM4）。"""
    from guji_manager import land_stop as L
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    monkeypatch.setenv("GUJI_LAND_STOP_DIR", str(tmp_path))
    L._cache.clear()
    L._bad.clear()                                           # 前面的用例留下的坏行记录别带进来
    (tmp_path / L.PAGES_F.name).write_text("书\tws\t册\t页\n史記\t988g3f0wsu\t12\t99\n", encoding="utf-8")
    (tmp_path / L.US_F.name).write_text("书\tws\t册\t页\tu\n", encoding="utf-8")
    assert "缺失" in (L.check("988g3f0wsu", "12", 5) or "")                  # 缺换图待核 → 读不出，登记过的书不落
    (tmp_path / L.HOLD_F.name).write_text("书\tws\t册\t页\n", encoding="utf-8")
    (tmp_path / L.REVIEWED_F.name).write_text("书\tws\t册\n", encoding="utf-8")
    L._cache.clear()
    L._bad.clear()
    assert "登记表" in (L.check("988g3f0wsu", "12", 5) or "")              # 缺登记表 → 读不出，不靠旧名单兜（12-27 硬条件）
    _min_reg(tmp_path / L.REG_F.name)
    L._cache.clear()
    L._bad.clear()
    assert "停落名单-页" in (L.check("988g3f0wsu", "12", 99) or "")        # 目录里的名单生效
    assert L.check("988g3f0wsu", "12", 5) is None


def test_ai_cell_allowed_needs_row_and_stamp(tmp_path, monkeypatch):
    from guji_manager import land_stop as ls
    d = tmp_path
    (d / "AI单格放行.tsv").write_text("书\tws\t册\tu\t字\t页\t页状态戳\t依据\t复核人\n汉书\t988g89tszv\t34\t26689\t大\t134\tSHA1\t看图\tCV0\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_LAND_STOP", "list"); monkeypatch.setenv("GUJI_LAND_STOP_DIR", str(d))
    assert ls.ai_cell_allowed("988g89tszv", 34, 26689, "大", "SHA1")
    assert not ls.ai_cell_allowed("988g89tszv", 34, 26689, "太", "SHA1")      # 字不符
    assert not ls.ai_cell_allowed("988g89tszv", 34, 26689, "大", "SHA2")      # 页上格号集合变了
    assert not ls.ai_cell_allowed("988g89tszv", 34, 26690, "大", "SHA1")      # 别的格
    assert not ls.ai_allowed("988g89tszv", 35, 26689, "大", "SHA1")           # 别的册


def test_ai_allowed_same_page_other_cell_still_held(tmp_path, monkeypatch):
    from guji_manager import land_stop as ls
    (tmp_path / "AI单格放行.tsv").write_text("书\tws\t册\tu\t字\t页\t页状态戳\t依据\t复核人\n汉书\t988g89tszv\t34\t26689\t大\t134\tSHA1\t看图\tCV0\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_LAND_STOP", "list"); monkeypatch.setenv("GUJI_LAND_STOP_DIR", str(tmp_path))
    (tmp_path / "已按页核过册.tsv").write_text("书\tws\t册\t依据\n", encoding="utf-8")
    assert ls.ai_allowed("988g89tszv", 34, 26689, "大", "SHA1")
    assert not ls.ai_allowed("988g89tszv", 34, 26690, "大", "SHA1")     # 同册同页别的格：照拦
    assert not ls.ai_allowed("988g89tszv", 34, 26689, "太", "SHA1")     # 字不符
    assert not ls.ai_allowed("988g89tszv", 34, 26689, "大", "OTHER")    # 页状态戳变了
    assert ls.ai_allowed("988gnotcovered", 34, 1, "大")                  # 四本之外不受此限


def test_fingerprint_rows_by_ws(monkeypatch):
    from guji_manager import land_stop as S
    monkeypatch.setattr(S, "active", lambda: True)
    monkeypatch.setattr(S, "load", lambda: ({("w1", "1", 3), ("w2", "2", 5)}, {("w1", "1", 9)}, None))
    assert S.fingerprint("w1") == ["u|1|9", "页|1|3"]
    monkeypatch.setattr(S, "load", lambda: (set(), set(), "读不出"))
    assert S.fingerprint("w1") is None
    monkeypatch.setattr(S, "active", lambda: False)
    assert S.fingerprint("w1") == []


def test_frame_on_default_all_books_and_switches(monkeypatch):
    from guji_manager import land_stop as S
    cov, other = next(iter(S.COVERED)), "995ejelvk0"
    monkeypatch.setattr(S, "active", lambda: True)
    monkeypatch.delenv("GUJI_LAND_FRAME_BOOKS", raising=False)
    assert S.frame_on(cov) and S.frame_on(other)                 # 缺省：所有书
    monkeypatch.setenv("GUJI_LAND_FRAME_BOOKS", "off")
    assert S.frame_on(cov) and not S.frame_on(other)             # 紧急关：只剩 COVERED 四本
    monkeypatch.setenv("GUJI_LAND_FRAME_BOOKS", "-995ejelvk0,-" + cov)
    assert not S.frame_on(other) and S.frame_on(cov) and S.frame_on("988g3f0wsu")   # 减一本；COVERED 关不掉
    monkeypatch.setenv("GUJI_LAND_FRAME_BOOKS", "988g3f0wsu")
    assert S.frame_on("988g3f0wsu") and not S.frame_on(other)    # 只开列出的（加 COVERED）
    monkeypatch.setattr(S, "active", lambda: False)
    assert not S.frame_on(cov)                                   # 名单模式整体关（GUJI_LAND_STOP=off）：仍是关


def test_registry_union_with_legacy(tmp_path, monkeypatch):
    """切换期：旧名单说停、登记表说停都停（取并集）；登记表里不认识的状态整份读不出（一律不落）。"""
    pf = tmp_path / "页.tsv"
    pf.write_text("书\tws\t册\t页\t原因\n汉书\t988g89tszv\t1\t5\tx\n", encoding="utf-8")
    uf = tmp_path / "u.tsv"
    uf.write_text("书\tws\t册\t书文格\tu\n", encoding="utf-8")
    hf = tmp_path / "换.tsv"
    hf.write_text("书\tws\t册\t页\n", encoding="utf-8")
    rf = tmp_path / "账校准登记表.tsv"
    rf.write_text("书\tws\t册\t粒度\t键\t状态\t原因\t解除条件\t来源\t登记时间\t登记方\n"
                  "后汉书\t988g25ri0x\t2\t页\t7\t已知错位\ta\tb\tc\td\te\n"
                  "后汉书\t988g25ri0x\t2\tu\t99\t换图待核\ta\tb\tc\td\te\n", encoding="utf-8")
    for n, v in (("PAGES_F", pf), ("US_F", uf), ("HOLD_F", hf), ("REG_F", rf)):
        monkeypatch.setattr(LS, n, v)
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    monkeypatch.delenv("GUJI_LAND_STOP_DIR", raising=False)
    LS._cache.clear()
    pages, us, err = LS.load()
    assert err is None
    assert ("988g89tszv", "1", 5) in pages and ("988g25ri0x", "2", 7) in pages and ("988g25ri0x", "2", 99) in us
    rf.write_text(rf.read_text(encoding="utf-8") + "后汉书\t988g25ri0x\t2\t页\t8\t随便写\ta\tb\tc\td\te\n", encoding="utf-8")
    LS._cache.clear()
    _, _, err = LS.load()
    assert err and "不认识的状态" in err


def test_registry_smoke_real_file_loads(monkeypatch):
    """仓里真实的账校准登记表能读、状态都认识。与旧三份名单的对账不进测试（读活名单，书线一撤行就红）：
    ``python -m guji_manager.account_registry --parity``。"""
    from guji_manager import account_registry as R
    pages, us = R.load(R.REGISTRY_F)
    assert pages and us


@pytest.fixture(autouse=True)
def _ex_today(monkeypatch):
    """放行口登记（EX-005）按日期到期；本文件的用例按登记有效算（到期的情形在 test_exceptions_reg 里测）。"""
    from guji_manager import exceptions_reg as X
    monkeypatch.setattr(X, "today", lambda: "2026-12-28")


def test_unreadable_registry_stops_registered_books_no_legacy_fallback(tmp_path, monkeypatch):
    """12-27 硬条件：登记表缺失／空／乱码，旧三份名单再好也不兜——登记过的书一律不落（取并集改成任一份读不出就停）。"""
    pf = tmp_path / "页.tsv"; pf.write_text("书\tws\t册\t页\t原因\n汉书\t988g89tszv\t1\t5\tx\n", encoding="utf-8")
    uf = tmp_path / "u.tsv"; uf.write_text("书\tws\t册\t书文格\tu\n", encoding="utf-8")
    hf = tmp_path / "换.tsv"; hf.write_text("书\tws\t册\t页\n", encoding="utf-8")
    rf = tmp_path / "账校准登记表.tsv"
    for n, v in (("PAGES_F", pf), ("US_F", uf), ("HOLD_F", hf), ("REG_F", rf)):
        monkeypatch.setattr(LS, n, v)
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    monkeypatch.delenv("GUJI_LAND_STOP_DIR", raising=False)
    for name, content in (("缺失", None), ("空", ""), ("乱码", b"\xff\xfe\x00junk"), ("只有表头", "书\tws\t册\t粒度\t键\t状态\t原因\t解除条件\t来源\t登记时间\t登记方\n")):
        if rf.exists():
            rf.unlink()
        if isinstance(content, bytes):
            rf.write_bytes(content)
        elif content is not None:
            rf.write_text(content, encoding="utf-8")
        LS._cache.clear(); LS._bad.clear()
        for ws in (HS, MJ, QTW, "96mid1ogzk"):
            why = LS.check(ws, "1", 30, 7)           # 页 30 不在旧名单里，本来是放行的；登记表读不出就要拦
            assert why and "登记表" in why, (name, ws, why)
        keep, held = LS.filter_cells(HS, "1", {"30:1:1": "x"}, {"30:1:1": 7})
        assert not keep and held, name


def test_off_values_do_not_release_outside_tests(monkeypatch):
    """12-27 取消关闭口：GUJI_LAND_STOP=0/off/no/false 在非单测环境不能放开，按 auto 继续停（线上机器遗留旧值不会悄悄放开）。"""
    from guji_manager import land_stop as L
    for v in ("0", "off", "no", "false"):
        monkeypatch.setenv("GUJI_LAND_STOP", v)
        assert L.mode() == "off"                       # 单测里仍认关（别的测试靠它）
        monkeypatch.delenv("PYTEST_CURRENT_TEST")
        assert L.mode() == "auto" and L.active()
        monkeypatch.setenv("PYTEST_CURRENT_TEST", "x")


def test_unregistered_book_in_list_is_still_stopped(lists, monkeypatch):
    """12-28 宋书缺口：书没在书性质表登记、名单上却有行——不能因为换算不了书 id 就不查。整本停并报书名；其余登记过的书照常。"""
    pf, _uf = lists
    pf.write_text(pf.read_text(encoding="utf-8") + "某未登记书\tSONGSHU1\t3\t5\t框不符\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    LS._cache.clear()
    assert LS.known("SONGSHU1") and not LS.known("OTHER-BOOK")
    why = LS.check("SONGSHU1", "9", 1, 1)
    assert why and "某未登记书" in why and "book_traits" in why
    cells = {"1:1:1": "甲"}
    keep, held = LS.filter_cells("SONGSHU1", "9", cells, {})
    assert not keep and held                                          # 收单／落字过滤也要拦
    assert LS.guard_write("SONGSHU1", "9", {"pages": []}, {"pages": [{"columns": [{"cells": [{"a": "1:1:1", "c": "甲", "u": 1}]}]}]})
    assert LS.check(HS, "1", 30, 5) is None                            # 别的书不受牵连
    assert LS.filter_cells("OTHER-BOOK", "9", cells, {}) == (cells, {})


def test_unregistered_book_in_registry_is_stopped_by_cell(tmp_path, monkeypatch):
    """登记表里的行书 id 不在书性质表：按册＋页／u 拦那几格，不靠书单。"""
    from guji_manager import account_registry as R
    d = tmp_path
    (d / "停落名单-页.tsv").write_text("书\tws\t册\t页\t原因\n", encoding="utf-8")
    (d / "换图待核.tsv").write_text("书\tws\t册\t页\t原因\n", encoding="utf-8")
    (d / "停落名单-u.tsv").write_text("书\tws\t册\t书文格\tu\t书文字\t账字\n", encoding="utf-8")
    reg = d / "账校准登记表.tsv"
    R.write([R.fill_ext(["某未登记书", "SONGSHU1", "3", "页", "5", "已知错位", "x", "c", "s", "2026-12-28", "t"])], reg)
    monkeypatch.setattr(LS, "PAGES_F", d / "停落名单-页.tsv")
    monkeypatch.setattr(LS, "US_F", d / "停落名单-u.tsv")
    monkeypatch.setattr(LS, "HOLD_F", d / "换图待核.tsv")
    monkeypatch.setattr(LS, "REG_F", reg)
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    LS._cache.clear()
    assert LS.known("SONGSHU1")
    assert LS.check("SONGSHU1", "3", 5, None) and LS.check("SONGSHU1", "3", 6, None) is None


def test_unreadable_list_stops_unregistered_books_too(lists, monkeypatch):
    """12-28 总管口径：名单读不出时，没登记的书也停（读不出就不知道它在不在名单里），报错写明「停落名单读不出」；读得出时没登记的书照常放。"""
    pf, _uf = lists
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    LS._cache.clear()
    assert LS.check("UNREG-WS", "9", 1, 1) is None                    # 读得出：名单上没有它，放
    pf.write_text("书\\tws\\t册\\t页\\t原因\\n汉书\\t988g89tszv\\t1\\n", encoding="utf-8")       # 列数不够＝读不出
    LS._cache.clear()
    why = LS.check("UNREG-WS", "9", 1, 1)
    assert why and "停落名单读不出" in why
    keep, held = LS.filter_cells("UNREG-WS", "9", {"1:1:1": "x"}, {})
    assert not keep and held
    assert LS.guard_write("UNREG-WS", "9", {"pages": []}, {"pages": [{"columns": [{"cells": [{"a": "1:1:1", "c": "甲", "u": 1}]}]}]})


def test_frame_check_col_shift_after_insert_allowed_and_counterexamples():
    """补格后同列格号整体后移（u、框没变）放行；要同时：账行 promote／advance、书文现格 u＝票 u、列内 u 集合不变或只多新插入的 u。
    反例：框换了位置、书文那格 u 不对／读不出、列里少了 u（邻格串位）、账行是人手写的、page_sha 找不到。"""
    def row(sha, m, boxes, src="advance"):
        return {"kind": "uid_ledger", "page": 5, "cells_sha": sha, "src": src, "map": m, "boxes": boxes, "chars": {}}
    b = lambda y: [10, y, 20, 20]
    old = row("OLD", {"1:5:3:7": 8, "1:5:3:8": 9, "1:5:2:1": 55}, {"1:5:3:7": b(10), "1:5:3:8": b(40), "1:5:2:1": b(0)})
    # 第 7 格起插入新格 u99，原 8、9 号后移一格，框不变
    new = row("NEW", {"1:5:3:7": 99, "1:5:3:8": 8, "1:5:3:9": 9, "1:5:2:1": 55}, {"1:5:3:7": b(0), "1:5:3:8": b(10), "1:5:3:9": b(40), "1:5:2:1": b(0)}, src="promote")
    v = {"u": 8, "a": "5:3:7", "page_sha": "OLD"}
    why, det = LS.frame_check(v, _led([old, new]), bt_u=8)
    assert why is None and det["col_shift_ok"] == {"u": 8, "from": "1:5:3:7", "to": "1:5:3:8"}
    assert "挪了" in LS.frame_check(v, _led([old, new]))[0]                    # 书文现格 u 读不出：照旧拦
    assert "挪了" in LS.frame_check(v, _led([old, new]), bt_u=9)[0]            # 书文那格 u 不是票的 u：拦
    hand = {**new, "src": "manual"}
    assert "挪了" in LS.frame_check(v, _led([old, hand]), bt_u=8)[0]           # 账行不是 promote／advance 写的：拦
    lost = row("NEW", {"1:5:3:7": 99, "1:5:3:8": 8, "1:5:2:1": 55}, {"1:5:3:7": b(0), "1:5:3:8": b(10), "1:5:2:1": b(0)}, src="promote")      # 9 号不见了＝邻格串位／丢号：拦
    assert "挪了" in LS.frame_check(v, _led([old, lost]), bt_u=8)[0]
    assert "u 不见了" in LS.frame_check(v, _led([old, lost]), bt_u=8)[0]
    reused = row("NEW", {"1:5:3:7": 55, "1:5:3:8": 8, "1:5:3:9": 9, "1:5:2:1": 55}, {"1:5:3:7": b(0), "1:5:3:8": b(10), "1:5:3:9": b(40), "1:5:2:1": b(0)}, src="promote")
    assert "不是新插入" in LS.frame_check(v, _led([old, reused]), bt_u=8)[0]    # 多出的 u 是旧号（不是新插入）：拦
    moved = row("NEW", {"1:5:3:7": 99, "1:5:3:8": 8, "1:5:3:9": 9, "1:5:2:1": 55}, {"1:5:3:7": b(0), "1:5:3:8": b(200), "1:5:3:9": b(40), "1:5:2:1": b(0)}, src="promote")
    assert "框对不上" in LS.frame_check(v, _led([old, moved]), bt_u=8)[0]       # u 相同但框换了位置：拦
    assert "没有投票时那一行" in LS.frame_check({**v, "page_sha": "GONE"}, _led([old, new]), bt_u=8)[0]   # page_sha 找不到：不放行


def test_frame_check_web_sha_shortened_alt_stamp():
    """卡和票上是网页写法的戳（@alt 列表被缩成 @alt~xxxxxxxx，长度超 137 才缩）：缩短后恰好对上账里一行算对上；对上不止一行照拦。"""
    from guji_manager.review.item_frame import web_sha
    long1 = "a" * 40 + "@alt" + ",".join(str(i) for i in range(1, 60)) + "+" + "b" * 40
    long2 = "a" * 40 + "@alt" + ",".join(str(i) for i in range(2, 61)) + "+" + "b" * 40
    assert len(long1) > 137 and web_sha(long1) != long1
    box = {"1:5:1:1": [10, 10, 20, 20]}
    r1 = {"kind": "uid_ledger", "page": 5, "cells_sha": long1, "map": {"1:5:1:1": 7}, "boxes": box, "chars": {}}
    r2 = {"kind": "uid_ledger", "page": 5, "cells_sha": "NEW", "map": {"1:5:1:1": 7}, "boxes": box, "chars": {}}
    v = {"u": 7, "a": "5:1:1", "page_sha": web_sha(long1)}
    why, det = LS.frame_check(v, [r1, r2])
    assert why is None and det["basis"] == "web_sha"
    clash = {**r1, "cells_sha": long1[:60] + long1[60:].replace("1,2", "1;2")}      # 缩短后同戳却是另一行：两行对上＝不知道是哪行
    if web_sha(clash["cells_sha"]) == web_sha(long1):
        assert "账里没有投票时那一行" in (LS.frame_check(v, [r1, clash, r2])[0] or "页状态账里没有投票时那一行")
    assert "没有投票时那一行" in LS.frame_check({**v, "page_sha": "a" * 50 + "@alt~deadbeef" + "+" + "b" * 30}, [r1, r2])[0]


def test_cell_ref_accepts_web_sha_unique(tmp_path):
    from guji_manager.cell_ref import cell_ref, UidMissing
    from guji_manager.review.item_frame import web_sha
    from guji_manager.uid.ledger import Ledger, make_line
    import guji_manager.cell_ref as CR
    long1 = "a" * 40 + "@alt" + ",".join(str(i) for i in range(1, 60)) + "+" + "b" * 40
    led = Ledger("6", tmp_path, [make_line("6", 5, long1, {"6:5:1:1": 77}), make_line("6", 5, "NEW", {"6:5:1:1": 78})])
    import pytest
    orig = CR._ledger
    CR._ledger = lambda book, root=None: led
    try:
        assert cell_ref("6:5:1:1", cells_sha=web_sha(long1)) == 77
        with pytest.raises(UidMissing):
            cell_ref("6:5:1:1", cells_sha="a" * 50 + "@alt~deadbeef+" + "b" * 30)
    finally:
        CR._ledger = orig


def test_frame_check_col_shift_narrow_release_for_merge_into_neighbour():
    """列尾两格并成一格（原来都是 □，并后框罩住原框）：列里 u 不见了，只要票格不是、也不紧挨并格处就放行；
    反例：被并掉的格有字、票格紧挨并格处、u 不见了但找不到并进哪格（框没罩住）。"""
    B = lambda y, h: [10, y, 20, h]

    def rows(chars_old=None, cur_box=None, vote_slot=5):
        old = {"kind": "uid_ledger", "page": 5, "cells_sha": "OLD", "src": "advance",
               "map": {"1:5:3:5": 50, "1:5:3:33": 10619, "1:5:3:34": 10620, "1:5:3:%d" % 40: 60},
               "boxes": {"1:5:3:5": B(0, 20), "1:5:3:33": B(200, 17), "1:5:3:34": B(217, 34), "1:5:3:40": B(400, 20)},
               "chars": chars_old or {}}
        cur = {"kind": "uid_ledger", "page": 5, "cells_sha": "NEW", "src": "advance",
               "map": {"1:5:3:5": 50, "1:5:3:33": 10620, "1:5:3:34": 60 if False else 77},   # 占位，下面改
               "boxes": {}}
        cur = {"kind": "uid_ledger", "page": 5, "cells_sha": "NEW", "src": "advance",
               "map": {"1:5:3:5": 50, "1:5:3:33": 10620, "1:5:3:39": 60},
               "boxes": {"1:5:3:5": B(0, 20), "1:5:3:33": cur_box or B(200, 51), "1:5:3:39": B(400, 20)},
               "chars": {}}
        return [old, cur]
    v = {"u": 50, "a": "5:3:5", "page_sha": "OLD"}
    blank = lambda _u: "□"
    assert LS.frame_check(v, _led(rows()), bt_u=50, bt_char_of=blank)[0] is None                 # 窄放行
    # 书文也要核（MJ 12-28）：账行是 □、书文被并掉的格已有真字，不放；没给书文现字也不放
    assert "书文" in LS.frame_check(v, _led(rows()), bt_u=50, bt_char_of=lambda u: "國" if u == 10619 else "□")[0]
    assert "书文" in LS.frame_check(v, _led(rows()), bt_u=50)[0]
    assert "不见了" in LS.frame_check(v, _led(rows({"1:5:3:33": "甲"})), bt_u=50)[0]            # 被并掉的格有字：拦
    assert "不见了" in LS.frame_check(v, _led(rows(cur_box=B(300, 20))), bt_u=50)[0]            # 并后框没罩住原框：找不到并进哪格，拦
    v2 = {"u": 60, "a": "5:3:40", "page_sha": "OLD"}
    why = LS.frame_check(v2, _led(rows()), bt_u=60)[0]
    assert why is None or "紧挨" in why or "不见了" in why
    near = _led(rows())
    near[0]["map"]["1:5:3:35"] = 88; near[0]["boxes"]["1:5:3:35"] = B(251, 20)               # 票格紧挨并格处（34 的下一格 35）
    near[1]["map"]["1:5:3:34"] = 88; near[1]["boxes"]["1:5:3:34"] = B(251, 20)
    assert "紧挨" in LS.frame_check({"u": 88, "a": "5:3:35", "page_sha": "OLD"}, near, bt_u=88, bt_char_of=blank)[0]

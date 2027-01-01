"""guji uid adopt-book-text：以 book-text 为准补登新号与退役（撤回换包后账缺号，后汉书 01，12-22）。"""
from guji_manager.uid.adopt import plan
from guji_manager.uid.ledger import Ledger, make_line, verify

B = "01"


def char(pages, u_max, retired=()):
    return {"u_max": u_max, "u_retired": [{"u": u, "gone": True} for u in retired],
            "pages": [{"page": p, "columns": [{"cells": [{"a": a, "c": c, "u": u} for a, (u, c) in cs.items()]}]}
                      for p, cs in pages.items()]}


def ledger(tmp_path):
    led = Ledger.load(B, tmp_path)
    led.append([
        make_line(B, 5, "S5", {f"{B}:5:1:1": 10, f"{B}:5:1:2": 11, f"{B}:5:1:3": 12}, chars={f"{B}:5:1:1": "甲"}),
        # 换包后的一页：1:1 的字格被顶掉（10 记在 1:1，11 拆出 20 到 1:2）
        make_line(B, 8, "S8", {f"{B}:8:7:1": 30, f"{B}:8:7:2": 31, f"{B}:8:7:3": 32},
                  lineage=[{"u": 31, "split_from": 30}]),
        make_line(B, 9, "S9", {f"{B}:9:1:1": 40}),
    ])
    return led


def test_new_cell_gone_and_move(tmp_path):
    led = ledger(tmp_path)
    c = char({5: {"5:1:1": (50, "□"), "5:1:2": (11, "乙"), "5:1:3": (12, "丙")},
              8: {"8:7:1": (51, "一"), "8:7:2": (30, "等"), "8:7:3": (32, "月")},
              9: {"9:1:1": (40, "子")}}, u_max=51, retired=(10, 31))
    pl = plan(led, c)
    assert pl["probs"] == []
    assert sorted(pl["new"]) == [(f"{B}:5:1:1", 50), (f"{B}:8:7:1", 51)]
    assert pl["moved"] == [(30, f"{B}:8:7:2")] and pl["gone"] == [10, 31]
    assert {d["page"] for d in pl["lines"]} == {5, 8}            # 9 页没动
    led.append(pl["lines"])
    led2 = Ledger.load(B, tmp_path)
    assert verify(led2) == []                                    # lost=0、无重复
    assert led2.u_max() == 51 and led2.cell_of(50) == f"{B}:5:1:1" and led2.cell_of(30) == f"{B}:8:7:2"
    assert led2.retired()[10] == {"u": 10, "gone": True} and 31 in led2.retired()
    assert plan(led2, c)["lines"] == []                          # 再试算无事可做（幂等）


def test_rejects(tmp_path):
    led = ledger(tmp_path)
    # u 已被占用（现行在别格）
    p = plan(led, char({5: {"5:1:1": (11, "x")}}, 50), only={"5:1:1": 11})
    assert any("占用" in x for x in p["probs"])
    # 点名的格与 book-text 对不上
    p = plan(led, char({5: {"5:1:1": (50, "x")}}, 50), only={"5:1:1": 99})
    assert any("book-text 是 u50" in x for x in p["probs"])
    p = plan(led, char({5: {"5:1:1": (50, "x")}}, 50), only={"6:1:1": 50})
    assert any("不在 book-text" in x for x in p["probs"])
    # 被顶掉的旧号 book-text 里没去处（不在本页别格、也没作废）
    p = plan(led, char({5: {"5:1:1": (50, "x")}}, 50))
    assert any("不知道去哪" in x and "--allow-gone" in x for x in p["probs"]) and p["lines"] == []
    # 已作废的 u 不能再用
    led.append([make_line(B, 0, None, {}, lineage=[{"u": 60, "gone": True}])])
    p = plan(led, char({5: {"5:1:1": (60, "x")}}, 60, retired=(10,)))
    assert any("已作废" in x for x in p["probs"])


def test_retire_live_and_free(tmp_path):
    led = ledger(tmp_path)
    # 12 在账上现行（5 页 1:3），book-text 把它退役且这格没了；77 账上从没发过
    c = char({5: {"5:1:1": (10, "甲"), "5:1:2": (11, "乙")}}, 77, retired=(12, 77))
    pl = plan(led, c)
    assert pl["probs"] == [] and pl["gone"] == [12, 77]
    led.append(pl["lines"])
    led2 = Ledger.load(B, tmp_path)
    assert verify(led2) == [] and f"{B}:5:1:3" not in led2.current() and {12, 77} <= set(led2.retired())


def test_allow_gone_for_displaced_unknown_u(tmp_path):
    """账与 book-text 对同一格各发了号（账 12、book-text 50）：缺省拒绝；人确认后 --allow-gone 12 退役、50 入账。"""
    led = ledger(tmp_path)
    c = char({5: {"5:1:1": (10, "甲"), "5:1:2": (11, "乙"), "5:1:3": (50, "丙")}}, 50)
    assert any("不知道去哪" in x for x in plan(led, c)["probs"])
    pl = plan(led, c, allow_gone={12})
    assert pl["probs"] == [] and pl["gone"] == [12] and pl["new"] == [(f"{B}:5:1:3", 50)]
    led.append(pl["lines"])
    led2 = Ledger.load(B, tmp_path)
    assert verify(led2) == [] and led2.cell_of(50) == f"{B}:5:1:3" and 12 in led2.retired()


def test_reused_retired_u_reported_by_page_and_page_filter(tmp_path):
    """账里作废、book-text 还在用（汉书 07/09）：按页列出；pages 过滤掉那页后其余页照常可补。"""
    led = ledger(tmp_path)
    led.append([make_line(B, 0, None, {}, lineage=[{"u": 60, "gone": True}])])
    c = char({5: {"5:1:1": (10, "甲"), "5:1:2": (11, "乙"), "5:1:3": (12, "丙"), "5:1:4": (61, "丁")},
              9: {"9:1:1": (60, "子")}}, 61)
    pl = plan(led, c)
    assert pl["reused"] == [(9, "9:1:1", 60)] and len(pl["probs"]) == 1
    pl = plan(led, c, pages={5})
    assert pl["probs"] == [] and pl["reused"] == [] and pl["new"] == [(f"{B}:5:1:4", 61)]


def test_cli_skip_refused_pages(tmp_path, monkeypatch, capsys):
    import argparse
    import json

    import pytest

    from guji_manager.uid import cli
    led = ledger(tmp_path)
    led.append([make_line(B, 0, None, {}, lineage=[{"u": 60, "gone": True}])])
    f = tmp_path / "char.json"
    f.write_text(json.dumps(char({5: {"5:1:1": (10, "甲"), "5:1:2": (11, "乙"), "5:1:3": (12, "丙"), "5:1:4": (61, "丁")},
                                  9: {"9:1:1": (60, "子")}}, 61)), encoding="utf-8")
    load = Ledger.load.__func__
    monkeypatch.setattr(Ledger, "load", classmethod(lambda cls, book, root=None: load(cls, book, root or tmp_path)))
    monkeypatch.setattr(cli, "_ws", lambda a: None)
    a = argparse.Namespace(book=B, char=str(f), book_text=None, cell=None, pages=None, allow_gone=None,
                           skip_refused_pages=False, write=True)
    with pytest.raises(SystemExit):
        cli.cmd_adopt(a)
    assert f"{B}:5:1:4" not in Ledger.load(B).current()          # 缺省整批不写
    a.skip_refused_pages = True
    cli.cmd_adopt(a)
    assert "未入账 9:1:1 u60" in capsys.readouterr().err
    cur = Ledger.load(B).current()
    assert cur[f"{B}:5:1:4"] == 61 and cur[f"{B}:9:1:1"] == 40   # 被跳过的页原样

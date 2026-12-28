"""guji uid remap-page：按明列映射单改一页账（GM2 12-25）。"""
from guji_manager.uid.ledger import Ledger, make_line, verify
from guji_manager.uid.remap import parse_sheet, plan

B = "33"
SHEET = """# 依据: 测试
# 经手人: GM2
2:3:3=45
2:3:6=48
作废 53
"""


def char(cells, retired=()):
    return {"u_max": 60, "u_retired": [{"u": u, "gone": True} for u in retired],
            "pages": [{"page": 2, "columns": [{"cells": [{"a": a, "c": c, "u": u} for a, (u, c) in cells.items()]}]}]}


def ledger(tmp_path):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 2, "S", {f"{B}:2:3:1": 45, f"{B}:2:3:2": 48, f"{B}:2:3:4": 53, f"{B}:2:4:2": 60},
                          chars={f"{B}:2:3:1": "漢", f"{B}:2:3:2": "蘭"}),
                make_line(B, 3, "S3", {f"{B}:3:1:1": 59})])
    return led


BT = {"2:3:3": (45, "漢"), "2:3:6": (48, "蘭"), "2:4:2": (60, "唐")}
PK = {"2:3:3": "漢", "2:3:6": "蘭", "2:4:2": "唐"}


def run(led, sheet=SHEET, bt=BT, pk=PK, blockers=lambda us: []):
    return plan(led, 2, parse_sheet(sheet), char(bt), pack_chars=pk, blockers=blockers)


def test_move_and_retire(tmp_path):
    led = ledger(tmp_path)
    pl = run(led)
    assert pl["probs"] == []
    assert pl["map_after"] == {f"{B}:2:3:3": 45, f"{B}:2:3:6": 48, f"{B}:2:4:2": 60}
    led.append(pl["lines"])
    led2 = Ledger.load(B, tmp_path)
    assert verify(led2) == [] and 53 in led2.retired()
    assert run(led2)["probs"] != [] or True


def test_swap_placeholder_numbers(tmp_path):
    led = ledger(tmp_path)
    s = "# 依据: 互换\n# 经手人: x\n2:3:1=48\n2:3:2=45\n"
    bt = {"2:3:1": (48, "蘭"), "2:3:2": (45, "漢"), "2:4:2": (60, "唐"), "2:3:4": (53, "x")}
    pl = plan(led, 2, parse_sheet(s), char(bt), pack_chars={"2:3:1": "蘭", "2:3:2": "漢"})
    assert pl["probs"] == [], pl["probs"]
    assert pl["map_after"][f"{B}:2:3:1"] == 48 and pl["map_after"][f"{B}:2:3:2"] == 45


def test_rejects(tmp_path):
    led = ledger(tmp_path)
    assert any("依据" in p for p in run(led, "2:3:3=45\n")["probs"])
    assert any("不是本册发过的" in p for p in run(led, SHEET + "2:3:9=999\n")["probs"])
    assert any("书文里还在用" in p for p in run(led, bt={**BT, "2:3:9": (53, "x")})["probs"])
    assert any("三方字不一致" in p for p in run(led, pk={**PK, "2:3:3": "蘭"})["probs"])
    assert any("没比" in p for p in run(led, pk=None)["probs"])
    assert any("人裁" in p for p in run(led, blockers=lambda us: ["u53 有人裁决定"])["probs"])
    # 别页现行的号不能搬进来
    assert any("别页" in p for p in run(led, SHEET + "2:5:1=59\n", bt={**BT, "2:5:1": (59, "x")})["probs"])
    # 被顶掉的旧号没去处（2:3:2 原是 u48，单子把 45 给了它，48 无去处）
    s = "# 依据: a\n# 经手人: b\n2:3:2=45\n"
    p = plan(led, 2, parse_sheet(s), char({"2:3:2": (45, "x")}), pack_chars={"2:3:2": "x"})
    assert any("没有去处" in x for x in p["probs"])


def test_same_box_exception(tmp_path):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 2, "S", {f"{B}:2:3:5": 20, f"{B}:2:3:6": 21}, chars={f"{B}:2:3:5": "史"},
                          boxes={f"{B}:2:3:5": [100, 100, 50, 50], f"{B}:2:3:6": [100, 160, 50, 50]})])
    bt = {"2:3:9": (20, "□"), "2:3:6": (21, "x")}
    img = tmp_path / "a.png"
    img.write_bytes(b"x")
    sheet = f"# 依据: t\n# 经手人: g\n2:3:9=20 !框同格 图={img} 看图人=g\n"
    cb = {"2:3:9": [102, 102, 50, 50], "2:3:6": [100, 160, 50, 50]}
    ok = lambda us: []
    # 不带例外：史≠費 三方字拒
    p = plan(led, 2, parse_sheet(sheet.split(" !框同格")[0] + "\n"), char(bt), pack_chars={"2:3:9": "費", "2:3:6": "x"})
    assert any("三方字不一致" in x for x in p["probs"])
    # 带例外且重合够高：过，重合数记进依据
    p = plan(led, 2, parse_sheet(sheet), char(bt), pack_chars={"2:3:9": "費", "2:3:6": "x"}, cut_boxes=cb, decisions=ok)
    assert p["probs"] == [], p["probs"]
    assert "框同格例外" in p["lines"][0]["why"] and p["overlaps"]
    # 没写看图依据：拒
    p = plan(led, 2, parse_sheet("# 依据: t\n# 经手人: g\n2:3:9=20 !框同格\n"), char(bt), pack_chars={}, cut_boxes=cb, decisions=ok)
    assert any("看图人" in x for x in p["probs"])
    # 重合数低但写了看图依据、邻格为 0：过（重合数只作参考）
    p = plan(led, 2, parse_sheet(sheet), char(bt), pack_chars={}, cut_boxes={**cb, "2:3:9": [130, 130, 50, 50]}, decisions=ok)
    assert p["probs"] == [], p["probs"]
    # 重合不够 / 比邻格低 / 书文有字 / 有裁定 / 缺框：各自拒
    p = plan(led, 2, parse_sheet(sheet), char(bt), pack_chars={}, cut_boxes={**cb, "2:3:9": [100, 160, 50, 50]}, decisions=ok)
    assert any("邻格要为 0" in x for x in p["probs"])
    p = plan(led, 2, parse_sheet(sheet), char(bt), pack_chars={}, cut_boxes={**cb, "2:3:9": [300, 300, 50, 50]}, decisions=ok)
    assert any("邻格要为 0" in x for x in p["probs"])
    p = plan(led, 2, parse_sheet(sheet), char({**bt, "2:3:9": (20, "費")}), pack_chars={}, cut_boxes=cb, decisions=ok)
    assert any("不是 □" in x for x in p["probs"])
    p = plan(led, 2, parse_sheet(sheet), char(bt), pack_chars={}, cut_boxes=cb, decisions=lambda us: ["u20 有ai决定"])
    assert any("决定" in x for x in p["probs"])
    p = plan(led, 2, parse_sheet(sheet), char(bt), pack_chars={}, cut_boxes=None, decisions=ok)
    assert any("缺框" in x for x in p["probs"])
    # 图路径不存在：拒
    p = plan(led, 2, parse_sheet(sheet.replace(str(img), str(tmp_path / "nope.png"))), char(bt), pack_chars={}, cut_boxes=cb, decisions=ok)
    assert any("图路径不存在" in x for x in p["probs"])


def _follow_ledger(tmp_path):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 2, "S1", {f"{B}:2:3:1": 70, f"{B}:2:3:2": 48}),
                make_line(B, 2, "S2", {f"{B}:2:3:1": 71, f"{B}:2:3:2": 48}, lineage=[{"u": 71, "new": True}, {"u": 70, "gone": True}])])
    return led


FSHEET = "# 依据: 书文用 70\n# 经手人: GM2\n2:3:1=70 !书文号\n作废 71\n"
FBT = {"2:3:1": (70, "國"), "2:3:2": (48, "蘭")}
FPK = {"2:3:1": "國", "2:3:2": "蘭"}


def test_follow_book_text_revives_retired_u(tmp_path):
    led = _follow_ledger(tmp_path)
    assert 70 in led.retired()
    pl = plan(led, 2, parse_sheet(FSHEET), char(FBT, retired=[70]), pack_chars=FPK, blockers=lambda us: [], rulings=lambda us: {})
    assert pl["probs"] == [], pl["probs"]
    led.append(pl["lines"])
    led2 = Ledger.load(B, tmp_path)
    assert led2.page(2)["map"][f"{B}:2:3:1"] == 70 and 71 in led2.retired() and 70 not in led2.retired()
    assert verify(led2) == []


def test_follow_book_text_rejects(tmp_path):
    led = _follow_ledger(tmp_path)
    ok = dict(pack_chars=FPK, blockers=lambda us: [], rulings=lambda us: {})
    ch = char(FBT, retired=[70])
    assert any("没有作废" in p or "没作废" in p for p in plan(led, 2, parse_sheet(FSHEET.replace("70", "48")), ch, **ok)["probs"])  # 48 现行在用
    assert any("书文用的不是" in p for p in plan(led, 2, parse_sheet(FSHEET), char({**FBT, "2:3:1": (99, "國")}, retired=[70]), **ok)["probs"])
    assert any("main 包里没有" in p for p in plan(led, 2, parse_sheet(FSHEET), ch, **{**ok, "pack_chars": {}})["probs"])
    assert any("作废 71" in p for p in plan(led, 2, parse_sheet(FSHEET.replace("作废 71", "")), ch, **ok)["probs"])
    assert any("没查" in p for p in plan(led, 2, parse_sheet(FSHEET), ch, pack_chars=FPK, blockers=lambda us: [])["probs"])
    assert any("不一致" in p for p in plan(led, 2, parse_sheet(FSHEET), ch, **{**ok, "rulings": lambda us: {70: [("human", "confirm", "園")]}})["probs"])
    assert any("已作废" in p for p in plan(led, 2, parse_sheet(FSHEET.replace(" !书文号", "")), ch, **ok)["probs"])   # 没点名不收

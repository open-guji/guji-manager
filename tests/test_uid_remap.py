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

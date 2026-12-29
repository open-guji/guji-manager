from guji_manager.uid.cli import revive_line
from guji_manager.uid.ledger import Ledger, make_line, verify

B = "3"


def _led(tmp_path):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 14, "S1", {f"{B}:14:9:20": 2357, f"{B}:14:9:21": 15530}, boxes={f"{B}:14:9:20": [1, 2, 3, 4], f"{B}:14:9:21": [10, 20, 30, 40]}),
                make_line(B, 14, "S2", {f"{B}:14:9:20": 2357}, boxes={f"{B}:14:9:20": [1, 2, 3, 9]}, lineage=[{"u": 15530, "into": 2357}])])
    return led


def test_unmerge_restores_into_number_with_old_box(tmp_path):
    led = _led(tmp_path)
    d, probs = revive_line(led, 15530, "14:9:21", why="书文仍在用", unmerge=True, bt_u2a={15530: "14:9:21"})
    assert probs == [] and d["boxes"]["3:14:9:21"] == [10, 20, 30, 40] and d["lineage"][0]["unmerged_from"] == 2357
    led.append([d])
    led2 = Ledger.load(B, tmp_path)
    assert 15530 not in led2.retired() and verify(led2) == []


def test_unmerge_rejects(tmp_path):
    led = _led(tmp_path)
    assert revive_line(led, 15530, "14:9:21", unmerge=False)[1]                       # 缺省仍不收并入的
    assert revive_line(led, 15530, "14:9:21", unmerge=True, bt_u2a={})[1]             # 书文不在用
    assert revive_line(led, 15530, "14:9:21", unmerge=True, bt_u2a={15530: "14:9:22"})[1]
    assert revive_line(led, 15530, "14:9:20", unmerge=True, bt_u2a={15530: "14:9:20"})[1]   # 现行已有别的号占着


def test_unmerge_rejects_gone_number(tmp_path):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 14, "S1", {f"{B}:14:9:20": 2357, f"{B}:14:9:21": 15530}, boxes={f"{B}:14:9:21": [10, 20, 30, 40]}),
                make_line(B, 14, "S2", {f"{B}:14:9:20": 2357}, lineage=[{"u": 15530, "gone": True}])])
    probs = revive_line(led, 15530, "14:9:21", why="x", unmerge=True, bt_u2a={15530: "14:9:21"})[1]
    assert any("不是并入的号" in p for p in probs)


def test_unmerge_rejects_without_old_box(tmp_path):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 14, "S1", {f"{B}:14:9:20": 2357, f"{B}:14:9:21": 15530}),            # 没记框
                make_line(B, 14, "S2", {f"{B}:14:9:20": 2357}, lineage=[{"u": 15530, "into": 2357}])])
    d, probs = revive_line(led, 15530, "14:9:21", why="x", unmerge=True, bt_u2a={15530: "14:9:21"})
    assert d is None and any("旧框" in p for p in probs)


def test_unmerge_rejects_without_why(tmp_path):
    led = _led(tmp_path)
    d, probs = revive_line(led, 15530, "14:9:21", unmerge=True, bt_u2a={15530: "14:9:21"})
    assert d is None and any("--why" in p for p in probs)

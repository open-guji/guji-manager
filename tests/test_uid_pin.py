"""GUJI_UID_PIN_LIST：入账时人定某格接哪个旧 u（uid/pin.py，12-25 MJ）。"""
import pytest

from guji_manager.uid import _Counter, enter_page, pin, source
from guji_manager.uid.ledger import Ledger, make_line, verify
from guji_manager.uid.match import Cell, match_page

B = "5"


def _old_cells():
    # 46:2 两对半格（1a/1b、2a/2b）＋整格 3
    return [Cell(f"{B}:46:2:1a", (1020, 100, 1040, 150), "卜"), Cell(f"{B}:46:2:1b", (1000, 100, 1015, 130), "丁"),
            Cell(f"{B}:46:2:2a", (1025, 160, 1040, 175), "亥"), Cell(f"{B}:46:2:2b", (1000, 150, 1015, 200), "寸"),
            Cell(f"{B}:46:2:3", (1000, 210, 1040, 260), "脽")]


def _new_cells():
    return [Cell(f"{B}:46:2:1", (995, 100, 1045, 150), "下"), Cell(f"{B}:46:2:2", (995, 150, 1045, 205), "利"),
            Cell(f"{B}:46:2:3", (990, 210, 1045, 262), "脈")]


OLD_U = {f"{B}:46:2:1a": 10011, f"{B}:46:2:1b": 13190, f"{B}:46:2:2a": 10012, f"{B}:46:2:2b": 13191, f"{B}:46:2:3": 10013}


def _ledger(tmp_path):
    led = Ledger.load(B, tmp_path)
    boxes = {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in _old_cells()}
    led.append([make_line(B, 46, "OLD", OLD_U, boxes=boxes, chars={c.id: c.c for c in _old_cells()})])
    return led


def _pin_file(tmp_path, rows):
    p = tmp_path / "pins.tsv"
    p.write_text("册\t格\tu\t并入\t理由\n" + "".join("\t".join(r) + "\n" for r in rows), encoding="utf-8")
    return str(p)


def _cut():
    cells = _new_cells()
    return source.PageCut(46, "NEW", cells, {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in cells})


def test_load_filters_book_and_requires_why(tmp_path):
    f = _pin_file(tmp_path, [["5", "46:2:1", "10011", "13190", "看图一字下"], ["6", "1:1:1", "1", "", "别册"]])
    got = pin.load(f, "5")
    assert got == {46: [{"cell": "5:46:2:1", "u": 10011, "into": [13190], "why": "看图一字下"}]}
    with pytest.raises(pin.PinError):
        pin.load(_pin_file(tmp_path, [["5", "46:2:1", "10011", "", ""]]), "5")


def test_pins_keep_book_text_u_and_merge_halves(tmp_path, monkeypatch):
    led = _ledger(tmp_path)
    f = _pin_file(tmp_path, [["5", "46:2:1", "10011", "13190", "原图一字下"],
                              ["5", "46:2:2", "10012", "13191", "原图一字利"],
                              ["5", "46:2:3", "10013", "", "同一格"]])
    monkeypatch.setenv("GUJI_UID_PIN_LIST", f)
    d = enter_page(led, _cut(), _Counter(13300))
    assert d["map"] == {f"{B}:46:2:1": 10011, f"{B}:46:2:2": 10012, f"{B}:46:2:3": 10013}
    assert not any(x.get("gone") for x in d["lineage"])
    assert {(x["u"], x["into"]) for x in d["lineage"] if x.get("into") is not None} == {(13190, 10011), (13191, 10012)}
    assert [p["cell"] for p in d["pins"]] == [f"{B}:46:2:1", f"{B}:46:2:2", f"{B}:46:2:3"]
    led.append([d])
    assert verify(Ledger.load(B, tmp_path)) == []


def test_without_pins_same_input_differs(tmp_path, monkeypatch):
    """对照：不钉时自动配对不保证三个书文 u 都接上（钉只改点名的格）。"""
    monkeypatch.delenv("GUJI_UID_PIN_LIST", raising=False)
    led = _ledger(tmp_path)
    d = enter_page(led, _cut(), _Counter(13300))
    assert "pins" not in d


def test_pin_rejects_u_not_on_page(tmp_path, monkeypatch):
    led = _ledger(tmp_path)
    monkeypatch.setenv("GUJI_UID_PIN_LIST", _pin_file(tmp_path, [["5", "46:2:1", "99999", "", "错号"]]))
    with pytest.raises(pin.PinError):
        enter_page(led, _cut(), _Counter(13300))


def test_pin_rejects_cell_not_in_cut(tmp_path, monkeypatch):
    led = _ledger(tmp_path)
    monkeypatch.setenv("GUJI_UID_PIN_LIST", _pin_file(tmp_path, [["5", "46:2:9", "10011", "", "没这格"]]))
    with pytest.raises(pin.PinError):
        enter_page(led, _cut(), _Counter(13300))


def test_pin_rejects_u_held_by_other_cell(tmp_path):
    old, new = _old_cells(), _new_cells()
    m = match_page(old, OLD_U, new, _Counter(13300))
    holder = next(k for k, v in m.map.items() if v == 10013)
    other = next(k for k in m.map if k != holder)
    with pytest.raises(pin.PinError):
        pin.apply(m, 46, set(OLD_U.values()), [{"cell": other, "u": 10013, "into": [], "why": "x"}])


def test_replaced_old_u_goes_into_pinned(tmp_path):
    """被钉顶掉的是本页旧号：不退役，记并进钉的号。"""
    old, new = _old_cells(), _new_cells()
    m = match_page(old, OLD_U, new, _Counter(13300))
    m.map[f"{B}:46:2:1"] = 13190
    m.lineage[:] = [x for x in m.lineage if x.get("u") != 13190] + [{"u": 10011, "gone": True}]
    pin.apply(m, 46, set(OLD_U.values()), [{"cell": f"{B}:46:2:1", "u": 10011, "into": [], "why": "x"}])
    assert m.map[f"{B}:46:2:1"] == 10011
    assert {"u": 13190, "into": 10011} in m.lineage and not any(x.get("u") == 10011 for x in m.lineage)


def test_warns_when_into_is_another_pin(capsys):
    old, new = _old_cells(), _new_cells()
    m = match_page(old, OLD_U, new, _Counter(13300))
    try:
        pin.apply(m, 46, set(OLD_U.values()), [{"cell": f"{B}:46:2:1", "u": 10011, "into": [10012], "why": "x"},
                                               {"cell": f"{B}:46:2:2", "u": 10012, "into": [], "why": "y"}])
    except pin.PinError:
        pass
    assert "也是别的钉的号" in capsys.readouterr().err

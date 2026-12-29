"""人裁出处核的历史行登记（CV0 12-28 来信 #160／#161）。"""
import datetime as dt

import pytest

from guji_manager import decisions_client as DC
from guji_manager import human_legacy as HL

LATE = dt.date(2027, 2, 1)
#: 库里同一格现有的人裁 (book, kind, value, ts)
CELL: list = []
ROW = {"ws": "wsx", "id": "evt_old_1", "book": "01", "u": 12, "value": "古", "level": "human", "by": "QTW"}


@pytest.fixture()
def one_row(tmp_path, monkeypatch):
    p = tmp_path / "t.tsv"
    p.write_text("# 注\nws\tid\tbook\tu\tvalue\tkind\tts\t类别\t依据\t登记日\n"
                 "wsx\tevt_old_1\t01\t12\t古\tconfirm\t2026-12-01T00:00:00Z\tx\t\t2026-12-28\n", encoding="utf-8")
    monkeypatch.setattr(DC, "_rulings_at", lambda ws, u, ck: list(CELL))
    CELL.clear()
    monkeypatch.setattr(HL, "TABLE", p)
    HL.table.cache_clear(); HL._ids.cache_clear()
    yield
    HL.table.cache_clear(); HL._ids.cache_clear()


def verdict(d):
    r = DC.human_origin_problem(d, today=LATE)
    return r and r[0]


def test_registered_row_passes_only_when_everything_matches(one_row):
    assert verdict(ROW) is None
    assert verdict({**ROW, "book": "vol01"}) is None                      # 册名写法不同仍是同一册
    for k, v in (("id", "evt_new_2"), ("ws", "wsy"), ("book", "02"), ("u", 13), ("value", "右"), ("value", "")):
        assert verdict({**ROW, k: v}) == "block", (k, v)


def test_derived_id_needs_explicit_legacy_row_not_a_prefix(one_row):
    copy = {**ROW, "id": "evt_old_1~u"}
    assert verdict(copy) == "block"                                       # 不按 id 前缀放过
    payload = {}
    HL.carry(payload, "evt_old_1")
    assert payload == {"legacy_row": "evt_old_1"}
    assert verdict({**copy, "extra": payload}) is None
    assert verdict({**copy, "extra": payload, "value": "右"}) == "block"   # 抄件改了字照样要凭据
    HL.carry(payload, "evt_old_1~u")                                      # 抄件的抄件：原记录不改
    assert payload == {"legacy_row": "evt_old_1"}
    other = {}
    HL.carry(other, "evt_not_registered")
    assert other == {}


def test_legacy_row_on_an_unrelated_new_id_is_refused(one_row):
    for new_id in ("evt_new_9", "evt_old_10", "evt_old_1x"):
        assert verdict({**ROW, "id": new_id, "extra": {"legacy_row": "evt_old_1"}}) == "block", new_id


def test_newer_different_ruling_on_the_cell_blocks_the_old_value(one_row):
    CELL.append(("01", "confirm", "右", "2026-12-02T00:00:00Z"))          # 用户后来改了字
    assert verdict(ROW) == "block"
    assert verdict({**ROW, "id": "evt_old_1~u", "extra": {"legacy_row": "evt_old_1"}}) == "block"
    CELL[:] = [("01", "seg_defect", "", "2026-12-02T00:00:00Z")]          # 后来判了切坏
    assert verdict(ROW) == "block"
    CELL[:] = [("vol01", "confirm", "右", "认不出的时间")]                  # 时间认不出按更新算
    assert verdict(ROW) == "block"
    CELL[:] = [("01", "confirm", "古", "2026-12-02T00:00:00Z"),           # 后来又认了同一个字
               ("01", "confirm", "右", "2026-11-30T00:00:00Z"),           # 更早的旧票不算
               ("02", "confirm", "右", "2026-12-05T00:00:00Z")]           # 别册同号 u 不算
    assert verdict(ROW) is None


def test_lookup_failure_does_not_let_a_row_through(one_row, monkeypatch):
    def boom(ws, u, ck):
        raise OSError("读库失败")
    monkeypatch.setattr(DC, "_rulings_at", boom)
    assert verdict(ROW) == "block"
    assert HL.registered(ROW) is False                                    # 不给查法也不放过


def test_migration_tools_carry_the_registration(one_row):
    from guji_manager.ops import decision_fill as F
    row = {"ws": "wsx", "id": "evt_old_1", "book": "01", "unit": "cell", "u": None, "kind": "confirm", "value": "古",
           "level": "human", "submitted_by": "QTW", "ts": "2026-12-01T00:00:00Z", "batch": "b", "extra": {}}
    d = F.build(row, 12, by="t", at="2026-12-29T00:00:00Z", table_name="t.tsv", table_sha="0")
    assert d["extra"]["legacy_row"] == "evt_old_1"
    assert verdict(d) is None


def test_shipped_table_is_closed():
    """12-28 截止：只许减不许加；加行要改这条测试（走评审）。"""
    HL.table.cache_clear(); HL._ids.cache_clear()
    lines = [x.split("\t") for x in HL.TABLE.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")]
    rows = lines[1:]
    assert len(rows) <= 291 and len(HL.table()) == len(rows)
    assert {r[9] for r in rows} == {"2026-12-28"}

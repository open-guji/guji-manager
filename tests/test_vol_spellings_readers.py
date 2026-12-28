"""册名写法不一（01／001）的旧决定行，读口要按册号认（12-28：汉书文渊阁 001 共 78 行、殿本等三位写法旧行，按两位册名精确查会漏）。"""
import sqlite3

from guji_manager.ops import item_reframe


def _db():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE text_decision (ws TEXT, id TEXT, book TEXT, unit TEXT, u INTEGER)")
    c.executemany("INSERT INTO text_decision VALUES (?,?,?,?,?)", [
        ("w", "a", "01", "cell", 10), ("w", "b", "001", "cell", 11), ("w", "c", "02", "cell", 12), ("x", "d", "001", "cell", 13)])
    return c


def test_voted_us_counts_other_spelling_rows():
    assert item_reframe.voted_us(_db(), "w", "01", [10, 11, 12, 13]) == {10, 11}
    assert item_reframe.voted_us(_db(), "w", "1", [10, 11]) == {10, 11}


def test_archive_ready_and_lacuna_use_spellings():
    import inspect
    from guji_manager.ops import lacuna_fill_plan
    from guji_manager.uid import archive_ready
    from guji_manager.datastore import ruling_void
    for m in (lacuna_fill_plan, archive_ready, ruling_void):
        assert "spellings" in inspect.getsource(m)

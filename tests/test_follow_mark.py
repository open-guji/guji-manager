from guji_manager import follow_mark as F


def test_is_follow_field_forms():
    assert F.is_follow({"extra": {"follow": True}})
    assert F.is_follow({"extra": '{"_ev": {"p": {"follow": true}}}'})
    assert F.is_follow({"payload": {"follow": True}})
    assert not F.is_follow({"extra": {"_ev": {"p": {"shape": "字"}}}, "payload": {}})
    assert not F.is_follow(None)


def test_is_follow_list(tmp_path, monkeypatch):
    p = tmp_path / "跟随格.tsv"
    p.write_text("# x\n988mhdsvsz\t04\t36841\tH-sheldon-1218-card04v2\t备注\n96mid1ogzk\t5\t7\tB\t\n", encoding="utf-8")
    monkeypatch.setattr(F, "_list_text", lambda: p.read_text(encoding="utf-8"))
    assert F.is_follow({"ws": "988mhdsvsz", "book": "04", "u": 36841})
    assert F.is_follow({"book": "5", "u": 7}, ws="96mid1ogzk")           # 两本书、册号补零不补零都认
    assert not F.is_follow({"ws": "988mhdsvsz", "book": "4", "u": 99})


class DC:
    def __init__(self, rows): self.rows = rows
    def list_page(self, ws, book=None, u=None): return [r for r in self.rows if r["u"] == u], None


def test_plan_dry_run_lists_human_rows_only():
    rows = [{"id": "a", "u": 1, "level": "human", "batch": "B"}, {"id": "b", "u": 1, "level": "ai", "batch": "B"},
            {"id": "c", "u": 2, "level": "human", "batch": "B", "extra": {"follow": True}}]
    pl = F.plan(DC(rows), "w", "04", [1, 2, 3], "B")
    assert [d["id"] for d in pl["rows"]] == ["a"] and pl["already"] == 1 and pl["missing"] == [3]


def test_apply_not_enabled(tmp_path):
    import pytest
    f = tmp_path / "u.txt"; f.write_text("1\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="暂未启用"):
        F.run(DC([{"id": "a", "u": 1, "level": "human"}]), "w", "04", str(f), batch=None, apply=True)

"""按 书＋册＋u 取裁定：别册同号不串（GM2 12-27 反查脚本只按 u 对，误判 8 格）。"""
import re
from pathlib import Path

from guji_manager import cell_decisions as C


def test_norm_vol():
    assert C.norm_vol("038") == "38" and C.norm_vol("vol38") == "38" and C.norm_vol(38) == "38" and C.norm_vol("a") == "a"


def test_other_vol_same_u_not_mixed():
    rows = [{"id": "e1", "book": "01", "u": 11927, "value": "甲"}, {"id": "e2", "book": "25", "u": 11927, "value": "乙"},
            {"id": "e3", "book": "025", "u": 11927, "value": "丙"}]
    got = C.for_cells(rows, [("25", 11927)])
    assert [r["id"] for r in got[("25", 11927)]] == ["e2", "e3"]
    assert C.for_cells(rows, [("01", 11927)])[("1", 11927)][0]["id"] == "e1"


def test_fetch_filters_by_vol():
    def read(sql, params):
        assert "u IN" in sql
        return ["id", "book", "u", "value"], [("e1", "01", 5, "甲"), ("e2", "02", 5, "乙")]
    assert [r["id"] for r in C.fetch(read, "ws", [("02", 5)])[("2", 5)]] == ["e2"]


# 扫描：manager 里 SELECT … FROM text_decision … u IN 的查询，同一个函数里必须有按册过滤的字样（book／vol／册）；已核的例外写死。
_OK = {("ops/exclusion_reconcile.py", "fetch_decisions"), ("review/settle_sync.py", "_ballot_times")}


def test_u_only_queries_filter_vol():
    root = Path(__file__).resolve().parent.parent / "guji_manager"
    bad = []
    for f in root.rglob("*.py"):
        t = f.read_text(encoding="utf-8")
        for m in re.finditer(r"FROM text_decision[^\"']{0,400}?\bu\s+IN\b", t, re.S | re.I):
            fn = None
            for d in re.finditer(r"^def (\w+)\(", t[:m.start()], re.M):
                fn = d.group(1)
            seg_start = t.rfind("\ndef ", 0, m.start())
            seg_end = t.find("\ndef ", m.end())
            seg = t[seg_start: seg_end if seg_end > 0 else len(t)]
            rel = f.relative_to(root).as_posix()
            if (rel, fn) in _OK:
                continue
            if not re.search(r"book|\bvol\b|norm_vol|册", seg):
                bad.append((rel, fn))
    assert not bad, f"按 u 查 text_decision 却没按册过滤：{bad}（用 guji_manager.cell_decisions.fetch／for_cells）"

"""guji text crops：清单读取、u→同格 key 对账、退役剔出（不连库、不出图）。"""
import importlib.util
from pathlib import Path

from guji_manager.uid.ledger import Ledger

_f = Path(__file__).resolve().parents[1] / "tools" / "dianjiao" / "crops.py"
_spec = importlib.util.spec_from_file_location("crops_mod", _f)
C = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(C)


def _ledger():
    led = Ledger("097", Path("/nonexistent/097.jsonl"), [])
    led.lines.append({"id": "x", "kind": "uid_ledger", "v": 1, "book": "097", "page": 3,
                      "map": {"097:3:1:1": 10, "097:3:1:2": 11},
                      "lineage": [{"u": 12, "gone": True}, {"u": 13, "into": 10}]})
    return led


def test_read_list_alias_and_extra(tmp_path):
    p = tmp_path / "a.tsv"
    p.write_text("vol\tU\t备注\n097\t10\thi\n\n", encoding="utf-8")
    hdr, items = C.read_list(p)
    assert hdr == ["vol", "U", "备注"] and items[0]["_vol"] == "097" and items[0]["_u"] == 10


def test_resolve_u_current_retired_missing():
    items = [{"_vol": "097", "_u": u} for u in (10, 12, 13, 99)]
    C.resolve_u(items, "ws", ledgers={"097": _ledger()})
    assert items[0]["_key"] == "097:3:1:1"
    assert "gone" in items[1]["_note"] and "并进 u10" in items[2]["_note"]
    assert "不在现行账" in items[3]["_note"]


def test_resolve_u_no_ledger():
    items = [{"_vol": "zzz", "_u": 1}]
    C.resolve_u(items, "ws", ledgers={"zzz": Ledger("zzz", Path("/x"), [])})
    assert "无" in items[0]["_note"]

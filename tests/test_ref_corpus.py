"""参校本从殆知阁 jsonl 分片现拼（缺 *_wyg_daizhige.txt 时）。"""
import json

from guji_manager.ops import ref_corpus as RC


def _rec(name, cols, cover=False, ncol=2):
    return {"book": {"name": name}, "cols": cols, "cover": cover, "geom": {"ncol": ncol}}


def test_build_reading_order_and_book_filter(tmp_path):
    d = tmp_path / "ws" / "corpus" / "daizhige"
    d.mkdir(parents=True)
    recs = [
        _rec("某書__甲", [{"no": 0, "runs": [{"t": "text", "start": 0, "s": "甲乙"}]},
                        {"no": 1, "runs": [{"t": "text", "start": 0, "s": "丙"}, {"t": "note", "start": 1, "r": [[0, "丁戊"]], "l": [[0, "己"]]}]},
                        {"no": 2, "runs": [{"t": "text", "s": "庚"}]}], ncol=2),
        _rec("某書補注", [{"no": 0, "runs": [{"t": "text", "s": "不要"}]}]),
        _rec("某書__甲", [{"no": 0, "runs": [{"t": "text", "s": "封面"}]}], cover=True),
    ]
    (d / "0001.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in recs), encoding="utf-8")
    (d / "layout_slots.jsonl").write_text("{}", encoding="utf-8")
    assert RC.ref_text(str(tmp_path), "ws") == "甲乙丙丁戊己庚"

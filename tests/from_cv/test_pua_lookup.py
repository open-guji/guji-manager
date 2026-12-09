"""待收字窗口回查（`guji_manager/review/pua_lookup.py`；原 cv `utils/pua_lookup`，12-07 搬来）。
原 cv `tests/utils/test_dzg_import.py` 里回查的两条，自造殆知阁源 jsonl。"""
from __future__ import annotations

import json

def _rec(rid, page, cols, roll="卷四", cover=False, pua_map=None):
    r = {"id": rid, "page": page, "cols": cols, "cover": cover, "geom": {"cap": 21, "ncol": 9},
         "roll": {"seq": 8, "name": roll}, "book": {"id": 1, "name": "欽定四庫全書總目"}}
    if pua_map:
        r["pua_map"] = pua_map
    return r


def _col(no, *runs):
    return {"no": no, "runs": list(runs)}


def test_resolve_pua_code_by_window(tmp_path):
    """窗口回查原码位：对得上且唯一才认；同窗口两个不同码、对不上、窗口太短都给 None。"""
    from guji_manager.review.pua_lookup import PuaIndex, resolve_pua_code
    cols = [_col(0, {"t": "text", "start": 0, "s": "天地玄黄宇宙日月盈昃辰宿"}),
            _col(1, {"t": "text", "start": 0, "s": "寒来暑往秋收冬藏閏餘成歲"})]
    r = _rec("0001-0001", "1-1a", cols)
    p = tmp_path / "0001.jsonl"
    p.write_text(json.dumps(r, ensure_ascii=False) + "\n", encoding="utf-8")
    idx = PuaIndex.from_source([p])
    assert resolve_pua_code(idx, "天地玄黄宇宙", "日月盈昃辰宿") == "daizhige:U+EA96"
    assert resolve_pua_code(idx, "寒来暑往秋收", "冬藏閏餘成歲") == "daizhige:U+EB10"
    assert resolve_pua_code(idx, "天地玄黄宇宙", "日月盈昃辰宿".replace("日月", "山水")) == "daizhige:U+EA96"  # 容差
    assert resolve_pua_code(idx, "甲乙丙丁戊己", "庚辛壬癸子丑") is None     # 对不上
    assert resolve_pua_code(idx, "宇", "日") is None                       # 窗口太短
    cols2 = [_col(0, {"t": "text", "start": 0, "s": "天地玄黄宇宙日月盈昃辰宿天地玄黄宇宙日月盈昃辰宿"})]
    p.write_text(json.dumps(_rec("0001-0001", "1-1a", cols2), ensure_ascii=False) + "\n", encoding="utf-8")
    assert resolve_pua_code(PuaIndex.from_source([p]), "天地玄黄宇宙", "日月盈昃辰宿") is None   # 同窗口不同码：不认


def test_resolve_pua_code_note_interleaved(tmp_path):
    """双行小注：源里右行读完再读左行，产物常是右一字、左一字交错读；主串对不上时查交错串（A24 R01 E 类）。"""
    from guji_manager.review.pua_lookup import PuaIndex, resolve_pua_code
    cols = [_col(0, {"t": "text", "start": 0, "s": "提要一卷"},
                 {"t": "note", "start": 4, "r": [[0, "兩淮鹽政"]], "l": [[0, "採進本"]]},
                 {"t": "text", "start": 8, "s": "明李某撰其書"})]
    p = tmp_path / "0001.jsonl"
    p.write_text(json.dumps(_rec("0001-0001", "1-1a", cols), ensure_ascii=False) + "\n", encoding="utf-8")
    idx = PuaIndex.from_source([p])
    # 源读序：…兩淮鹽政採進〓本明李…  产物交错：…兩採淮進鹽〓政本明李…
    assert resolve_pua_code(idx, "一卷兩淮鹽政採進", "本明李某撰") == "daizhige:U+EA96"
    assert resolve_pua_code(idx, "一卷兩採淮進鹽", "政本明李某撰") == "daizhige:U+EA96"
    assert idx.alt is not None and idx.alt.stream.startswith("提要一卷兩採淮進鹽〓政本")

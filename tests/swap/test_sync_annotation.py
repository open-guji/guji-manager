"""land --text-apply 落文本时标注层跟着终稿 char 重建（swap.booktext.sync_annotation／declare_annotation_file）。"""
import json

from guji_manager.output import annotation_export as ae
from guji_manager.swap import booktext as B


def _char(chars):
    cells = [{"a": f"3:1:{i + 1}", "c": c, "u": 100 + i} for i, c in enumerate(chars)]
    return {"book_id": "988mhdsvsz", "volume": 4, "pages": [{"page": 3, "columns": [{"col": 1, "cells": cells}]}]}


def _vdir(tmp_path, chars, with_index=True):
    d = tmp_path / "default"
    d.mkdir()
    (d / f"04.char.json").write_text(json.dumps(_char(chars), ensure_ascii=False), encoding="utf-8")
    if with_index:
        (d / "index.json").write_text(json.dumps({"chapters": [{"n": 4, "file": "04"}]}), encoding="utf-8")
    return d


def _frames(monkeypatch, frames):
    monkeypatch.setattr(ae, "read_frames", lambda store, book, pages: frames)
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "ProductStore", lambda *a, **k: object(), raising=False)


FR = {3: [{"kind": "shuming", "group": 0, "col": 1, "cells": ["04:3:1:2", "04:3:1:3"]}]}


def test_rebuilds_from_final_char_and_declares(tmp_path, monkeypatch):
    d = _vdir(tmp_path, "甲乙丙丁")
    _frames(monkeypatch, FR)
    assert B.sync_annotation(d, "04", "04") == 1
    doc = json.loads((d / "04.annotation.json").read_text(encoding="utf-8"))
    assert doc["annotations"][0]["text"] == "乙丙" and doc["annotations"][0]["u_start"] == 101
    assert json.loads((d / "index.json").read_text(encoding="utf-8"))["chapters"][0]["annotation_file"] == "04.annotation.json"
    # 写回文字后（乙→己）：text 跟终稿走
    (d / "04.char.json").write_text(json.dumps(_char("甲己丙丁"), ensure_ascii=False), encoding="utf-8")
    B.sync_annotation(d, "04", "04")
    assert json.loads((d / "04.annotation.json").read_text(encoding="utf-8"))["annotations"][0]["text"] == "己丙"


def test_no_frames_in_new_pack_keeps_annotation_but_drops_entries_whose_u_is_gone(tmp_path, monkeypatch):
    """新包没有框信息（12-22 起）：旧标注层沿用（按 u 刷新），不再整个删掉；要撤框靠读者在判字卡选「无」；u 在新 char 里没了的条目才去掉。"""
    d = _vdir(tmp_path, "甲乙丙丁")
    _frames(monkeypatch, FR)
    B.sync_annotation(d, "04", "04")
    _frames(monkeypatch, {})
    assert B.sync_annotation(d, "04", "04") == 1
    assert (d / "04.annotation.json").exists()
    (d / "04.char.json").write_text(json.dumps({**_char("丁"), "pages": [{"page": 3, "columns": [{"col": 1, "cells": [{"a": "3:1:1", "c": "丁", "u": 103}]}]}]}, ensure_ascii=False), encoding="utf-8")
    assert B.sync_annotation(d, "04", "04") == 0
    assert not (d / "04.annotation.json").exists()
    assert "annotation_file" not in json.loads((d / "index.json").read_text(encoding="utf-8"))["chapters"][0]


def test_nothing_to_do_without_frames_or_old_file(tmp_path, monkeypatch):
    d = _vdir(tmp_path, "甲乙丙丁")
    _frames(monkeypatch, {})
    assert B.sync_annotation(d, "04", "04") == 0
    assert not (d / "04.annotation.json").exists()
    assert "annotation_file" not in json.loads((d / "index.json").read_text(encoding="utf-8"))["chapters"][0]


def test_unreadable_products_leave_file_alone(tmp_path, monkeypatch):
    d = _vdir(tmp_path, "甲乙丙丁")
    (d / "04.annotation.json").write_text('{"keep": 1}', encoding="utf-8")

    def boom(*a, **k):
        raise FileNotFoundError("没有产物")
    monkeypatch.setattr(ae, "read_frames", boom)
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "ProductStore", lambda *a, **k: object(), raising=False)
    assert B.sync_annotation(d, "04", "04") is None
    assert (d / "04.annotation.json").read_text(encoding="utf-8") == '{"keep": 1}'


def _char2(p1, p2):
    def pg(n, chars):
        return {"page": n, "columns": [{"col": 1, "cells": [{"a": f"{n}:1:{i + 1}", "c": c, "u": n * 100 + i} for i, c in enumerate(chars)]}]}
    return {"book_id": "b", "volume": 1, "pages": [pg(3, p1), pg(4, p2)]}


def _fr(cells, edge=None):
    return {"kind": "shuming", "group": 0, "col": 1, "cells": cells, **({"pgedge": edge} if edge else {})}


def test_cross_page_frame_joined_by_pgedge():
    ch = _char2("甲乙丙", "丁戊己")
    got = ae.build(ch, {3: [_fr(["b:3:1:3"], "next")], 4: [_fr(["b:4:1:1"], "prev")]})
    ann = got["annotations"]
    assert len(ann) == 1 and ann[0]["text"] == "丙丁" and ann[0]["anchor"] == {"start": "3:1:3", "end": "4:1:1"}
    assert ann[0]["u_start"] == 302 and ann[0]["u_end"] == 400 and ann[0]["id"] == "n00001"
    assert ae.build(ch, {3: [_fr(["b:3:1:3"], "next")], 4: [_fr(["b:4:1:1"], "prev")]}) == got      # 同输入同 id


def test_cross_page_not_joined_when_unpaired_or_not_at_edge():
    ch = _char2("甲乙丙", "丁戊己")
    only = ae.build(ch, {3: [_fr(["b:3:1:3"], "next")]})
    assert [a["text"] for a in only["annotations"]] == ["丙"]
    mid = ae.build(ch, {3: [_fr(["b:3:1:2"], "next")], 4: [_fr(["b:4:1:1"], "prev")]})        # 不在页尾：不配
    assert [a["text"] for a in mid["annotations"]] == ["乙", "丁"]
    plain = ae.build(ch, {3: [_fr(["b:3:1:3"])], 4: [_fr(["b:4:1:1"])]})                        # 旧产物没有 pgedge：不变
    assert [a["text"] for a in plain["annotations"]] == ["丙", "丁"]


def test_frameless_pack_keeps_old_annotation_by_u(tmp_path, monkeypatch):
    """没开框识别的包换进来（read_frames 空）：旧标注层不清掉，按 u 刷新 anchor／text（康熙04 #30289 这类）。"""
    d = _vdir(tmp_path, "甲乙丙丁")
    old = {"$schema": "https://open-guji.org/schema/annotation/v0.1.json", "book_id": "988mhdsvsz", "volume": 4, "annotations": [
        {"id": "n00001", "type": "frame", "kind": "shuming", "text": "旧", "anchor": {"start": "3:1:9", "end": "3:1:9"},
         "u_start": 101, "u_end": 102, "source": "cv:frame_detect"},
        {"id": "n00002", "type": "frame", "kind": "shuming", "text": "没", "anchor": {"start": "3:1:9", "end": "3:1:9"},
         "u_start": 999, "u_end": 999, "source": "cv:frame_detect"}]}
    (d / "04.annotation.json").write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    _frames(monkeypatch, {})
    n = B.sync_annotation(d, "04", "988mhdsvsz")
    assert n == 1
    got = json.loads((d / "04.annotation.json").read_text(encoding="utf-8"))["annotations"]
    assert got[0]["text"] == "乙丙" and got[0]["anchor"] == {"start": "3:1:2", "end": "3:1:3"} and got[0]["id"] == "n00001"


def test_text_only_landing_cannot_shrink_annotations(tmp_path, monkeypatch):
    """只改字的落定（shrink_ok=False）：新标注条数比旧的少就不写、保留旧文件；换包（shrink_ok=True）照旧可以减。"""
    d = _vdir(tmp_path, "甲乙丙丁")
    _frames(monkeypatch, FR)
    assert B.sync_annotation(d, "04", "04") == 1
    before = (d / "04.annotation.json").read_text(encoding="utf-8")
    _frames(monkeypatch, {3: []})                      # 框全没了（产物缺或没开框识别）
    monkeypatch.setattr(ae, "refresh_by_u", lambda old, char: {**old, "annotations": []})
    assert B.sync_annotation(d, "04", "04", shrink_ok=False) is None
    assert (d / "04.annotation.json").read_text(encoding="utf-8") == before
    # 换包路径允许缩
    assert B.sync_annotation(d, "04", "04", shrink_ok=True) is not None


def test_no_frames_keeps_old_annotations_by_u():
    """康熙 03 回放（fd41afed）：新包没框时 refresh_by_u 保住旧标注；旧 build(frames={}) 会清成 1 条。"""
    import os
    old_p, char_p = "/tmp/ann03_old.json", "/tmp/char03_new.json"
    if not (os.path.exists(old_p) and os.path.exists(char_p)):
        import pytest
        pytest.skip("康熙 03 回放素材不在本机")
    old, char = json.load(open(old_p, encoding="utf-8")), json.load(open(char_p, encoding="utf-8"))
    assert len(ae.refresh_by_u(old, char)["annotations"]) == len(old["annotations"]) == 100


def test_frameless_pack_keeps_human_and_cv_entries_together(tmp_path, monkeypatch):
    """12-21 康熙 03：99 条 cv:frame＋1 条 human 圈，没框的包经 land-web 落字后旧版只剩 1 条人加的；现在 100 条都留（只按 u 刷新）。"""
    chars = "".join(chr(0x4E00 + i) for i in range(120))
    d = _vdir(tmp_path, chars)
    ann = [{"id": f"n{i:05d}", "type": "frame", "kind": "circle", "text": "x", "anchor": {"start": "3:1:1", "end": "3:1:1"},
            "u_start": 100 + i, "u_end": 100 + i, "source": "cv:frame_detect"} for i in range(99)]
    ann.append({"id": "n00099", "type": "frame", "kind": "circle", "text": "x", "anchor": {"start": "3:1:1", "end": "3:1:1"},
                "u_start": 110, "u_end": 110, "source": "human:member:K"})
    (d / "04.annotation.json").write_text(json.dumps({"$schema": "https://open-guji.org/schema/annotation/v0.1.json", "book_id": "988mhdsvsz", "volume": 4, "annotations": ann}, ensure_ascii=False), encoding="utf-8")
    _frames(monkeypatch, {})
    assert B.sync_annotation(d, "04", "988mhdsvsz") == 100
    assert len(json.loads((d / "04.annotation.json").read_text(encoding="utf-8"))["annotations"]) == 100

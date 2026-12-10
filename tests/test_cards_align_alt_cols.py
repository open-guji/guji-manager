"""review/cards._align_ref_maps：改用备选切法的列，参校字读 align_ref `alt_draft`（脉经 3–6 册 12-10）。

备选列比主切多一格时，同号格在两份切分里不是同一个字；待审条目的「参校字」若按主切 `chars` 同号取，
就是下一格的字（4:21:11:15 图是苓、条目写桂）。
"""
import open_guji_cv.steps  # noqa: F401  注册产物种类
from open_guji_cv.core.spec import page_key
from open_guji_cv.products.kinds.recog import (AdmitRec, AlignRec, AltDraft, ColumnAdmit, CoordRec,
                                               PageAdmit, PageAlignRef)
from open_guji_cv.products.store import ProductStore


def _ar(i, s, ch, op="equal"):
    return AlignRec(id=f"b:1:1:{i}", col=1, slot=s, align_char=ch, align_op=op, ref_run=3)


def test_alt_col_ref_from_alt_draft(tmp_path):
    st = ProductStore(tmp_path)
    main = [_ar(1, 1, "茯"), _ar(2, 2, "苓", "replace"), _ar(3, 3, "桂")]       # 主切：少一格
    alt = [_ar(1, 1, "豚"), _ar(2, 2, "茯"), _ar(3, 3, "苓", "replace"), _ar(4, 4, "桂")]
    ref = PageAlignRef(page=1, anchored=True, chars=main, alt_cand=[1], alt_draft=AltDraft(chars=alt))
    st.write("b", "align_ref", page_key(1), {"align_ref": ref})
    recs = [AdmitRec(id=f"b:1:1:{s}", slot=s, admit=True, char="x", doubts=[], evidence={}) for s in range(1, 5)]
    st.write("b", "char_decide", page_key(1), {"char_decide": PageAdmit(page=1, columns=[ColumnAdmit(col=1, chars=recs)],
                                                                         alt_cols=[1])})
    from guji_manager.review.cards import _align_ref_maps
    got, _ = _align_ref_maps(st, "b", 1)
    assert got["b:1:1:3"][0] == "苓" and got["b:1:1:4"][0] == "桂" and got["b:1:1:1"][0] == "豚"
    # 没改用备选的页照旧读主切
    st.write("b", "char_decide", page_key(1), {"char_decide": PageAdmit(page=1, columns=[ColumnAdmit(col=1, chars=recs)])})
    got, _ = _align_ref_maps(st, "b", 1)
    assert got["b:1:1:3"][0] == "桂"

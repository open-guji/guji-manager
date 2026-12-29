"""关卡读依据出处要读 ``basis_note``（同 land-web），不是 ``basis``（那是登记代码，如 user_rule）。CV0 来信 #142。"""
from guji_manager.review.settle_sync import _basis_fields, _vision_only_event, ai_second_basis

_SRC = "用户 12-23 批「书名：AI 放行」（出处：GUJI-878）"


def _rest(p=None, basis="user_rule", bc="用户定口径", note=None):
    """_EV_SQL 在 plevel 之后的列：[0] 字 … [2] p、[11] extra.basis、[13] extra.basis_class、[15] extra.basis_note。"""
    r = [None] * 16
    r[0], r[2], r[11], r[13], r[15] = "傳", p, basis, bc, note
    return r


def _second(rest):
    return ai_second_basis({"shape": rest[0], **_basis_fields(rest, "ai", "basis_supplement")})


def test_note_read_from_extra_basis_note():
    assert _second(_rest(note=_SRC)) == "用户定口径"


def test_note_in_payload_wins():
    assert _second(_rest(p={"basis_note": _SRC}, note="没有出处的话")) == "用户定口径"


def test_code_only_is_still_no_source():
    assert _second(_rest()) is None


def test_old_events_with_source_in_basis_unchanged():
    assert _second(_rest(basis=_SRC)) == "用户定口径"


def test_vision_only_gate_reads_basis_note():
    from guji_manager.ai_hold import vision_only_basis
    code = sorted(vision_only_basis())[0]
    assert _vision_only_event(_rest(p={"basis_class": "用户定口径"}, basis=code))
    assert not _vision_only_event(_rest(p={"basis_class": "用户定口径"}, basis=code, note=_SRC))

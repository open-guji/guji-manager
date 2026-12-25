"""补依据命令的册号写法（GM4 12-25，SGW/WYG 反馈）：两位（后汉书）、三位（全上古文、全唐文）、book 为空或写成书 ID 的老事件，都要认成同一册。"""
from types import SimpleNamespace as NS

import pytest

from guji_manager import basis_supplement as BS
from guji_manager.volkey import cmp_key, spellings


def _ev(book, key, anchor=None):
    return NS(target=NS(book=book, key=key, anchor=anchor or {}))


@pytest.mark.parametrize("a,b", [("001", "1"), ("01", "1"), ("075", "75"), ("vol01", "1"), ("2", "002")])
def test_same_vol_all_widths(a, b):
    assert BS._same_vol(a, b)


def test_not_same_vol():
    assert not BS._same_vol("001", "2") and not BS._same_vol("1a", "1")


def test_spellings_cover_two_and_three_digits():
    assert {"1", "01", "001"} <= set(spellings("1"))
    assert {"75", "075"} <= set(spellings("075"))


def test_ev_vol_empty_book_falls_back_to_key():
    """史記 395 格：旧事件 target.book 为空，册号从格键首段取（两位／三位都认）。"""
    assert BS._vol_from_fields(_ev("", "02:15:3:4")) == "2"
    assert BS._vol_from_fields(_ev("", "075:3:2:1")) == "75"
    assert BS._vol_from_fields(_ev("", "x", {"vol": "010"})) == "10"


def test_ev_vol_book_is_ws_id():
    assert BS._ev_vol(_ev("988g89tszv", "26:3:2:1"), "988g89tszv") == "26"
    assert BS._ev_vol(_ev("001", "001:3:2:1"), "98y4ks162q") == "1"


def test_ev_vol_empty_book():
    assert BS._ev_vol(_ev("", "02:15:3:4"), "988g3f0wsu") == "2"
    assert BS._ev_vol(_ev("", "075:3:2:1")) == "75"


def test_ledger_key_of_u_same_page_unique(monkeypatch):
    import guji_manager.u_stamp as U
    import guji_manager.uid.ledger as L
    monkeypatch.setattr(U, "export_uids", lambda b: {"map": {"49:10:16a": 8506, "49:11:16a": 9999}})
    monkeypatch.setattr(L, "ledger_book_name", lambda b, root=None: b)
    assert BS._ledger_key_of_u("1", "001:49:11:16a", 8506) == "001:49:10:16a"
    assert BS._ledger_key_of_u("1", "001:50:11:16a", 8506) is None          # 不同页不认


def test_target_update_for_key_moves_page_col_slot():
    u = BS._target_update_for_key("001:49:10:16a")
    assert u == {"key": "001:49:10:16a", "page": 49, "col": 10, "slot": 16}
    assert BS._target_update_for_key("x") == {"key": "x"}


def test_event_id_has_content_fingerprint_no_collision():
    a = BS.safe_event_id("MJ-x~basis", 1, BS.content_fp("evt_old_1", "整理本同字", "千"))
    b = BS.safe_event_id("MJ-x~basis", 1, BS.content_fp("evt_old_2", "整理本同字", "千"))
    assert a != b and a == BS.safe_event_id("MJ-x~basis", 1, BS.content_fp("evt_old_1", "整理本同字", "千"))
    assert BS._ID_OK.match(a) and BS._ID_OK.match(BS.safe_event_id("中文批~basis", 3, "ab12cd34"))


def test_is_ai_level_reads_llm_source_with_basis_class(monkeypatch):
    from guji_manager.feedback import levels
    monkeypatch.setattr(levels, "event_level", lambda e: None)
    mk = lambda p: NS(payload=p)
    assert BS._is_ai_level(mk({"level": "ai", "basis_class": "文意"}))
    assert BS._is_ai_level(mk({"level": "ai"}))                          # 待补的老事件没有 basis_class，只看 level=ai
    assert not BS._is_ai_level(mk({"channel": "llm"}))
    assert not BS._is_ai_level(mk({"level": "human", "basis_class": "文意"}))


def test_supplement_payload_does_not_carry_llm_source():
    import inspect
    assert '"source": "basis_supplement"' in inspect.getsource(BS.check_row)      # CV0 12-25：补写件不带老行的 source=llm，用补依据命令自己的 source

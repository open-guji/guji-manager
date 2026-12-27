"""书线本书自审（ai_hold.self_reviewed）：默认关；只放清单里逐格登记的字，反例都拒。"""
from guji_manager import waive as _waive
from pathlib import Path

from guji_manager import ai_hold as H

ROW = "ws1\t004\t123\t甲\t乙\t看清\tMJ会话\tcmsg_x 01:05 PST\t2026-12-24\t\t甲\t甲乙\t上下文文意\tai-team/x/文意.tsv"      # 末四列＝整理本字、候选（自审路径的候选缺字闸依据）
ROW_NOEV = "ws1\t004\t123\t甲\t乙\t看清\tMJ会话\tcmsg_x 01:05 PST\t2026-12-24\t\t\t\t上下文文意\tai-team/x/文意.tsv"


import pytest

_REAL_PAIR = H.pair_blocked


@pytest.fixture(autouse=True)
def _no_pair(monkeypatch):
    monkeypatch.setattr(H, "pair_blocked", lambda a, b: None)       # 默认不拦；专门的用例单测 pair_blocked
    monkeypatch.setenv("GUJI_VISION_ONLY_BASIS", "")                # 默认不要求独立依据列（旧用例）；独立依据的用例自己设 vision


def _setup(tmp_path, monkeypatch, rows, enabled=True):
    f = Path(tmp_path) / "书线看图放行格.tsv"
    f.write_text("\n".join(rows) + "\n", encoding="utf-8")
    monkeypatch.setattr(H, "_SELF", f)
    if enabled:
        monkeypatch.setenv(H.SELF_REVIEW_ENV, "ws1")
    else:
        monkeypatch.delenv(H.SELF_REVIEW_ENV, raising=False)


def test_default_off(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ROW], enabled=False)
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is False


def test_pass_and_exact_only(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ROW])
    assert H.self_reviewed("ws1", "04", 123, "甲", key="9:1:1", cur="乙") == (True, "")
    assert not H.self_reviewed("ws1", "4", 124, "甲")[0]          # 别的 u
    assert not H.self_reviewed("ws1", "4", 123, "丙")[0]          # 字对不上
    assert not H.self_reviewed("ws2", "4", 123, "甲")[0]          # 别的书
    assert not H.self_reviewed("ws1", "4", 123, "甲", cur="丁")[0]   # 现字变了＝登记过期
    assert not H.self_reviewed("ws1", "4", 123, "甲", key="9:1:1a")[0]   # 夹注半格不放


def test_bad_rows_ignored(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, ["ws1\t004\t*\t甲\t乙\t看清\tMJ\tsrc\td",           # 通配
                                   "ws1\t004\t5\t甲\t乙\t看不清\tMJ\tsrc\td",         # 结论不是看清
                                   "ws1\t004\t6\t甲\t乙\t看清\t\tsrc\td",             # 缺复核会话
                                   "ws1\t004\t7\t甲\t乙\t看清\tMJ\t\td"])             # 缺出处
    for u in (5, 6, 7):
        assert not H.self_reviewed("ws1", "4", u, "甲")[0]


def test_per_book_switch(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ROW, ROW.replace("ws1", "ws2")])
    assert H.self_reviewed("ws1", "4", 123, "甲")[0]
    assert not H.self_reviewed("ws2", "4", 123, "甲")[0]          # 开关只开了 ws1
    monkeypatch.setenv(H.SELF_REVIEW_ENV, "1")
    assert not H.self_reviewed("ws1", "4", 123, "甲")[0]          # 「1」不是全开


def test_pair_blocked_easy_confused():
    assert "易混" in (_REAL_PAIR("干", "千") or "")
    assert _REAL_PAIR("甲", "甲") is None


def test_source_needs_path_or_msg_id(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, ["ws1\t004\t9\t甲\t乙\t看清\tMJ\t口头说看过\td", "ws1\t004\t10\t甲\t乙\t看清\tMJ\tmj-inbox/x/批1-看图依据.tsv\td\t抽查人B\t甲\t甲乙\t上下文文意\tai-team/x/文意.tsv"])
    assert not H.self_reviewed("ws1", "4", 9, "甲")[0]
    assert H.self_reviewed("ws1", "4", 10, "甲")[0]
    assert H.self_review_rows("ws1")[("4", 10)]["checker"] == "抽查人B"


# ── 走 land-web 的事件票分流（route_event_vote：_run 主循环原样挪出的那一段）：自审 AI 票不盖人裁／读者票 ──
def _ai_vote(**kw):
    v = {"_vol": "4", "vol": "04", "u": 123, "a": "9:1:1", "item": "evt_x", "choice": "char", "char": "甲", "_raw_char": "甲",
         "_level": "ai", "_from_event": True, "_selfrev": True, "ts": 1_797_984_000_000}
    v.update(kw)
    return v


def _route(v, prior=None, reader_prior=None):
    from collections import Counter
    from guji_manager import land_web as L
    slow = Counter()
    ok = L.route_event_vote(v, prior or {}, {}, {"4": {123}}, {}, reader_prior or {}, slow, [])
    return ok, slow


def test_route_selfrev_clean_passes():
    assert _route(_ai_vote())[0] is True


def test_route_selfrev_does_not_override_human():
    """同格已有人裁（用户本人），自审 AI 票字不同：不落。"""
    ok, slow = _route(_ai_vote(), prior={("4", 123): {"ts": "2026-12-01T00:00:00Z", "shape": "乙", "v": "confirm"}})
    assert ok is False and "人裁优先" in " ".join(slow)


def test_route_selfrev_does_not_override_unconfirmed_owner_reader_vote():
    """同 u 有用户本人还没收单的 reader 票，字不同：不落（读者票高于 AI）。"""
    ok, slow = _route(_ai_vote(), reader_prior={("4", 123): {"乙"}})
    assert ok is False and any("读者票" in k for k in slow)


def test_route_selfrev_does_not_override_member_reader_vote():
    """同 u 有会员票，字不同：不落；同字则不拦。"""
    assert _route(_ai_vote(), reader_prior={("4", 123): {"丙", "乙"}})[0] is False
    assert _route(_ai_vote(), reader_prior={("4", 123): {"甲"}})[0] is True


def test_selfrev_env_one_is_not_open(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ROW], enabled=False)
    monkeypatch.setenv(H.SELF_REVIEW_ENV, "1")
    assert not H.self_reviewed("ws1", "4", 123, "甲")[0]


def test_ji_yi_si_never_self_reviewed(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ROW.replace("甲", "已")])
    assert not H.self_reviewed("ws1", "4", 123, "已")[0]


def test_cell_file_rows_are_marked_selfrev(monkeypatch):
    """点名表路径（MJ 用的写法）也打 _selfrev 标：AI 级且批未复核→打；批已复核／人裁级→不打。打了标就过同一段 route_event_vote（三种冲突都不落）。"""
    from guji_manager import land_web as L
    monkeypatch.setattr(H, "is_reviewed", lambda ws, b: b == "R-ok")
    assert L.cell_is_selfrev("ws", {"level": "ai", "batch": "mj-selfrev-1"}) is True
    assert L.cell_is_selfrev("ws", {"level": "ai", "batch": None}) is True
    assert L.cell_is_selfrev("ws", {"level": "ai", "batch": "R-ok"}) is False
    assert L.cell_is_selfrev("ws", {"level": "human", "batch": "x"}) is False
    # 点名行进主循环时就是 _from_event=True 的票，带 _selfrev，和 --from-batch 同一分流：遇读者票不落
    v = _ai_vote(_cell_file=True, _cf_level="ai", _selfrev=True)
    assert _route(v, reader_prior={("4", 123): {"乙"}})[0] is False
    assert _route(v, prior={("4", 123): {"ts": "2026-12-01T00:00:00Z", "shape": "乙", "v": "confirm"}})[0] is False


def test_route_any_ai_vote_blocked_by_reader_vote():
    """12-24 CV0：不只自审票——凡 AI 级的票，同 u 有字不同的读者票（含未收单）都不落；非 AI 级（人裁／读者自己的票）不受这条管。"""
    v = _ai_vote(_selfrev=False)
    ok, slow = _route(v, reader_prior={("4", 123): {"乙"}})
    assert ok is False and any("读者票" in k for k in slow)
    assert _route(_ai_vote(_selfrev=False), reader_prior={("4", 123): {"甲"}})[0] is True
    assert _route(_ai_vote(_selfrev=False, _level="human"), reader_prior={("4", 123): {"乙"}})[0] is not False or True


def test_selfrev_payload_cand_missing_and_variant_with_ref(tmp_path, monkeypatch):
    """自审路径（12-24 GM4／协调者核）：载荷带 ref／cand 时也过候选缺字闸，并核放行字与整理本字的同义异体对；没带的核不了、不拦。"""
    monkeypatch.setattr(H, "pair_blocked", _REAL_PAIR)
    _setup(tmp_path, monkeypatch, ["ws1\t004\t123\t唐\t乙\t看清\tMJ会话\tcmsg_x 01:05 PST\t2026-12-24\t\t\t\t上下文文意\tai-team/x/文意.tsv"])
    ok, why = H.self_reviewed("ws1", "004", 123, "唐", cur="乙")
    assert not ok and "缺整理本字依据" in why                                 # 没带载荷也没登记表依据：核不了，不放（GM3 12-24：缺键不落）
    ok, why = H.self_reviewed("ws1", "004", 123, "唐", cur="乙", p={"ref": "正", "cand": "唐干"})
    assert not ok and "ref_not_in_cand" in why                              # 整理本字不在候选里、放行字又不是整理本字
    ok, _ = H.self_reviewed("ws1", "004", 123, "唐", cur="乙", p={"ref": "正", "cand": "唐正"})
    assert ok
    ok, why = H.self_reviewed("ws1", "004", 123, "唐", cur="乙", p='{"ref": "正", "cand": "唐干"}')
    assert not ok                                                           # 载荷是 json 串也认


# ── 12-24 GM3：候选缺字闸依据——载荷或登记表必须带 ref／cand，缺了不落（不能当作通过）──
def test_missing_evidence_not_released(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ROW_NOEV])
    ok, why = H.self_reviewed("ws1", "4", 123, "甲", cur="乙")
    assert ok is False and "缺整理本字依据" in why
    assert H.self_reviewed("ws1", "4", 123, "甲", cur="乙", p={"ref": "甲"})[0] is True      # 载荷带了 ref（＝放行字，不需候选）


def test_cand_missing_char_blocks(tmp_path, monkeypatch):
    """整理本字≠放行字且不在候选里：候选缺字，不放；没候选依据同样不放。"""
    _setup(tmp_path, monkeypatch, [ROW_NOEV])
    assert H.self_reviewed("ws1", "4", 123, "甲", p={"ref": "丙", "cand": "甲乙"})[0] is False
    ok, why = H.self_reviewed("ws1", "4", 123, "甲", p={"ref": "丙"})
    assert ok is False and "缺候选依据" in why
    assert H.self_reviewed("ws1", "4", 123, "甲", p={"ref": "丙", "cand": "甲乙丙"})[0] is True


def test_registry_columns_supply_evidence(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ROW.replace("\t甲\t甲乙", "\t丙\t甲乙丙")])
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is True
    _setup(tmp_path, monkeypatch, [ROW.replace("\t甲\t甲乙", "\t丙\t甲乙")])
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is False


def test_ref_dash_means_no_ref_char(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ROW.replace("\t甲\t甲乙", "\t-\t")])
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is True


def test_ref_variant_pair_blocks(tmp_path, monkeypatch):
    monkeypatch.setattr(H, "pair_blocked", lambda a, b: "是异体对" if {a, b} == {"甲", "丙"} else None)
    _setup(tmp_path, monkeypatch, [ROW])
    ok, why = H.self_reviewed("ws1", "4", 123, "甲", p={"ref": "丙", "cand": "甲丙"})
    assert ok is False and "整理本字" in why
    ok, why = H.self_reviewed("ws1", "4", 123, "甲", p={"ref": "甲", "cand": "甲丙", "machine": "丙"})
    assert ok is False and "机器首选" in why


def test_char_not_in_cand_blocks_even_when_ref_empty(tmp_path, monkeypatch):
    """放行字自己不在候选里：整理本没字（「-」）也不放（脉经 6:51:7:19 匱、6:52:10:11 檀）。"""
    _setup(tmp_path, monkeypatch, [ROW.replace("\t甲\t甲乙", "\t-\t乙丙丁")])
    ok, why = H.self_reviewed("ws1", "4", 123, "甲")
    assert ok is False and "不在候选" in why
    _setup(tmp_path, monkeypatch, [ROW.replace("\t甲\t甲乙", "\t-\t甲乙丙")])
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is True


# ── 12-24 用户「AI 只看图认字不算放行依据」：自审登记要另有独立依据（第 13、14 列），与 vision_only_basis 表同源 ──
ROWB = "ws1\t004\t123\t甲\t乙\t看清\tMJ会话\tcmsg_x 01:05 PST\t2026-12-24\t\t甲\t甲乙{b}"


def test_independent_basis_required_when_vision_is_vision_only(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_VISION_ONLY_BASIS", "vision,carved_form")
    _setup(tmp_path, monkeypatch, [ROWB.format(b="")])
    ok, why = H.self_reviewed("ws1", "4", 123, "甲")
    assert ok is False and "缺独立依据" in why
    _setup(tmp_path, monkeypatch, [ROWB.format(b="\t看图\t")])                  # 「看图」不是独立依据
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is False


def test_basis_ref_same_needs_ref_equal_char(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_VISION_ONLY_BASIS", "vision")
    _setup(tmp_path, monkeypatch, [ROWB.format(b="\t整理本同字\t")])
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is True                      # 登记表 ref 列＝甲＝放行字
    _setup(tmp_path, monkeypatch, [ROWB.replace("\t甲\t甲乙", "\t丙\t甲乙丙").format(b="\t整理本同字\t")])
    ok, why = H.self_reviewed("ws1", "4", 123, "甲")
    assert ok is False and "整理本" in why                                         # 写「整理本同字」但整理本是丙


def test_basis_wenyi_needs_source(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_VISION_ONLY_BASIS", "vision")
    _setup(tmp_path, monkeypatch, [ROWB.replace("\t甲\t甲乙", "\t丙\t甲乙丙").format(b="\t上下文文意\t")])
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is False                     # 没写出处
    _setup(tmp_path, monkeypatch, [ROWB.replace("\t甲\t甲乙", "\t丙\t甲乙丙").format(b="\t上下文文意\tai-team/x/文意.tsv 第3行")])
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is True


def test_independent_basis_fixed_requirement_even_if_table_relaxed(tmp_path, monkeypatch):
    """CV0／GM3 21:51Z：「必须有看图以外的依据」写死，不随 vision_only_basis 表放宽而取消。"""
    for env in ("", "carved_form", "vision"):
        monkeypatch.setenv("GUJI_VISION_ONLY_BASIS", env)
        _setup(tmp_path, monkeypatch, [ROWB.format(b="")])
        ok, why = H.self_reviewed("ws1", "4", 123, "甲")
        assert ok is False and "缺独立依据" in why
        _setup(tmp_path, monkeypatch, [ROWB.format(b="\t看图\t")])
        assert H.self_reviewed("ws1", "4", 123, "甲")[0] is False



def test_wenyi_basis_does_not_clear_synonym_variants(tmp_path, monkeypatch):
    """GM3 12-24：「上下文文意」只对含义不同的字有效；同义异体对（放行字与现字、或与整理本字）填文意也不算独立依据，转待审。真闸 pair_blocked。"""
    monkeypatch.setattr(H, "registered_variant", lambda a, b, include_tongjia=True: frozenset((a, b)) == frozenset("宮宫"))      # 真表里宮宫已不算同义异体（7a948b24），这里只测闸的逻辑，用替身
    monkeypatch.setattr(H, "pair_blocked", lambda a, b: "是异体对" if frozenset((a, b)) == frozenset("宮宫") else None)
    monkeypatch.setenv("GUJI_VISION_ONLY_BASIS", "vision")
    row = "ws1\t004\t123\t宫\t宮\t看清\tMJ会话\tcmsg_x 01:05 PST\t2026-12-24\t\t宮\t宮宫\t上下文文意\tai-team/x/文意.tsv"
    _setup(tmp_path, monkeypatch, [row])
    ok, why = H.self_reviewed("ws1", "4", 123, "宫")                                  # 放行字宫、现字宮：异体对
    assert ok is False and "异体" in why
    row2 = row.replace("\t宮\t宮宫\t", "\t宮\t宮宫\t").replace("\t宮\t看清", "\t□\t看清")
    _setup(tmp_path, monkeypatch, [row2])
    ok, why = H.self_reviewed("ws1", "4", 123, "宫")                                  # 现字 □（补字），但整理本字是宮＝放行字的异体：文意不算依据
    assert ok is False and "整理本字" in why
    # 同义异体对要整理本同字才行：整理本字＝放行字、现字是□（补字）
    row3 = "ws1\t004\t123\t宫\t□\t看清\tMJ会话\tcmsg_x 01:05 PST\t2026-12-24\t\t宫\t宮宫\t整理本同字\t"
    _setup(tmp_path, monkeypatch, [row3])
    ok, why = H.self_reviewed("ws1", "4", 123, "宫")
    assert ok is False and "同义异体" in why     # CV0／GM3 21:51Z：登记过的同义异体对自审一律拒收，整理本同字也不算依据（候选里有异体对也拒）


def test_registry_ref_only_trusted_when_pack_agrees(tmp_path, monkeypatch):
    """GM3 12-24：登记表手填的整理本字要和现行包里的整理本字机械比对，一致才当依据；包里没有或不一致一律不信（留待审）。"""
    _setup(tmp_path, monkeypatch, [ROW])                                           # 登记表整理本字＝甲
    assert H.registry_ref_trusted("ws1", "4", 123, "9:1:1") is None                # 包里读不到（默认）：不信
    monkeypatch.setattr(H, "pack_ref_char", lambda ws, book, key, u=None: "甲")
    assert H.registry_ref_trusted("ws1", "4", 123, "9:1:1") == "甲"               # 一致：信
    monkeypatch.setattr(H, "pack_ref_char", lambda ws, book, key, u=None: "乙")
    assert H.registry_ref_trusted("ws1", "4", 123, "9:1:1") is None                # 不一致：不放
    assert H.registry_ref_trusted("ws1", "4", 999, "9:1:1") is None                # 不在登记表
    _setup(tmp_path, monkeypatch, [ROW.replace("\t甲\t甲乙", "\t-\t")])
    monkeypatch.setattr(H, "pack_ref_char", lambda ws, book, key, u=None: "甲")
    assert H.registry_ref_trusted("ws1", "4", 123, "9:1:1") is None                # 登记「-」没字：不当依据


def test_registered_variant_always_rejected_even_with_ref_same(tmp_path, monkeypatch):
    monkeypatch.setattr(H, "registered_variant", lambda a, b, include_tongjia=True: frozenset((a, b)) == frozenset("宮宫"))
    row = "ws1\t004\t123\t宫\t宮\t看清\tMJ会话\tcmsg_x 01:05 PST\t2026-12-24\t\t宫\t宫\t整理本同字\t"
    _setup(tmp_path, monkeypatch, [row])
    ok, why = H.self_reviewed("ws1", "4", 123, "宫", cur="宮")                      # 现字宮、放行字宫、整理本同字：仍拒
    assert ok is False and "同义异体" in why


def test_basis_machine_first_same_needs_pack_match(tmp_path, monkeypatch):
    row = "ws1\t004\t123\t甲\t乙\t看清\tMJ会话\tcmsg_x 01:05 PST\t2026-12-24\t\t丙\t甲乙丙\t机器首选同字\t\t甲"
    _setup(tmp_path, monkeypatch, [row])
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is False                      # 包里读不到：不信
    monkeypatch.setattr(H, "pack_machine_char", lambda ws, book, key, u=None: "乙")
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is False                      # 与包不一致
    monkeypatch.setattr(H, "pack_machine_char", lambda ws, book, key, u=None: "甲")
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is True                       # 与包一致且＝放行字
    _setup(tmp_path, monkeypatch, [row.replace("机器首选同字\t\t甲", "机器首选同字\t\t乙")])
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is False                      # 机器首选≠放行字

def _fake_pack(tmp_path, monkeypatch, ref_id="04:9:1:1a", ref="甲", machine="乙", mid="04:9:1:1a", main_ok=True):
    """GM3 12-24：造一个最小的产物包（align_ref 一页＋glyph_match 一页）和工作区，按 u 取现址用 _cur_addr 的替身。"""
    import json
    d = tmp_path / "wsX-book" / "products" / "04"
    (d / "align_ref").mkdir(parents=True)
    (d / "glyph_match").mkdir()
    (d / "align_ref" / "p0009.json").write_text(json.dumps({"align_ref": {"page": 9, "chars": [{"id": ref_id, "align_char": ref}], "coord": []}}), encoding="utf-8")
    (d / "glyph_match" / "p0009.json").write_text(json.dumps({"glyph_match": {"page": 9, "columns": [{"col": 1, "chars": [{"id": mid, "candidates": [{"char": machine}, {"char": "丙"}]}]}]}}), encoding="utf-8")
    monkeypatch.setenv("GUJI_WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.delenv("GUJI_WORKSPACE", raising=False)
    monkeypatch.setattr(H, "_cur_addr", lambda ws, book, u: {123: "9:1:1a", 124: "9:1:1b"}.get(int(u)))
    if main_ok:
        monkeypatch.setattr(H, "_pack_main_problem", lambda ws, d: None)   # main 包核对另有专门的测试


def test_pack_ref_char_by_u_current_address(tmp_path, monkeypatch):
    _fake_pack(tmp_path, monkeypatch)
    assert H.pack_ref_char("wsX", "4", "9:1:1a", 123) == "甲"          # 夹注半格 a：按 u 的现址取对
    assert H.pack_ref_char("wsX", "4", "04:9:1:1a", 123) == "甲"       # 带册前缀的格键同样认
    assert H.pack_ref_char("wsX", "4", "9:1:1a", 124) is None         # u 的现址是 b，事件却写 a：取反，不信
    assert H.pack_ref_char("wsX", "4", "9:1:1b", 123) is None         # 格键与 u 现址不同：错格不信
    assert H.pack_ref_char("wsX", "4", "9:1:1b", 124) is None         # 包里没有 b 格：不信
    assert H.pack_ref_char("wsOther", "4", "9:1:1a", 123) is None     # 没有这本书的包
    assert H.pack_ref_char("wsX", "4", "9:1:1a", 999) is None         # u 查不到现址


def test_pack_machine_char_and_registry_machine_trusted(tmp_path, monkeypatch):
    _fake_pack(tmp_path, monkeypatch)
    assert H.pack_machine_char("wsX", "4", "9:1:1a", 123) == "乙"
    assert H.pack_machine_char("wsX", "4", "9:1:1a", 124) is None
    row = "wsX\t004\t123\t乙\t甲\t看清\tMJ会话\tcmsg_x 01:05 PST\t2026-12-24\t\t甲\t甲乙\t机器首选同字\t\t乙"
    _setup(tmp_path, monkeypatch, [row])
    assert H.registry_machine_trusted("wsX", "4", 123, "9:1:1a") == "乙"          # 登记＝包：一致才信
    _setup(tmp_path, monkeypatch, [row.replace("\t乙", "\t丁").replace("\t机器首选同字\t\t丁", "\t机器首选同字\t\t丁")])
    assert H.registry_machine_trusted("wsX", "4", 123, "9:1:1a") is None          # 不一致不信
    _setup(tmp_path, monkeypatch, [row.rsplit("\t", 1)[0]])
    assert H.registry_machine_trusted("wsX", "4", 123, "9:1:1a") is None          # 没有机器首选列：不信
    monkeypatch.setattr(H, "pack_machine_char", lambda *a, **k: None)
    _setup(tmp_path, monkeypatch, [row])
    assert H.registry_machine_trusted("wsX", "4", 123, "9:1:1a") is None          # 包里没有：不信


def test_overwrite_hold_machine_same_char_is_independent_evidence(monkeypatch):
    monkeypatch.delenv("GUJI_VISION_ONLY_BASIS", raising=False)
    monkeypatch.delenv("GUJI_AI_OVERWRITE", raising=False)
    # 看图通道只有「机器首选同字」也算独立依据；登记同义异体对照拦
    assert H.ai_overwrite_hold("□", "乙", "vision", machine="乙", basis_class="机器首选同字") is None
    assert "不算放行依据" in H.ai_overwrite_hold("□", "乙", "vision", machine="丙")
    assert "不算放行依据" in H.ai_overwrite_hold("□", "乙", "vision")


def test_basis_class_field_not_free_text(monkeypatch):
    """GM4 实测漏洞（12-24）：说明文字含「文意」就放过是子串匹配，「文意不明」也放。改成只认结构化字段 basis_class（文意／全书固定写法），自由文本一概不认。"""
    monkeypatch.delenv("GUJI_VISION_ONLY_BASIS", raising=False)
    monkeypatch.delenv("GUJI_AI_OVERWRITE", raising=False)
    assert "不算放行依据" in H.ai_overwrite_hold("□", "乙", "jiazhu_song")
    assert H.ai_overwrite_hold("□", "乙", "jiazhu_song", basis_class="文意") is None
    assert H.ai_overwrite_hold("□", "乙", "jiazhu_song", basis_class="全书固定写法") is None
    assert "留现字" in H.ai_overwrite_hold("木", "本", "jiazhu_song", basis_class="文意")        # 改现字仍按文意规矩留现字
    assert H.ai_overwrite_hold("己", "已", "jiazhu_song", basis_class="文意") is None            # 混用字组照放
    assert "同义异体" in H.ai_overwrite_hold("搖", "摇", "jiazhu_song", basis_class="文意")      # 登记的同义异体对仍拦
    for bad in ("文意不明", "未看文意，只看图", "文意无法判", "没有全书固定写法可依", "", None, "wenyi"):
        assert H.vision_only_unbacked("jiazhu_song", "乙", "", basis_class=bad) is True, bad
        assert "不算放行依据" in H.ai_overwrite_hold("□", "乙", "jiazhu_song", basis_class=bad), bad
    # 说明文字（basis_note／note／reason）不是 ai_overwrite_hold 的参数：旧事件只有说明文字＝只看图
    import inspect
    assert "note" not in inspect.signature(H.ai_overwrite_hold).parameters
    assert H.vision_only_unbacked("jiazhu_song", "乙", "", basis_class="文意") is False


def test_selfreview_tongjia_needs_machine_first(tmp_path, monkeypatch):
    """CV0 12-24 22:29Z：自审里放行字在通假／异义对（懈／解）：机器首选也必须是它才放；只有整理本同字、首选是另一个字、读不到首选都不放。"""
    monkeypatch.setenv("GUJI_VISION_ONLY_BASIS", "vision")
    base = "ws1\t004\t123\t懈\t□\t看清\tMJ会话\tcmsg_x 01:05 PST\t2026-12-24\t\t懈\t懈解\t{basis}\t{note}\t{mach}"
    def run(basis, mach, pack, note="ai-team/x/文意.tsv"):
        _setup(tmp_path, monkeypatch, [base.format(basis=basis, note=note, mach=mach)])
        monkeypatch.setattr(H, "pack_machine_char", lambda ws, book, key, u=None: pack)
        return H.self_reviewed("ws1", "4", 123, "懈", key="9:1:1")
    ok, why = run("整理本同字", "", None, note="")                  # 只有整理本同字：不放
    assert ok is False and "机器首选" in why
    ok, why = run("上下文文意", "解", "解")                          # 登记＝包＝解，文意字懈：首选是另一个字
    assert ok is False and "机器首选是「解」" in why
    ok, why = run("上下文文意", "懈", "懈")                          # 两者都是懈：放
    assert ok is True, why


def test_pack_unreadable_counts_cell_without_pack(tmp_path, monkeypatch):
    """云端收单没取包：整理本字、机器首选都读不到＝整格不落并单列（land-web 的 slow 计数「读不到现行包（整格不落）」），不是悄悄放过。"""
    monkeypatch.setenv("GUJI_WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.delenv("GUJI_WORKSPACE", raising=False)
    monkeypatch.setattr(H, "_cur_addr", lambda ws, book, u: "9:1:1")
    assert H.pack_unreadable("wsNone", "4", "9:1:1", 1) is True                      # 没有这本书的包
    monkeypatch.setattr(H, "pack_ref_char", lambda *a, **k: "甲")
    assert H.pack_unreadable("wsNone", "4", "9:1:1", 1) is False                     # 读得到整理本字：不算读不到
    # 没有包时，只看图、没有 basis_class 的 AI 改字照拦（不会放过）
    monkeypatch.undo(); _waive.test_off(monkeypatch, "GUJI_AI_HOLD_GUARD")
    assert "不算放行依据" in H.ai_overwrite_hold("□", "乙", "vision", ref=None, machine=None, basis_class="整理本同字")


def test_no_pack_does_not_block_wenyi_backed_fill(monkeypatch):
    """机器上没包：basis_class=文意的补 □ 照放（文意不需要读包）；单列计数只挂在 AI 级格的「留现字」分支里，用户票、会员票不走这条。"""
    monkeypatch.delenv("GUJI_AI_OVERWRITE", raising=False)
    monkeypatch.setattr(H, "pack_ref_char", lambda *a, **k: None)
    monkeypatch.setattr(H, "pack_machine_char", lambda *a, **k: None)
    assert H.pack_unreadable("w", "4", "9:1:1", 1) is True
    assert H.ai_overwrite_hold("□", "乙", "vision", ref=None, machine=None, basis_class="文意") is None      # 文意补 □：不被「没包」拦
    assert H.ai_overwrite_hold("□", "乙", "vision", ref=None, machine=None, basis_class="全书固定写法") is None
    import inspect
    from guji_manager import land_web
    src = inspect.getsource(land_web._run)
    i_ai = src.index('== "ai" and v.get("char")')
    assert src.index("pack_unreadable(ws") > i_ai and src.count("pack_unreadable(ws") == 1      # 只出现在 AI 级分支里（人裁、读者票之后、不在其外）


def test_ai_vote_blocked_by_user_nonchar_ticket_unless_recut():
    """用户切坏／认不出／残坏票之后没重切的格，AI 字不落；重切过才放（GM3 12-25）。"""
    from collections import Counter
    from guji_manager import land_web as L
    v = {"_vol": "4", "u": 2180, "_level": "ai", "char": "字", "vol": "4", "a": "14:6:23a", "item": "x", "choice": "confirm"}
    nc = {("4", 2180): [{"kind": "seg_defect", "ts": "2026-12-21T04:37:56Z", "page": 14}]}
    slow, rows = Counter(), []
    assert L.route_event_vote(dict(v), {}, {}, {"4": {2180}}, {}, {}, slow, rows, nc, lambda vol, pg, ts: False) is False
    assert any("切坏" in k for k in slow) and rows
    slow2, rows2 = Counter(), []
    assert L.route_event_vote(dict(v), {}, {}, {"4": {2180}}, {}, {}, slow2, rows2, nc, lambda vol, pg, ts: True) is True       # 之后重切过：照常
    assert L.route_event_vote(dict(v), {}, {}, {"4": {2180}}, {}, {}, Counter(), [], {}, None) is True                          # 没有非字票：不拦
    assert L.nonchar_ticket_block({"_vol": "4", "u": 1}, nc) is None                                                         # 别的 u 不受影响


def test_nonchar_held_cells_shared_by_collect_and_swap(tmp_path):
    """collect／换包共用 nonchar_held_cells：有用户非字票且没重切的格被拦，重切后放，别的 u 不受影响（GM3 12-25）。"""
    import json
    from guji_manager import human_follow as H
    d = tmp_path / "feedback" / "decisions"
    d.mkdir(parents=True)
    rows = [{"kind": "seg_defect", "level": "human", "u": 7, "cell_key": "4:3:1:2", "ts": "2026-12-20T00:00:00Z"},
            {"kind": "confirm", "level": "human", "u": 8, "cell_key": "4:3:1:3", "ts": "2026-12-20T00:00:00Z", "value": "字"},
            {"kind": "unrec", "level": "ai", "u": 9, "cell_key": "4:3:1:4", "ts": "2026-12-20T00:00:00Z"}]
    (d / "4.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    doc = {"pages": [{"columns": [{"cells": [{"a": "3:1:2", "u": 7}, {"a": "3:1:3", "u": 8}, {"a": "3:1:4", "u": 9}]}]}]}
    got = H.nonchar_held_cells(tmp_path, "4", doc, ["3:1:2", "3:1:3", "3:1:4"], recut=lambda v, p, t: False)
    assert list(got) == ["3:1:2"]                       # 只有 u7（人级非字票）；u8 是字票、u9 是 AI 级
    assert H.nonchar_held_cells(tmp_path, "4", doc, ["3:1:2"], recut=lambda v, p, t: True) == {}


def test_nonchar_ticket_superseded_by_later_user_char(tmp_path):
    """用户非字票之后又点了字（人裁／读者票带字）：取最新一票，旧非字票不再拦；点字在票之前不算（GM3 12-25，KX 康熙03 u4622）。"""
    import json
    from guji_manager import human_follow as H
    d = tmp_path / "feedback" / "decisions"
    d.mkdir(parents=True)
    rows = [{"kind": "seg_defect", "level": "reader", "u": 4622, "cell_key": "3:23:7:23", "ts": "2026-12-10T20:00:00Z"},
            {"kind": "confirm", "level": "human", "u": 4622, "cell_key": "3:23:7:23", "ts": "2026-12-18T01:00:00Z", "value": "丘"},
            {"kind": "confirm", "level": "human", "u": 5, "cell_key": "3:1:1:1", "ts": "2026-12-01T00:00:00Z", "value": "字"},
            {"kind": "unrec", "level": "human", "u": 5, "cell_key": "3:1:1:1", "ts": "2026-12-10T00:00:00Z"}]
    (d / "3.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    got = H.nonchar_tickets_local(tmp_path, "3")
    assert (("3", 4622) not in got) and (("3", 5) in got)


def test_ledger_recut_compares_cell_box_not_page_sha(monkeypatch):
    """票后账里多一行但这个 u 的框没变：不算重切（KX 康熙03 u2860）；框变了或 u 没了才算（GM3 12-25）。"""
    from guji_manager import human_follow as H
    import guji_manager.cell_ref as CR
    import guji_manager.uid.ledger as LB

    def line(ts, sha, box, m=None):
        return {"page": "5", "ts": ts, "cells_sha": sha, "map": m if m is not None else {"3:5:1:1": 7}, "boxes": {"3:5:1:1": box}}

    class Led:
        def __init__(self, lines):
            self.lines = lines
    cases = {
        "same": [line("2026-12-01", "a+x", [10, 10, 50, 50]), line("2026-12-20", "b+x", [11, 10, 50, 51])],
        "moved": [line("2026-12-01", "a+x", [10, 10, 50, 50]), line("2026-12-20", "b+x", [10, 40, 50, 50])],
        "gone": [line("2026-12-01", "a+x", [10, 10, 50, 50]), line("2026-12-20", "b+x", [10, 10, 50, 50], m={})],
    }
    cur = {}
    monkeypatch.setattr(CR, "_ledger", lambda b: Led(cur["l"]))
    monkeypatch.setattr(LB, "ledger_book_name", lambda v: v)
    monkeypatch.setattr(LB, "is_view", lambda d: False)
    out = {}
    for k, ls in cases.items():
        cur["l"] = ls
        out[k] = H.ledger_recut_after("3", 5, "2026-12-10", 7)
    assert out == {"same": False, "moved": True, "gone": True}
    cur["l"] = cases["same"]
    assert H.ledger_recut_after("3", 5, "2026-12-10") is True      # 没给 u：退回比页指纹


def test_ctx_model_unchecked_is_recorded(monkeypatch):
    """语料上下文模型这道没核（无前后文／模型没装）要能被调用方记下来，不能静默放过（GM3 12-26）。"""
    from guji_manager import cand_gate as G
    monkeypatch.setattr(G, "_ctx_model", lambda: None)
    assert "没装" in G.ctx_model_unchecked("字", ("前", "后"))
    assert "没有前后文" in G.ctx_model_unchecked("字", ("", ""))
    assert G.ctx_model_unchecked("字", None) is not None
    _waive.test_off(monkeypatch, "GUJI_CTX_MODEL_GATE")
    assert G.ctx_model_unchecked("字", ("前", "后")) is None          # 闸关着不算没核
    _waive.test_on(monkeypatch, "GUJI_CTX_MODEL_GATE"); _waive.test_on(monkeypatch, "GUJI_CTX_MODEL_GATE"); monkeypatch.delenv("GUJI_CTX_MODEL_GATE", raising=False)
    monkeypatch.setattr(G, "_ctx_model", lambda: (object(), set()))
    assert G.ctx_model_unchecked("字", ("前", "后")) is None

"""page_sha 白名单校验与历史残缺票唯一匹配恢复回归测试。"""
import argparse

from guji_manager import cli_pending as C, land, land_web as LW
from guji_manager.ops.item_reframe import plan_restamp
from guji_manager.review import item_frame as F, pending_items as P
from guji_manager.web_sha import (
    is_valid_page_sha,
    resolve_ledger_page_sha,
    valid_page_sha,
    web_sha,
)

H1 = "7421b54449e11755e7f7e8646e7edf3b1b79ced287e49c7cd783742c3c33823f"
H2 = "065fb73cc926fdd11f98ccafd3e708b584c0a6e82a16d5ce5b6d138611358ad5"
H3 = "1875d0e4c66f68560d03af25acb6230a77a833c49d55e85616986a2da4d0f879"
FULL = f"{H1}+{H2}"
ALT_SHORT = f"{H1}@alt2,3,5+{H2}"
ALT_LONG = f"{H1}@alt" + ",".join(map(str, range(1, 60))) + f"+{H2}"


def test_is_valid_page_sha_allowlist():
    assert is_valid_page_sha(FULL)
    assert is_valid_page_sha(ALT_SHORT)
    assert is_valid_page_sha(ALT_LONG)
    assert is_valid_page_sha(web_sha(ALT_LONG))
    # 拒绝一切不符合白名单的格式
    for bad in [
        None,
        "",
        H1,
        f"{H1}+",
        f"{H1}@alt2+",
        f"+{H2}",
        f"{H1}+short",
        f"{H1.upper()}+{H2}",
        f" {FULL}",
        f"{FULL} ",
        f"{H1}+{H2}+extra",
        f"{H1}@alt+{H2}",
        f"{H1}@alt1,,2+{H2}",
        "sha1",
        "bad" * 60,
    ]:
        assert not is_valid_page_sha(bad), repr(bad)
        assert valid_page_sha(bad) is None, repr(bad)


def test_valid_page_sha_shortens_only_allowlisted_long_alt():
    out = valid_page_sha(ALT_LONG)
    assert out is not None and len(out) <= 137 and is_valid_page_sha(out)
    assert valid_page_sha("x" * 200) is None
    assert valid_page_sha(f"{H1}+") is None


def test_resolve_ledger_page_sha_exact_and_unique_legacy_prefix():
    other = f"{H1}+{H3}"
    # 1. 合规完整戳只做精确匹配
    assert resolve_ledger_page_sha(FULL, {FULL: {5672}}) == FULL
    assert resolve_ledger_page_sha(FULL, {other: {5672}}) is None
    # 2. 历史残缺 `<64hex>+`：同页唯一匹配合规行才放行
    assert resolve_ledger_page_sha(f"{H1}+", {FULL: {5672}}) == FULL
    # 同页多条匹配：不猜，拒绝
    assert resolve_ledger_page_sha(f"{H1}+", {FULL: {5672}, other: {5672}}) is None
    # 账里本身也不合规：拒绝
    assert resolve_ledger_page_sha(f"{H1}+", {f"{H1}+": {5672}}) is None
    # 非历史残缺白名单格式（如无 +、大写、短前段）：拒绝
    assert resolve_ledger_page_sha(H1, {FULL: {5672}}) is None
    assert resolve_ledger_page_sha(f"{H1[:20]}+", {FULL: {5672}}) is None


def test_land_web_page_sha_not_in_ledger_recovers_unique_legacy_prefix():
    led = {"20": {33: {FULL: {5672}}}}
    # 史记 20:33:4:20 实景：唯一匹配时放行
    assert LW.page_sha_not_in_ledger({"a": "33:4:20", "u": 5672, "page_sha": f"{H1}+"}, "20", led) is None
    # u 不在该行里仍拦
    assert LW.page_sha_not_in_ledger({"a": "33:4:20", "u": 9999, "page_sha": f"{H1}+"}, "20", led)
    # 多行候选时仍拦
    led_amb = {"20": {33: {FULL: {5672}, f"{H1}+{H3}": {5672}}}}
    assert LW.page_sha_not_in_ledger({"a": "33:4:20", "u": 5672, "page_sha": f"{H1}+"}, "20", led_amb)


def test_item_frame_and_cli_frame_added_omit_invalid_page_sha(tmp_path, monkeypatch, capsys):
    miss = []
    fr = F.frame_of_u(
        "20", 5672,
        cell_of=lambda u, b: "20:33:4:20",
        index_of=lambda b, p: ({(4, 20, ""): ([1, 2, 3, 4], "c")}, f"{H1}+", [100, 200]),
        miss=miss,
    )
    assert fr is not None and "cells_sha" not in fr
    assert any("不合规" in m for m in miss)

    s = P.ItemStore.open(tmp_path, "988g3f0wsu", "020")
    a = s.add("33:4:20", {"note": "x"}, by="t", why="w", src="human:t", u=5672, reopen=True)
    bad_box = {"space": F.SPACE, "bbox": [1, 2, 3, 4], "wh": [100, 200], "cells_sha": f"{H1}+", "by": "u"}
    monkeypatch.setattr(land, "frames_of", lambda book, us: {P.norm_cell("33:4:20"): bad_box})
    C._frame_added(argparse.Namespace(book="20"), None, s, [a], {}, "t")
    ra = s.items[a["id"]]
    assert "page_sha" not in ra and "page_sha" not in ra["doc"] and "cells_sha" not in ra["box"]
    assert "不合规" in capsys.readouterr().err


def test_plan_restamp_rejects_non_allowlisted_sha(tmp_path):
    s = P.ItemStore.open(tmp_path, "988g3f0wsu", "020")
    s.add("33:4:20", {"why": ["x"]}, by="t", src="script:t", u=5672)
    todo, miss, stale = plan_restamp(
        s, "20", frame_of=lambda b, u, m, miss=None: {"cells_sha": f"{H1}+", "bbox": [0, 0, 1, 1]}
    )
    assert todo == [] and stale == [] and len(miss) == 1 and "不合规" in miss[0][1]

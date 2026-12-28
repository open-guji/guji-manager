import json
from pathlib import Path

import pytest

from guji_manager import text_pack_gate as G


def _pack(root: Path, pages: dict[int, list[tuple[int, int]]], vol="1", salt=""):
    d = root / vol / "cell_shrink"
    d.mkdir(parents=True)
    for p, cells in pages.items():
        cols: dict[int, list] = {}
        for c, s in cells:
            cols.setdefault(c, []).append({"id": f"{vol}:{p}:{c}:{s}"})
        (d / f"p{p:04d}.json").write_text(json.dumps({"char_index": {"page": p, "columns": [{"col": c, "chars": x} for c, x in cols.items()], "salt": salt}}))
    return root / vol


def _char(pages: dict[int, list[tuple[int, int]]]):
    return {"pages": [{"columns": [{"cells": [{"a": f"{p}:{c}:{s}"} for c, s in cells]}]} for p, cells in pages.items()]}


def _grid(n_pages=10, n_cols=4, n_rows=5, shift_from=None):
    out = {}
    for p in range(1, n_pages + 1):
        out[p] = [(c, r + (1 if shift_from and p >= shift_from else 0)) for c in range(1, n_cols + 1) for r in range(1, n_rows + 1)]
    return out









def test_pack_cut_sha_is_content_not_label(tmp_path):
    a = G.pack_cut_sha(_pack(tmp_path / "x", _grid()))
    b = G.pack_cut_sha(_pack(tmp_path / "y", _grid()))
    c = G.pack_cut_sha(_pack(tmp_path / "z", _grid(), salt="2"))
    assert a == b and a != c



def test_gate_want_clears_only_when_not_aligned_and_keeps_cards(monkeypatch, tmp_path):
    want = {"1:1:1": ("甲", "src"), "1:1:2": ("乙", "src")}
    notes: list = []
    monkeypatch.setattr(G, "skip_reason", lambda *a, **k: "书文与现行 main 包对不上：x")
    assert G.gate_want("ws", "1", tmp_path, want, notes) == {} and "晚落" in notes[0] and len(want) == 2    # 原 want 不被改（卡不丢）
    notes.clear()
    monkeypatch.setattr(G, "skip_reason", lambda *a, **k: None)           # 对上了：下一趟照常落
    assert G.gate_want("ws", "1", tmp_path, want, notes) is want and not notes
    assert G.gate_want("ws", "1", tmp_path, {}, notes) == {}


def _txt(grid, u_of=lambda p, c, r: p * 1000 + c * 10 + r):
    return {"pages": [{"columns": [{"cells": [{"a": f"{p}:{c}:{r}", "u": u_of(p, c, r)} for c, r in cells]}]} for p, cells in grid.items()]}


def _led(grid, u_of=lambda p, c, r: p * 1000 + c * 10 + r):
    return {f"{p}:{c}:{r}": u_of(p, c, r) for p, cells in grid.items() for c, r in cells}


def _j(tmp_path, pack_grid, char, ledger):
    pk = G.pack_layout(_pack(tmp_path, pack_grid))
    return G.judge(pk, G.text_layout(char), G.text_u(char), ledger)


def test_same_layout_same_u_aligned(tmp_path):
    v = _j(tmp_path, _grid(), _txt(_grid()), _led(_grid()))
    assert v["state"] == "aligned" and v["basis"] == "layout+u"


def test_same_address_but_different_u_is_mismatch(tmp_path):
    """同一格号上换了图上另一个字：位置表看不出来，u 看得出（协调者要求的测试）。"""
    other = lambda p, c, r: p * 1000 + c * 10 + r + 500000        # noqa: E731 —— 书文里同一格号挂的是别的 u
    v = _j(tmp_path, _grid(), _txt(_grid(), other), _led(_grid()))
    assert v["state"] == "mismatch" and "u" in v["why"]


def test_few_u_differences_tolerated(tmp_path):
    led = _led(_grid())
    led["3:1:1"] += 1
    assert _j(tmp_path, _grid(), _txt(_grid()), led)["state"] == "aligned"


def test_layout_shift_mismatch_even_when_u_agree(tmp_path):
    g = _grid(shift_from=3)
    v = _j(tmp_path, _grid(), _txt(g), _led(_grid()))
    assert v["state"] == "mismatch"


def test_no_ledger_or_no_u_only_layout_and_says_so(tmp_path):
    pk0 = G.pack_layout(_pack(tmp_path / "n", _grid()))
    v = G.judge(pk0, G.text_layout(_txt(_grid())), G.text_u(_txt(_grid())), None, strict_u=False)      # 只读干跑：继续，但结果里写明 u 未检
    assert v["state"] == "aligned" and v["basis"] == "layout" and "u 未检" in v["why"]
    vs = G.judge(pk0, G.text_layout(_txt(_grid())), G.text_u(_txt(_grid())), None)                    # 真跑（缺省 strict）：账读不到按「u 未检」停
    assert vs["state"] == "unchecked" and vs["why"].startswith("u 未检")
    c = _char(_grid())          # 书文格没带 u
    v2 = _j(tmp_path / "z", _grid(), c, _led(_grid()))
    assert v2["state"] == "aligned" and "没带 u" in v2["why"]


def test_unreadable_is_unchecked_never_aligned(tmp_path):
    pk = G.pack_layout(_pack(tmp_path, _grid()))
    assert G.judge(pk, None)["state"] == "unchecked"
    assert G.judge({}, G.text_layout(_char(_grid())))["state"] == "unchecked"
    assert G.judge(None, G.text_layout(_char(_grid())))["state"] == "unchecked"


def test_pages_only_on_one_side_do_not_count(tmp_path):
    part = {p: c for p, c in _grid().items() if p <= 5}
    assert _j(tmp_path / "a", part, _txt(_grid()), _led(_grid()))["state"] == "aligned"
    assert _j(tmp_path / "b", _grid(), _txt(part), _led(_grid()))["state"] == "aligned"      # 只有包里有的页／格不计入（只报个数）


def test_cut_stamp_difference_is_only_a_note_not_the_criterion(monkeypatch, tmp_path):
    lay = G.pack_layout(_pack(tmp_path, _grid()))
    monkeypatch.setattr(G, "main_pack_info", lambda ws, vol, wsdir=None, label=None: {"label": "L", "cut_sha": "bb", "layout": lay})
    vdir = tmp_path / "bt"
    (vdir / "lineage" / "packs").mkdir(parents=True)
    (vdir / "lineage" / "packs" / "1.jsonl").write_text(json.dumps({"cut_sha": "aa", "basis": "换包时记录"}) + "\n")
    data = tmp_path / "data"
    (data / "feedback" / "uid").mkdir(parents=True)
    monkeypatch.setattr(G, "read_ledger_u", lambda d, v: _led(_grid()))
    v = G.verdict("ws", "1", vdir, char_doc=_txt(_grid()), datadir=data)
    assert v["state"] == "aligned" and "参考" in v["why"]                 # 切分指纹不同、格号和 u 一致：不影响收单对账，判一致
    assert "未检" in G.skip_reason("ws", "1", vdir, char_doc=None, datadir=data)       # 读不到书文


def test_read_text_char_falls_back_to_git_for_sparse_checkout(tmp_path):
    import subprocess
    r = tmp_path / "bt"
    d = r / "Book" / "x" / "default"
    d.mkdir(parents=True)
    (d / "1.char.json").write_text(json.dumps(_char(_grid())))
    g = lambda *a: subprocess.run(["git", "-C", str(r), *a], check=True, capture_output=True)    # noqa: E731
    g("init", "-q"); g("add", "."); g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
    (d / "1.char.json").unlink()                                   # 稀疏检出：工作区没有这册，git 里有
    assert G.read_text_char(d, "1") is not None
    assert G.read_text_char(d, "9") is None


def test_u_mismatch_cells_and_gate_cells_skip_per_cell(monkeypatch, tmp_path):
    """整册放行（<2%）时，u 对不上的几格也不能照落：逐格跳过，其余照落，原 want 不改（脉经 4 的 12 格）。"""
    led = _led(_grid())
    led["3:1:1"] += 7                                   # 这一格书文 u 与账不同
    monkeypatch.setattr(G, "read_ledger_u", lambda d, v: led)
    lay = G.pack_layout(_pack(tmp_path / "pk", _grid()))
    monkeypatch.setattr(G, "main_pack_info", lambda ws, vol, wsdir=None, label=None: {"label": "L", "cut_sha": "x", "layout": lay})
    char = _txt(_grid())
    assert G.cell_holds("ws", "1", tmp_path, datadir=tmp_path, char_doc=char) == {"3:1:1"}
    want = {"3:1:1": ("甲", "s"), "3:1:2": ("乙", "s"), "46:3:1:1": ("丙", "s")}      # 收单的键可能带册前缀
    notes: list = []
    out = G.gate_cells("ws", "1", tmp_path, tmp_path, want, notes, char_doc=char)
    assert set(out) == {"3:1:2"} and len(want) == 3 and "逐格不落" in notes[0]
    monkeypatch.setattr(G, "read_ledger_u", lambda d, v: None)                       # 账读不到：整册层面另有判定，这里不乱跳
    assert G.gate_cells("ws", "1", tmp_path, tmp_path, want, [], char_doc=char) is want


def test_pack_only_cells_are_not_mismatch_but_middle_ones_are_listed(tmp_path):
    """包比书文多出列首／列末的空格、标点格：不算对不上；多在列中间的单列出来看（可能是真错位）。"""
    g = _grid()
    text = {p: [(c, r) for c, r in cells if r not in (1, 5)] for p, cells in g.items()}       # 书文省掉每列首末格
    r = G.compare_layout(G.pack_layout(_pack(tmp_path, g)), G.text_layout(_char(text)))
    assert r["verdict"] == "aligned" and r["pack_only"] == 10 * 4 * 2 and r["pack_only_mid"] == 0
    text2 = {p: [(c, r_) for c, r_ in cells if r_ != 3] for p, cells in g.items()}              # 省掉列中间的格
    r2 = G.compare_layout(G.pack_layout(_pack(tmp_path / "m", g)), G.text_layout(_char(text2)))
    assert r2["pack_only_mid"] == 10 * 4 and r2["pack_only_mid_sample"]


def test_text_cells_missing_in_pack_are_mismatch_and_held_per_cell(monkeypatch, tmp_path):
    """MJ 的反例：新包把两个字并成一格，书文的第二格在包里没有——整册差得少时也要逐格停（并掉的两个 u 都不落）。"""
    g = _grid()
    pack = {p: [x for x in cells if not (p == 4 and x == (2, 3))] for p, cells in g.items()}      # 包里 4:2:3 没有（并进了邻格）
    lay = G.pack_layout(_pack(tmp_path, pack))
    monkeypatch.setattr(G, "main_pack_info", lambda ws, vol, wsdir=None, label=None: {"label": "L", "cut_sha": "x", "layout": lay})
    monkeypatch.setattr(G, "read_ledger_u", lambda d, v: _led(g))
    char = _txt(g)
    assert G.judge(lay, G.text_layout(char), G.text_u(char), _led(g))["state"] == "aligned"      # 整册只差 1 格，低于 2%
    assert G.cell_holds("ws", "1", tmp_path, datadir=tmp_path, char_doc=char) == {f"4:2:{r}" for r in range(1, 6)}   # 书文这一列有包里没有的格＝并格：并格处往后整体错位，整列不落（含并掉的两个 u）
    out = G.gate_cells("ws", "1", tmp_path, tmp_path, {"4:2:3": ("甲", "s"), "4:2:2": ("乙", "s"), "4:3:1": ("丙", "s")}, [], char_doc=char)
    assert set(out) == {"4:3:1"}                                                 # 别的列照落


def test_table_cells_and_prefixed_addresses_are_parsed_not_misread():
    """史記 13 的表格格（页:1010101:1）不是普通列号，带册段／id 前缀的格号取最后三段（GM4 干跑：被读成百来个假格）。"""
    assert G.parse_addr("4:1010101:1") == (4, 1010101, 1)
    assert G.parse_addr("13:5:2:7a") == (5, 2, 7) and G.parse_addr("vol11:5:2:7") == (5, 2, 7) and G.parse_addr("x") is None
    char = {"pages": [{"columns": [{"cells": [{"a": "4:1010101:1"}, {"a": "4:3:2"}]}]}]}
    assert G.text_layout(char) == {4: {(3, 2)}} and G.table_cell_count(char) == 1


HDR = "书\tws\t册\t粒度\t键\t状态\t原因\t解除条件\t来源\t登记时间\t登记方\t类型\t机制\t覆盖对象\t批准出处\t负责人\t到期\t到期后\t核实\n"


def _reg(tmp_path, rows):
    f = tmp_path / "reg.tsv"
    f.write_text(HDR + "".join("\t".join(r) + "\n" for r in rows), encoding="utf-8")
    return f


def _row(ws, vol, state="暂停", exp="2099-01-01"):
    return ["脉经", ws, vol, "机制", "CH-1", state, "main 退不退待 CV0／MJ 定", "有结论后撤行", "t", "2026-12-28", "GM4", "停落", "collect_hold", "收单落字和对账", "协调者", "GM4", exp, "续停并报警", ""]


def test_registry_hold_matches_ws_and_vol_and_never_releases_on_expiry(tmp_path):
    f = _reg(tmp_path, [_row("99k3i35yww", "1,2,03")])
    assert "main 退不退" in G.registry_hold("99k3i35yww", "3", f)               # 03 = 3
    assert G.registry_hold("99k3i35yww", "002", f) and G.registry_hold("99k3i35yww", "1", f)
    assert G.registry_hold("99k3i35yww", "4", f) is None and G.registry_hold("other", "1", f) is None
    old = _reg(tmp_path / "o" if (tmp_path / "o").mkdir() is None else tmp_path, [_row("99k3i35yww", "*", exp="2020-01-01")])
    assert "已过期，续停并报警" in G.registry_hold("99k3i35yww", "5", old)         # 到期不自动放开


def test_registry_unreadable_holds_as_unchecked(tmp_path):
    assert "未检" in G.registry_hold("w", "1", tmp_path / "不存在.tsv")


def test_skip_reason_registry_hold_wins_even_if_aligned(monkeypatch, tmp_path):
    monkeypatch.setattr(G, "registry_hold", lambda ws, vol, *a, **k: "登记停收（CH-1）：x")
    lay = G.pack_layout(_pack(tmp_path, _grid()))
    monkeypatch.setattr(G, "main_pack_info", lambda ws, vol, wsdir=None, label=None: {"label": "L", "cut_sha": "x", "layout": lay})
    monkeypatch.setattr(G, "read_ledger_u", lambda d, v: _led(_grid()))
    assert "登记停收" in G.skip_reason("ws", "1", tmp_path, char_doc=_txt(_grid()), datadir=tmp_path)


def test_hold_days_from_main_pointer_then_ticket_then_unknown(monkeypatch):
    import datetime as dt
    from guji_manager.datastore import packs as PK
    now = dt.datetime(2026, 12, 28, tzinfo=dt.timezone.utc)
    monkeypatch.setattr(PK, "main_pointer", lambda v, src=None, ws=None: ("20261218T000000Z", "x"))
    assert G.hold_days("ws", "3", [], now=now) == 10
    monkeypatch.setattr(PK, "main_pointer", lambda v, src=None, ws=None: None)
    assert G.hold_days("ws", "3", ["2026-12-20T00:00:00Z", "2026-12-25T00:00:00Z"], now=now) == 8
    assert G.hold_days("ws", "3", [], now=now) is None
    assert "天数不明" in G._long_note(None) and "超过 7 天" in G._long_note(9)


def test_registry_probe_empty_or_unreadable_warns_and_holds(tmp_path, capsys):
    """登记表行数为 0 或读不出：本轮告警，登记停法按未检停（不当「没有登记」放过）；有行则正常；停册／读失败指标会推。"""
    from guji_manager import account_registry as R
    empty = tmp_path / "空.tsv"
    empty.write_text("", encoding="utf-8")
    pr = G.registry_probe(empty, force=True)
    assert not pr["ok"] and pr["rows"] == 0
    assert "账校准登记表" in capsys.readouterr().err
    why = G.registry_hold("w", "1", empty)
    assert why and "未检" in why
    miss = G.registry_probe(tmp_path / "不存在.tsv", force=True)
    assert not miss["ok"]
    assert G.REG_STATS["read_fail"] >= 1


def test_gate_want_emits_hold_metrics(monkeypatch, tmp_path):
    from guji_manager.review import reopen_metrics as RM
    got = []
    monkeypatch.setenv("HOME", str(tmp_path))
    RM._LAST.clear()
    RM.set_sink(lambda r: got.append(r))
    try:
        monkeypatch.setattr(G, "skip_reason", lambda *a, **k: "对不上")
        monkeypatch.setattr(G, "hold_days", lambda *a, **k: 1)
        assert G.gate_want("wsx", "3", tmp_path, {"1:1:1": ("甲",)}, []) == {}
    finally:
        RM.set_sink(None)
    keys = {r[3]: r[5] for r in got}
    assert keys["collect_hold"] == 1 and "registry_read_fail" in keys

    n = len(got)                                     # 值没变、24 小时内不重写（别顶高写库量）
    RM._LAST.update({k: v for k, v in RM._LAST.items()})
    RM.set_sink(lambda r: got.append(r))
    try:
        G.gate_want("wsx", "3", tmp_path, {"1:1:1": ("甲",)}, [])
    finally:
        RM.set_sink(None)
    assert len(got) == n

"""`guji ctx-ruling write`（按格号＋字写终审文意裁定，原 ZM 会话脚本，A31 11-21）。"""
import json
from types import SimpleNamespace as NS

from guji_manager import ctx_ruling as CR
from guji_manager import ruling_hits as RH
from guji_manager._cv import RulingStore


def _pkg(root):
    ch = lambda i, c, adm: {"id": f"001:1:1:{i}", "slot": i, "sub": None, "char": c, "admit": adm}  # noqa: E731
    d = root / "001"
    (d / "seed_admit").mkdir(parents=True)
    (d / "seed_admit" / "p0001.json").write_text(json.dumps({"seed_admit": {"page": 1, "columns": [
        {"col": 1, "chars": [ch(1, "甲", True), ch(2, "日", False), ch(3, "丙", True), ch(4, "大", False)]}]}},
        ensure_ascii=False), encoding="utf-8")
    (d / "align_ref").mkdir()
    (d / "align_ref" / "p0001.json").write_text(json.dumps({"align_ref": {"anchored": True, "chars": [
        {"id": "001:1:1:2", "align_char": "曰"}, {"id": "001:1:1:4", "align_char": "犬"}]}}, ensure_ascii=False), encoding="utf-8")


def test_write_by_cell(tmp_path, capsys):
    _pkg(tmp_path / "p")
    cells = tmp_path / "c.tsv"
    cells.write_text("格号\t字\t把握\t依据\n001:1:1:2\t曰\t\t文意\n001:1:1:4\t大\thigh\n001:9:9:9\t乙\n", encoding="utf-8")
    a = NS(workspace=None, cells=str(cells), products=str(tmp_path / "p"), batch="bycell", subclass="P", model="claude-sonnet-5-5",
           ruling_dir=str(tmp_path / "fb" / "rulings"), fetch=False, label=None, jobs=1, dry_run=False)
    assert CR.cmd(a) == 0
    err = capsys.readouterr().err
    assert "越过整理本（犬→大）" in err and "001:9:9:9 取不到窗口" in err
    st = RulingStore(tmp_path / "fb")
    v = st.get("O", "ctx-m1", "甲", "丙犬")          # 001:1:1:2 的 5c 窗口：右邻 4 未放行用整理本字
    assert v and v["char"] == "曰" and v["admit_ok"] and v["subclass"] == "P" and v["ref"] == "曰"
    rows = RH.check_vis(tmp_path / "p", "001", st, RH.VIS_SUBS | {"P"})
    assert not [r for r in rows if r["cell"] == "001:1:1:2" and "窗口变了" in r["原因"]]


def test_bad_rows(tmp_path):
    import pytest
    f = tmp_path / "c.tsv"
    f.write_text("001:1:1:2\t曰\tsure\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        CR.read_cells(f)


def test_command_registered():
    from guji_manager.commands import COMMANDS
    assert "ctx-ruling" in COMMANDS


def test_rejected_version_reports_clearly(tmp_path, capsys, monkeypatch):
    """cv #1837 起 RulingLog.append 拒写 seed_admit 不认的版本：试跑就报、真写退出码 2 不抛栈、一条不落。"""
    import pytest
    from guji_manager import _cv
    try:
        _cv.ruling_validate
    except AttributeError:
        pytest.skip("装的 cv 没有 rulings.validate_payload（< #1837）")
    _pkg(tmp_path / "p")
    cells = tmp_path / "c.tsv"
    cells.write_text("001:1:1:2\t曰\thigh\n", encoding="utf-8")
    orig = CR.build_events

    def bad(*a, **k):
        evs, notes = orig(*a, **k)
        for e in evs:
            e.payload["prompt_ver"] = "ctx-m9"
        return evs, notes
    monkeypatch.setattr(CR, "build_events", bad)
    a = NS(workspace=None, cells=str(cells), products=str(tmp_path / "p"), batch="bycell", subclass="P", model="claude-sonnet-5-5",
           ruling_dir=str(tmp_path / "fb" / "rulings"), fetch=False, label=None, jobs=1, dry_run=True)
    assert CR.cmd(a) == 2
    assert "seed_admit 不认" in capsys.readouterr().err
    a.dry_run = False
    with pytest.raises(SystemExit) as ex:
        CR.cmd(a)
    assert ex.value.code == 2
    err = capsys.readouterr().err
    assert "一条都没写" in err and "ctx-m9" in err
    assert not list((tmp_path / "fb" / "rulings").glob("*.jsonl"))


def test_build_events_with_anchor():
    """新写裁定带格锚点 cells_sha＋ref（裁定键方案③）。"""
    from guji_manager import ctx_ruling as CR
    rows = [{"id": "vol21:1:2:3", "char": "曰", "conf": "high", "why": ""}]
    win = {"vol21:1:2:3": ("甲", "乙", "曰")}
    evs, _ = CR.build_events(rows, win, batch="b", subclass="P", model="claude-sonnet-5-5",
                             anchors={"vol21:1:2:3": {"cells_sha": "S+P", "ref": "曰"}})
    assert evs[0].payload["cells_sha"] == "S+P" and evs[0].payload["ref"] == "曰"
    evs, _ = CR.build_events(rows, win, batch="b", subclass="P", model="m")
    assert "cells_sha" not in evs[0].payload


def test_build_events_model_writes_level_ai():
    """模型判的明写 level=ai、by=model（同 cv #2461 put；评测口径只读 level=ai／machine）。"""
    from guji_manager import ctx_ruling as CR
    rows = [{"id": "vol21:1:2:3", "char": "曰", "conf": "high", "why": ""}]
    win = {"vol21:1:2:3": ("甲", "乙", "曰")}
    evs, _ = CR.build_events(rows, win, batch="b", subclass="P", model="m")
    assert evs[0].actor == "model" and evs[0].payload["level"] == "ai" and evs[0].payload["by"] == "m"
    evs, _ = CR.build_events(rows, win, batch="b", subclass="P", model="claude-sonnet-5-5", human_by="sheldon")
    assert evs[0].actor == "user" and evs[0].payload["level"] == "human" and evs[0].payload["by"] == "sheldon"


def test_nochar_plan_and_event():
    """AI 判无字（12-06）：只写 ai_notes 已写且 nochar:true、格上没有人裁／AI 钉的格；事件是 confirm／nochar_ack／level=ai／basis=ai_nochar。"""
    from types import SimpleNamespace as N
    rows = [{"id": "028:5:7:6", "why": "墨污"}, {"id": "028:5:7:7", "why": ""}, {"id": "028:5:7:8", "why": ""},
            {"id": "028:5:7:9", "why": ""}, {"id": "028:5:7:6", "why": "重复"}, {"id": "029:1:1:1", "why": ""}]
    idx28 = {("cell", "028:5:7:6"): {"nochar": True, "s": "一句话"}, ("cell", "028:5:7:7"): {"s": "有字"},
             ("cell", "028:5:7:9"): {"nochar": True}}
    held = {"028:5:7:9": N(payload={"v": "confirm", "shape": "曰", "level": "human"}, actor="user", reviewer="x")}
    ok, skipped = CR.plan_nochar(rows, held, {"028": idx28, "029": None})
    assert [r["id"] for r in ok] == ["028:5:7:6"]
    why = {r["id"]: w for r, w in skipped}
    assert "不是 nochar" in why["028:5:7:7"] and "缺 ai_notes" in why["028:5:7:8"] and "已有" in why["028:5:7:9"]
    assert "读不到" in why["029:1:1:1"]
    evs = CR.build_nochar_events(ok, batch="b-nochar", model="claude-session")
    p = evs[0].payload
    assert evs[0].kind == "confirm" and p["v"] == "nochar_ack" and p["level"] == "ai" and p["basis"] == "ai_nochar" and p["channel"] == "llm"
    assert "shape" not in p and evs[0].target.key == "028:5:7:6"


def test_nochar_batch_name_must_say_nochar(tmp_path):
    import pytest
    f = tmp_path / "c.tsv"
    f.write_text("028:5:7:6\t墨污\n", encoding="utf-8")
    a = NS(workspace=None, cells=str(f), batch="llm-x", model="m", ruling_dir=None, dry_run=True, nochar=True)
    with pytest.raises(SystemExit):
        CR.cmd(a)


def test_second_route_vision(tmp_path, capsys):
    """第 5、6 列＝独立看图路：两路同字都 high 记 ab/conf_ab/ev 并放行；不同字不放；--require-second 无第二路不放（GM3 12-06）。"""
    _pkg(tmp_path / "p")
    cells = tmp_path / "c.tsv"
    cells.write_text("001:1:1:2\t曰\thigh\t文意\t曰\thigh\n001:1:1:4\t犬\thigh\t文意\t大\thigh\n", encoding="utf-8")
    evs, notes = CR.build_events(CR.read_cells(cells), {"001:1:1:2": ("甲", "丙犬", "曰"), "001:1:1:4": ("丙", "", "犬")},
                                 batch="b", subclass="P", model="m")
    p1, p2 = evs[0].payload, evs[1].payload
    assert p1["ab"] == ["曰", "曰"] and p1["conf_ab"] == ["high", "high"] and p1["ev"] == ["vision"] and p1["admit_ok"]
    assert p2["ab"] == ["犬", "大"] and not p2["admit_ok"] and "两路判字不一致" in p2["gate"]
    assert not [n for n in notes if "只有一路" in n]


def test_require_second(tmp_path):
    f = tmp_path / "c.tsv"
    f.write_text("001:1:1:2\t曰\n", encoding="utf-8")
    win = {"001:1:1:2": ("甲", "丙犬", "曰")}
    evs, notes = CR.build_events(CR.read_cells(f), win, batch="b", subclass="P", model="m")
    assert evs[0].payload["admit_ok"] and any("只有一路" in n for n in notes)       # 缺省照旧写，只提示
    evs, _ = CR.build_events(CR.read_cells(f), win, batch="b", subclass="P", model="claude-sonnet-5-5", require_second=True)
    assert not evs[0].payload["admit_ok"] and "缺第二路" in evs[0].payload["gate"]


def test_bad_vis_conf(tmp_path):
    import pytest
    f = tmp_path / "c.tsv"
    f.write_text("001:1:1:2\t曰\thigh\t\t曰\tsure\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        CR.read_cells(f)


def _pkg_coord(root, agree):
    """001 册一页 7 格（读序 1..7），格 4 是千干类缺整理本字的格；coord 给 1–7 号格的整理本字，邻格 2、3、5、6 与已定字相同的个数由 agree 控制。"""
    d = root / "001"
    (d / "seed_admit").mkdir(parents=True)
    (d / "align_ref").mkdir()
    machine = "甲乙丙干丁戊己"
    chars = [{"id": f"001:1:1:{i + 1}", "slot": i + 1, "sub": None, "char": c, "admit": True} for i, c in enumerate(machine)]
    (d / "seed_admit" / "p0001.json").write_text(json.dumps({"seed_admit": {"page": 1, "columns": [{"col": 1, "chars": chars}]}},
                                                            ensure_ascii=False), encoding="utf-8")
    coord_chars = list(machine)
    for i, bad in zip((1, 4, 5, 2), ("〓", "某", "某", "某")):       # 4 个邻格依次失效：先 〓（不计入 n）再改字
        if i in (1, 4, 5, 2)[agree:] and agree < 4:
            coord_chars[i] = bad
    (d / "align_ref" / "p0001.json").write_text(json.dumps({"align_ref": {"anchored": True, "chars": [], "coord": [
        {"id": f"001:1:1:{i + 1}", "ref_char": c} for i, c in enumerate(coord_chars)]}}, ensure_ascii=False), encoding="utf-8")


def test_coord_context_auto(tmp_path):
    from guji_manager.final_review import pack
    sort_fn, _, _, _ = pack.default_cv()
    _pkg_coord(tmp_path / "p", 4)
    got = pack.coord_context(tmp_path / "p", ["001:1:1:4", "001:1:1:1"], sort_fn)
    assert got["001:1:1:4"] == ("干", (4, 4))
    assert got["001:1:1:1"] == ("甲", (2, 2))      # 页首邻格不足 4
    pack_ = tmp_path / "q"
    _pkg_coord(pack_, 0)
    got = pack.coord_context(pack_, ["001:1:1:4"], sort_fn)
    assert got["001:1:1:4"] == ("干", (0, 3))      # 〓 邻格不计，其余三个改了字不佐证


def test_second_route_writes_unified_vis_field(tmp_path):
    """看图结果写统一字段 vis{reads,c,conf,img_sha}（GM3 12-13），第 7 列给页图 sha。"""
    cells = tmp_path / "c.tsv"
    cells.write_text("001:1:1:2\t曰\thigh\t文意\t曰\thigh\tabc123\n", encoding="utf-8")
    evs, _ = CR.build_events(CR.read_cells(cells), {"001:1:1:2": ("甲", "丙犬", "曰")}, batch="b", subclass="P", model="m")
    v = evs[0].payload["vis"]
    assert v["reads"] == [{"c": "曰", "conf": "high"}] and v["c"] == "曰" and v["img_sha"] == "abc123"


def test_no_ref_seg_blocked_cell_still_written_not_admitted(monkeypatch):
    """无参校段从严（§24）：拦下的格照写 AI 裁定事件（admit_ok=false、gate 写原因），格留网站待审，不静默丢（GM3 12-27，GM2 1522 条要求）。"""
    from guji_manager import ctx_ruling as CR
    import guji_manager.datastore.packs as PK
    monkeypatch.setattr(PK, "_ws_name", lambda: "98y4ks162q")        # 全上古文：001 p4–21 登记无参校
    rows = [{"id": "001:10:2:3", "char": "甲", "conf": "high", "why": "", "machine": ""},      # 无参校页、机器首选空
            {"id": "001:10:2:4", "char": "甲", "conf": "high", "why": "", "machine": "甲"},    # 无参校页、AI＝机器首选（E1′）
            {"id": "001:23:2:3", "char": "甲", "conf": "high", "why": "", "machine": ""}]      # 有参校页（但整理本空）：老规矩 ref_gap 高置信放
    win = {r["id"]: ("甲", "乙", "") for r in rows}
    evs, _ = CR.build_events(rows, win, batch="b", subclass="P", model="m", skip_pack_check=True)
    assert len(evs) == 3                                              # 三格都写了事件，没有丢
    assert evs[0].payload["admit_ok"] is False and "无参校段" in evs[0].payload["gate"]
    assert evs[0].payload["gate_code"] == "no_ref_seg" and "gate_code" not in evs[1].payload   # 固定原因码，每晚指标按它数
    assert evs[1].payload["admit_ok"] is True
    assert evs[2].payload["admit_ok"] is True


def test_build_events_without_products_needs_explicit_skip(monkeypatch):
    import pytest
    """登记带包指纹的书：build_events 没给 products 又没写 skip_pack_check=True，要报错，不悄悄跳过（GM4 12-27）。"""
    from guji_manager import ctx_ruling as CR
    import guji_manager.datastore.packs as PK
    monkeypatch.setattr(PK, "_ws_name", lambda: "98y4ks162q")
    rows = [{"id": "001:10:2:3", "char": "甲", "conf": "high", "why": "", "machine": "甲"}]
    win = {"001:10:2:3": ("甲", "乙", "")}
    with pytest.raises(SystemExit, match="skip_pack_check"):
        CR.build_events(rows, win, batch="b", subclass="P", model="m")
    evs, _ = CR.build_events(rows, win, batch="b", subclass="P", model="m", skip_pack_check=True)
    assert len(evs) == 1
def test_no_ref_seg_stale_pack_label_strict_in_build_events(monkeypatch):
    """登记按包标签核（GM4 12-28）：现行 main 包标签和登记 packs.label 不一样、或读不到，有参校页也从严——真写入路径 build_events 也要拦。"""
    from guji_manager import ctx_ruling as CR
    from guji_manager import collect as C
    import guji_manager.datastore.packs as PK
    monkeypatch.setattr(PK, "_ws_name", lambda: "98y4ks162q")
    rows = [{"id": "001:23:2:3", "char": "甲", "conf": "high", "why": "", "machine": ""}]      # 有参校页、机器首选空：标签一致时放（ref_gap 高置信）
    win = {r["id"]: ("甲", "乙", "") for r in rows}
    assert CR.build_events(rows, win, batch="b", subclass="P", model="m", skip_pack_check=True)[0][0].payload["admit_ok"] is True
    for bad in ("别的标签", None):                                       # 换了包／读不到 main 指针
        monkeypatch.setattr(C, "pack_labels_of", lambda book, vol, _b=bad: [_b] if _b else [])
        e = CR.build_events(rows, win, batch="b", subclass="P", model="m", skip_pack_check=True)[0][0]
        assert e.payload["admit_ok"] is False and e.payload["gate_code"] == "no_ref_seg"

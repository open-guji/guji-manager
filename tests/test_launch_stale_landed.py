"""guji launch prepare：旧 landed.json 的放行判断（GM2 12-27，汉书 20 册）。"""
import json
from pathlib import Path

from guji_manager import cli_launch
from guji_manager.launch import v01


def _setup(tmp_path, has_chapter, pack="old-pack"):
    ws = tmp_path / "ws"; (ws / "reports/06/_land").mkdir(parents=True)
    (ws / "workspace.yaml").write_text("id: abcdefghij12\n", encoding="utf-8")
    f = ws / "reports/06/_land/landed.json"
    f.write_text(json.dumps({"digest": "d", "pack": pack, "at": "x"}), encoding="utf-8")
    bt = tmp_path / "bt"
    d = v01.bt_dir(bt, "abcdefghij12") / "default"
    d.mkdir(parents=True)
    ch = v01.chapter_for("06", ws, None)
    if has_chapter:
        (d / f"{ch}.char.json").write_text('{"pages":[]}', encoding="utf-8")
    return ws, f, bt


def _run(ws, f, bt, label):
    return cli_launch.archive_stale_landed(f, ws, "06", ["--book-text", str(bt), "--label", label, "-w", str(ws)])


def test_new_vol_old_pack_archived(tmp_path):
    ws, f, bt = _setup(tmp_path, False)
    assert _run(ws, f, bt, "main-new") is None
    assert not f.exists() and list(f.parent.glob("landed.json.old-pack.*"))     # 归档不删


def test_new_vol_same_pack_also_archived(tmp_path):
    ws, f, bt = _setup(tmp_path, False, pack="main-new")      # 书文没有就放行，不看记录里是哪个包
    assert _run(ws, f, bt, "main-new") is None and not f.exists()


def test_index_has_chapter_refused(tmp_path):
    ws, f, bt = _setup(tmp_path, False)
    ch = v01.chapter_for("06", ws, None)
    idx = v01.bt_dir(bt, "abcdefghij12") / "default" / "index.json"
    idx.write_text(json.dumps({"chapters": [{"n": int(ch), "file": ch + ".md"}]}), encoding="utf-8")
    assert "已入库" in _run(ws, f, bt, "main-new") and f.exists()


def test_published_refused(tmp_path):
    ws, f, bt = _setup(tmp_path, True)
    assert "已有这一章" in _run(ws, f, bt, "main-new") and f.exists()


def test_no_booktext_refused(tmp_path):
    ws, f, bt = _setup(tmp_path, False)
    assert cli_launch.archive_stale_landed(f, ws, "06", ["--label", "x"]) and f.exists()
    assert "读不到书文仓" in cli_launch.archive_stale_landed(f, ws, "06", ["--book-text", str(tmp_path / "none"), "--label", "x"]) and f.exists()

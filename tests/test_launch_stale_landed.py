"""guji launch prepare：旧 landed.json 的放行判断（GM2 12-27，汉书 20 册）。"""
import json
from pathlib import Path

from guji_manager import cli_launch
from guji_manager.launch import v01


def _g(*a):
    import subprocess
    subprocess.run(["git", *a], check=True, capture_output=True)


def _setup(tmp_path, has_chapter, pack="old-pack"):
    ws = tmp_path / "ws"; (ws / "reports/06/_land").mkdir(parents=True)
    (ws / "workspace.yaml").write_text("id: abcdefghij12\n", encoding="utf-8")
    f = ws / "reports/06/_land/landed.json"
    f.write_text(json.dumps({"digest": "d", "pack": pack, "at": "x"}), encoding="utf-8")
    origin, bt = tmp_path / "origin.git", tmp_path / "bt"
    _g("init", "-q", "--bare", "-b", "dev", str(origin))
    _g("clone", "-q", str(origin), str(bt))
    _g("-C", str(bt), "checkout", "-q", "-b", "dev")
    d = v01.bt_dir(bt, "abcdefghij12") / "default"
    d.mkdir(parents=True)
    ch = v01.chapter_for("06", ws, None)
    (d / "index.json").write_text('{"chapters": []}', encoding="utf-8")
    if has_chapter:
        (d / f"{ch}.char.json").write_text('{"pages":[]}', encoding="utf-8")
    _g("-C", str(bt), "add", "-A")
    _g("-C", str(bt), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x")
    _g("-C", str(bt), "push", "-q", "origin", "dev")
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
    assert "不是 git 仓" in cli_launch.archive_stale_landed(f, ws, "06", ["--book-text", str(tmp_path / "none"), "--label", "x"]) and f.exists()


def test_git_origin_has_vol_local_missing_refused(tmp_path):
    """本机检出漏了这册（稀疏／没更新），origin/dev 上有：不放。"""
    ws, f, bt = _setup(tmp_path, True)
    other = tmp_path / "bt2"
    _g("clone", "-q", "-b", "dev", str(tmp_path / "origin.git"), str(other))
    ch = v01.chapter_for("06", ws, None)
    # 另一份检出删掉文件并提交推上去不算；这里模拟「本机落后」：origin 之后加了册，本机没 pull
    _g("-C", str(other), "rm", "-q", "-f", str(v01.bt_dir(other, "abcdefghij12") / "default" / f"{ch}.char.json"))
    _g("-C", str(other), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "rm")
    _g("-C", str(other), "push", "-q", "origin", "dev")
    msg = cli_launch.archive_stale_landed(f, ws, "06", ["--book-text", str(bt), "--label", "x"])
    assert "HEAD" in msg and f.exists()               # 检出落后于 origin/dev：拒


def test_sparse_refused(tmp_path):
    ws, f, bt = _setup(tmp_path, False)
    _g("-C", str(bt), "config", "core.sparseCheckout", "true")
    assert "稀疏" in cli_launch.archive_stale_landed(f, ws, "06", ["--book-text", str(bt), "--label", "x"]) and f.exists()


def test_git_ls_tree_catches_other_width(tmp_path):
    """书文里是 006 写法、这次算出 06：ls-tree 三种写法都查，已入库就拒。"""
    ws, f, bt = _setup(tmp_path, False)
    d = v01.bt_dir(bt, "abcdefghij12") / "default"
    (d / "006.char.json").write_text("{}", encoding="utf-8")
    _g("-C", str(bt), "add", "-A")
    _g("-C", str(bt), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x6")
    _g("-C", str(bt), "push", "-q", "origin", "dev")
    msg = cli_launch.archive_stale_landed(f, ws, "06", ["--book-text", str(bt), "--label", "x"])
    assert msg and "已入库" in msg and f.exists()

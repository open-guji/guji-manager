"""read_progress：键合规、标签、行格式（不连库）。"""
import re
from types import SimpleNamespace as S

from guji_manager.eval.read_progress import rows


def test_rows_keys_valid_and_sorted():
    stats = {("read_3a", "same_rate"): S(value=0.5, unit="rate", text="", detail=None),
             ("read_final", "p_src.near:cnn_small:gong@1"): S(value=0.1, unit="rate", text="", detail=None),
             ("read_3b", "trigger_rate.jys"): S(value=0.02, unit="rate", text="", detail=None)}
    rs = rows(stats, "96mid1ogzk", "01")
    assert len(rs) == 3
    for r in rs:
        assert re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", r[3]), r[3]
        assert r[0] == "96mid1ogzk" and r[1] == "01"
    assert [r[2] for r in rs] == ["read_3a", "read_3b", "read_final"]
    assert rs[1][4] == "触发格占比·jys"


def test_rows_skip_unmeasured():
    """分母为 0、缺产物的键（value 空、无文字）不写空行（CV3 12-22）。"""
    stats = {("read_3a", "ref_disagree_rate"): S(value=None, unit="rate", text="", detail=None),
             ("read_3a", "same_rate"): S(value=0.5, unit="rate", text="", detail=None)}
    assert [r[3] for r in rows(stats, "99k3i35yww", "4")] == ["same_rate"]


def _wire(monkeypatch, tmp_path, fetch):
    from guji_manager.eval import read_progress as RP
    wrote = []
    monkeypatch.setattr("guji_manager.datastore.packs.fetch_products", fetch)
    monkeypatch.setattr("guji_manager.online_lists.ident", lambda book, ws=None: ("988x", "05"))
    monkeypatch.setattr("guji_manager._cv.eval_read_stats", S(read_stats=lambda d: {("read_3a", "same_rate"): S(value=0.5, unit="rate", text="", detail=None)}), raising=False)
    monkeypatch.setattr(RP, "_borrow_rows", lambda *a: [])
    monkeypatch.setattr(RP, "write", lambda rs: wrote.extend(rs))
    monkeypatch.delenv("GUJI_READ_PROGRESS", raising=False)
    return RP, wrote


def test_on_promote_writes_from_pack(monkeypatch, tmp_path):
    seen = {}

    def fetch(book, dest, label, steps=None):
        seen.update(book=book, label=label, steps=steps)
    RP, wrote = _wire(monkeypatch, tmp_path, fetch)
    RP.on_promote("05", "lbl", "/ws")
    assert seen["label"] == "lbl" and "glyph_match" in seen["steps"] and "align_ref" in seen["steps"]
    assert [(r[0], r[1], r[3]) for r in wrote] == [("988x", "05", "same_rate")]
    monkeypatch.setenv("GUJI_READ_PROGRESS", "0")
    RP.on_promote("05", "lbl", "/ws")
    assert len(wrote) == 1


def test_on_promote_never_raises(monkeypatch, tmp_path, capsys):
    def boom(*a, **k):
        raise SystemExit("取不到包")
    RP, wrote = _wire(monkeypatch, tmp_path, boom)
    RP.on_promote("05", "lbl", "/ws")
    assert not wrote and "标 main 不受影响" in capsys.readouterr().err


def test_hook_is_registered():
    """入口点真的登记了：2027-01-01 写好钩子却漏登 pyproject，标 main 后一次也没跑过。"""
    import tomllib
    from pathlib import Path
    conf = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8"))
    eps = conf["project"]["entry-points"]["guji.post_promote"]
    assert "guji_manager.eval.read_progress:on_promote" in eps.values()


def test_borrow_behind():
    from guji_manager.eval.read_progress import borrow_behind
    ws = ["glyphlib-qkp-v1", "glyphlib-wyg-v1", "glyphlib-wenyuange-v2", "988x"]
    assert borrow_behind(["glyphlib-wyg-v1"], ws) == [("glyphlib-wyg-v1", "glyphlib-wenyuange-v2")]      # 改过名的族算同一条版本线
    assert borrow_behind(["glyphlib-qkp-v1", "glyphlib-wenyuange-v2", "995ejelvk0"], ws) == []

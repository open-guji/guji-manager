import json
from guji_manager.ops import main_vs_booktext as M
from guji_manager.swap import finish as F


def _pack(d, files):
    (d / "cell_shrink").mkdir(parents=True)
    for n, t in files.items():
        (d / "cell_shrink" / n).write_text(t)
    (d / ".pack.json").write_text(json.dumps({"label": "cv0.12.32-c9-g3-k2-mj868p6"}))


def test_stamp_roundtrip_and_no_label(tmp_path):
    p = tmp_path / "pk"; _pack(p, {"p0001.json": "a", "p0002.json": "b"})
    v = tmp_path / "v"
    f = F.store_pack_stamp(v, "6", p, "2026-12-25T04:00Z")
    txt = f.read_text()
    assert "mj868" not in txt and '"cv": "0.12.32"' in txt
    st = F.read_pack_stamp(v, "6")
    assert M.judge(st, F.pack_cut_sha(p)[0]) == "一致"
    F.store_pack_stamp(v, "6", p, "later")      # 同指纹不重复写
    assert len(f.read_text().splitlines()) == 1
    q = tmp_path / "pk2"; _pack(q, {"p0001.json": "a", "p0002.json": "c"})
    assert M.judge(st, F.pack_cut_sha(q)[0]) == "不一致"


def test_unknown_not_consistent(tmp_path):
    assert M.judge(None, "x") == "不知道"
    assert M.judge({"cut_sha": "x"}, None) == "不知道"
    assert F.read_pack_stamp(tmp_path, "9") is None


def test_exceptions_file():
    assert isinstance(M.exceptions("988g44mdch"), dict) and "14" not in M.exceptions("988g44mdch")   # 三国志 14 例外 12-28 撤


def test_basis_oral_not_consistent():
    assert M.judge({"cut_sha": "x", "basis": "书线口述"}, "x").startswith("口述一致")
    assert M.judge({"cut_sha": "x", "basis": "逐页核过"}, "x") == "一致"
    assert M.judge({"cut_sha": "x"}, "x") == "一致"

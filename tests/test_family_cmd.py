"""guji family 薄包装：spec 校验、状态文件、退出码（用假 family_flow.py，不依赖 torch/cv）。"""
import json
import sys

import pytest

from guji_manager import family_cmd

SPEC = """name: li
chars: [隷, 隸]
outsiders: {chars: [隶], per_char: 12}
fold: volume_mod_5
p_min: 0.98
sim_model: a6afa658f5f4
norm_stroke: 3
"""

FAKE = r'''
import json, sys, os
stage, spec = sys.argv[1], sys.argv[2]
a = sys.argv[3:]; work = a[a.index("--work") + 1]
os.makedirs(work, exist_ok=True)
open(os.path.join(os.path.dirname(work), "calls.log"), "a").write(stage + " " + " ".join(a) + "\n")
if stage == "scan":
    open(f"{work}/cands.tsv", "w").write("格\t现判\t前3候选\t放行\t金标\n" + os.environ.get("FAKE_CANDS", "1:1:1:1\t隷\t\t\t\n"))
if stage == "cluster":
    open(f"{work}/items.json", "w").write(os.environ.get("FAKE_ITEMS", "[1]"))
'''


@pytest.fixture
def ws(tmp_path, monkeypatch):
    (tmp_path / "families").mkdir()
    (tmp_path / "families" / "li.yaml").write_text(SPEC, encoding="utf-8")
    flow = tmp_path / "fake_flow.py"
    flow.write_text(FAKE)
    monkeypatch.setenv("GUJI_FAMILY_FLOW", str(flow))
    monkeypatch.setenv("GUJI_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.delenv("GUJI_CV_ROOT", raising=False)
    monkeypatch.setattr(family_cmd, "cv_sim_sha", lambda *a, **k: None)
    monkeypatch.setattr(family_cmd, "find_cv", lambda x: None)
    return tmp_path


def run(ws, *args):
    return family_cmd.main([*args, "--ws", str(ws)])


def state(ws):
    return json.loads((ws / "experiments/family-li/family_state.json").read_text())


def test_missing_required_spec_fields_exit2(ws, capsys):
    (ws / "families/li.yaml").write_text("name: li\nchars: [隷]\n", encoding="utf-8")
    assert run(ws, "cluster", "b", "li") == 2
    err = capsys.readouterr().err
    for k in ("outsiders", "fold", "p_min", "sim_model", "norm_stroke"):
        assert k in err


def test_fold_must_be_volume_mod_5(ws):
    (ws / "families/li.yaml").write_text(SPEC.replace("volume_mod_5", "hash"), encoding="utf-8")
    assert run(ws, "cluster", "b", "li") == 2


def test_sim_model_mismatch_exit2(ws, monkeypatch):
    monkeypatch.setattr(family_cmd, "cv_sim_sha", lambda *a, **k: "deadbeef" * 8)
    assert run(ws, "cluster", "b", "li") == 2


def test_cluster_dry_run_prints_without_writing(ws, capsys):
    assert run(ws, "cluster", "b", "li", "--dry-run") == 0
    out = capsys.readouterr().out
    assert out.count("[dry-run]") >= 6 and "cluster" in out
    assert not (ws / "experiments").exists()
    assert "pipeline" not in out


def test_cluster_nothing_to_do(ws, monkeypatch, capsys):
    monkeypatch.setenv("FAKE_CANDS", "")
    assert run(ws, "cluster", "b", "li") == 0
    assert "无需聚类" in capsys.readouterr().out


def test_cluster_twice_invalidates_page_then_train_exit3(ws):
    assert run(ws, "cluster", "b", "li") == 0
    st = state(ws)
    assert st["cluster_id"] and st["page_cluster_id"] is None
    assert run(ws, "train", "b", "li") == 3


def test_name_page_requires_cluster(ws):
    assert run(ws, "name-page", "b", "li") == 2


def test_name_page_records_and_changed_items_exit3(ws, monkeypatch):
    run(ws, "cluster", "b", "li")
    import guji_manager.review_pages.__main__ as rp
    called = []
    monkeypatch.setattr(rp, "main", lambda argv: called.append(argv) or 0)
    assert run(ws, "name-page", "b", "li") == 0
    assert called[0][:2] == ["build", "pair_whitelist"] and "--per-page" in called[0]
    st = state(ws)
    assert st["page_cluster_id"] == st["cluster_id"]
    monkeypatch.setenv("FAKE_ITEMS", "[1,2]")
    run(ws, "cluster", "b", "li")                       # 重聚类：items 变、页作废
    assert state(ws)["page_cluster_id"] is None
    assert run(ws, "register", "b", "li") == 3


def _paged(ws, monkeypatch):
    run(ws, "cluster", "b", "li")
    st = state(ws)
    (ws / "experiments/family-li/family_state.json").write_text(json.dumps({**st, "page_cluster_id": st["cluster_id"]}))


def _clf(path, tier):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"pairs": {"隷隸": {"tier": tier}}}))


def test_register_regress_exit1_and_no_copy(ws, monkeypatch):
    _paged(ws, monkeypatch)
    _clf(ws / "experiments/family-li/pair_clf.new.json", 1)
    old = ws / "data/main/b/config/groups/pair_clf.json"
    _clf(old, 3)
    before = old.read_text()
    assert run(ws, "register", "b", "li") == 1
    assert old.read_text() == before
    assert not any(l.startswith("register ") for l in (ws / "experiments/calls.log").read_text().splitlines())


def test_register_ok_calls_flow_register(ws, monkeypatch):
    _paged(ws, monkeypatch)
    _clf(ws / "experiments/family-li/pair_clf.new.json", 3)
    _clf(ws / "data/main/b/config/groups/pair_clf.json", 1)
    assert run(ws, "register", "b", "li", "--with-family") == 0
    log = (ws / "experiments/calls.log").read_text()
    assert "register" in log and "--with-family" in log


def test_register_without_new_clf_exit2(ws, monkeypatch):
    _paged(ws, monkeypatch)
    assert run(ws, "register", "b", "li") == 2


def test_help_lists_four_subcommands(capsys):
    with pytest.raises(SystemExit):
        family_cmd.main(["--help"])
    out = capsys.readouterr().out
    for k in ("cluster", "name-page", "train", "register"):
        assert k in out


def test_registered_in_guji_steps():
    from guji_manager import steps
    assert "family" in steps.PASSTHROUGH and steps.STEP_OF["family"] == "pipeline"

"""钉的语料号早于所钉 cv 的仓内语料文件：precheck 提示、status 报告项（GM2 11-30，CV0 要）。"""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest

import guji_manager._cv as CV
from guji_manager.ops import corpus_repo_drift as D


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


@pytest.fixture
def fake_cv(tmp_path, monkeypatch):
    """假 cv 仓：两个异体文件、一个字组规则、一个 prompt.md（不算语料），打标签 v9.9.9 后再改一个。"""
    repo = tmp_path / "cv"
    (repo / "config" / "dicts").mkdir(parents=True)
    (repo / "config" / "variants").mkdir(parents=True)
    (repo / "config" / "groups" / "sb").mkdir(parents=True)
    (repo / "config" / "dicts" / "variants.tsv").write_bytes(b"a\tb\n")
    (repo / "config" / "variants" / "never_group.json").write_bytes(b"[]\n")
    (repo / "config" / "groups" / "sb" / "rules.yaml").write_bytes(b"x: 1\n")
    (repo / "config" / "groups" / "sb" / "prompt.md").write_bytes(b"p\n")
    g = ["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t"]
    subprocess.run(g[:3] + ["init", "-q"], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-qm", "v"], check=True)
    subprocess.run(g + ["tag", "v9.9.9"], check=True)
    (repo / "config" / "variants" / "never_group.json").write_bytes(b'["x"]\n')   # 装着的工作树比标签新
    monkeypatch.setattr(CV, "core_corpus_pin_REPO_ROOT", repo, raising=False)
    monkeypatch.setattr(D, "installed_cv", lambda: "9.9.10")
    D.cv_files.cache_clear()
    yield repo
    D.cv_files.cache_clear()


def _manifest(monkeypatch, items):
    monkeypatch.setattr(CV, "core_corpus_pin_load_manifest", lambda ws, n, vol=None: {"items": items}, raising=False)


def test_glob_re():
    assert D._glob_re("config/variants/**/*.json").match("config/variants/a/b.json")
    assert D._glob_re("config/variants/**/*.json").match("config/variants/b.json")
    assert not D._glob_re("config/groups/*/*").match("config/groups/sb/x/y")


def test_against_installed_tree(fake_cv, monkeypatch, tmp_path):
    _manifest(monkeypatch, [
        {"root": "repo", "path": "config/dicts/variants.tsv", "sha256": _sha(b"a\tb\n")},       # 同
        {"root": "repo", "path": "config/variants/never_group.json", "sha256": _sha(b"[]\n")},  # 工作树改了
        {"root": "repo", "path": "config/dicts/gone.tsv", "sha256": "0" * 64},                 # 缺
        {"root": "ws", "path": "corpus/a.txt", "sha256": "1" * 64},                            # 工作区的不管
    ])
    d = D.drift(tmp_path, 12, "01", "9.9.10")
    assert d["changed"] == ["config/variants/never_group.json"]
    assert d["missing"] == ["config/dicts/gone.tsv"]
    assert d["extra"] == ["config/groups/sb/rules.yaml"]       # prompt.md 不算语料
    assert "本机 cv 9.9.10" in d["against"]
    m = D.message("01", 12, d)
    assert "corpus 12" in m and "never_group.json" in m and "重出语料号" in m and "CorpusDrift" in m


def test_against_pinned_tag(fake_cv, monkeypatch, tmp_path):
    """册钉的 cv 不是装着的那个：读本机 cv 仓的 v<版本> 标签，换钉前就能看出来。"""
    _manifest(monkeypatch, [
        {"root": "repo", "path": "config/dicts/variants.tsv", "sha256": _sha(b"a\tb\n")},
        {"root": "repo", "path": "config/variants/never_group.json", "sha256": _sha(b"[]\n")},
    ])
    d = D.drift(tmp_path, 12, "01", "9.9.9")
    assert d["changed"] == [] and d["missing"] == [] and "cv 9.9.9（标签" in d["against"]
    assert D.message("01", 12, d) is None
    d = D.drift(tmp_path, 12, "01", "9.9.10")
    assert d["changed"] == ["config/variants/never_group.json"]


def test_unknown_tag_falls_back_and_says_so(fake_cv, monkeypatch, tmp_path):
    _manifest(monkeypatch, [{"root": "repo", "path": "config/dicts/variants.tsv", "sha256": "f" * 64}])
    d = D.drift(tmp_path, 3, "01", "0.10.3")
    assert d["changed"] == ["config/dicts/variants.tsv"] and "没有 v0.10.3 标签" in d["against"]


def test_manifest_missing_is_quiet(fake_cv, monkeypatch, tmp_path):
    def boom(ws, n, vol=None):
        raise FileNotFoundError("没有清单")
    monkeypatch.setattr(CV, "core_corpus_pin_load_manifest", boom, raising=False)
    d = D.drift(tmp_path, 3, "01", None)
    assert "error" in d and D.message("01", 3, d) is None


def test_check_books_groups_same_drift(fake_cv, monkeypatch, tmp_path):
    _manifest(monkeypatch, [{"root": "repo", "path": "config/variants/never_group.json", "sha256": _sha(b"[]\n")}])
    rows = [{"book": b, "pins": {"corpus": (12, "基础配置"), "cv_version": ("9.9.10", "基础配置")}} for b in ("01", "02", "03")]
    rows.append({"book": "04", "pins": {"corpus": (None, ""), "cv_version": ("9.9.10", "基础配置")}})
    msgs = D.check_books(rows, tmp_path)
    assert len(msgs) == 1 and "01 等 3 册" in msgs[0] and "04" not in msgs[0]
    assert D.check_books(rows, tmp_path, cv="9.9.9") == []       # 交单 --cv 给的是标签那版：对得上
    assert D.check_books(rows, None) == []


def test_precheck_puts_it_in_warnings_not_problems(tmp_path, monkeypatch):
    from guji_manager.jobs import precheck as P
    (tmp_path / "config").mkdir()
    (tmp_path / "books").mkdir()
    (tmp_path / "config" / "book_defaults.yaml").write_text('cv_version: "0.10.3"\ncorpus: 12\n', encoding="utf-8")
    (tmp_path / "books" / "01.yaml").write_text("id: '01'\nraw_dir: raw/01\n", encoding="utf-8")
    monkeypatch.setattr(CV, "book_yaml_path", lambda b, *_: tmp_path / "books" / f"{b}.yaml", raising=False)
    seen = []
    monkeypatch.setattr(D, "check_books", lambda rows, ws, cv=None: seen.append((len(rows), cv)) or ["01：钉的语料 corpus 12 早于…"])
    res = P.check(["01"], {"cv_version": "0.10.3"}, tmp_path)
    assert res["problems"] == [] and seen == [(1, "0.10.3")]
    assert "⚠ 01：钉的语料 corpus 12 早于…" in P.render(res)


def test_status_report_item(monkeypatch, capsys):
    d = {"book": "01", "corpus": 12, "changed": ["config/dicts/variants.tsv"], "missing": [], "extra": [], "against": "本机 cv 0.10.3"}
    D.print_status(d)
    out = capsys.readouterr().out
    assert "语料号过旧" in out and "variants.tsv" in out
    D.print_status({**d, "changed": []})
    D.print_status(None)
    assert capsys.readouterr().out == ""


def test_r2_registered_external_not_missing(fake_cv, monkeypatch, tmp_path):
    """corpus/external/* 自 cv #2725 起不进 git、登记在 config/corpus-registry.json（R2 取回）：不算缺，按登记 sha 比。"""
    import json
    ext = "corpus/external/daizhige_ru_yi.txt"
    reg = {"schema": "corpus-registry/1", "items": [{"path": ext, "size": 1, "sha256": _sha(b"zz")}]}
    (fake_cv / "config" / "corpus-registry.json").write_text(json.dumps(reg))
    g = ["git", "-C", str(fake_cv), "-c", "user.email=t@t", "-c", "user.name=t"]
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-qm", "reg"], check=True)
    subprocess.run(g + ["tag", "v9.9.8"], check=True)
    _manifest(monkeypatch, [{"root": "repo", "path": ext, "sha256": _sha(b"zz")}])
    for cv in ("9.9.8", "9.9.10"):                       # 标签路径、工作树路径
        D.cv_files.cache_clear()
        d = D.drift(tmp_path, 12, "01", cv)
        assert d["missing"] == [] and d["changed"] == [], (cv, d)
    _manifest(monkeypatch, [{"root": "repo", "path": ext, "sha256": "0" * 64}])   # 清单 sha 与登记不同才算改了
    D.cv_files.cache_clear()
    assert D.drift(tmp_path, 12, "01", "9.9.8")["changed"] == [ext]


def test_near_groups_only_hint_and_old_base_extra_silent():
    """cv v0.12.16 起形近字组登记表进底库清单：旧底库（b42 及以前）遇到新 cv 的登记表文件＝新增，不报；
    新底库遇到旧 cv＝缺／改，只有登记表对不上时提示改钉底库号或换 cv。"""
    ng = ["config/near_groups/v2.json", "config/near_groups/wenyi.json"]
    assert D.message("01", 7, {"changed": [], "missing": [], "extra": ng, "against": "cv 0.12.16", "n_repo": 60}) is None
    m = D.message("01", 7, {"changed": [], "missing": ng, "extra": [], "against": "cv 0.12.11", "n_repo": 66})
    assert "形近字组登记表" in m and "--global-ver" in m and "缺 2" in m
    m2 = D.message("01", 7, {"changed": ["config/variants/variants.json"], "missing": ng, "extra": [], "against": "x", "n_repo": 66})
    assert "形近字组登记表" not in m2          # 混着别的文件对不上：不套这句，照旧
    assert D.near_hint([]) == "" and D.near_hint(["repo:config/near_groups/v2.json"]) != ""


def _target_repo(tmp_path, with_pin_py=True, pin_src=None):
    repo = tmp_path / "tgt"
    (repo / "config" / "near_groups").mkdir(parents=True)
    (repo / "config" / "near_groups" / "v2.json").write_bytes(b"{}\n")
    (repo / "config" / "near_groups" / "wenyi.json").write_bytes(b"{}\n")
    if with_pin_py:
        (repo / "open_guji_cv" / "core").mkdir(parents=True)
        (repo / "open_guji_cv" / "core" / "corpus_pin.py").write_text(
            pin_src or 'ITEMS: tuple = (\n    ("near_groups", "repo", "config/near_groups/*.json"),\n    ("ws", "ws", "corpus/**/*.txt"),\n)\n', encoding="utf-8")
    g = ["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t"]
    subprocess.run(g[:3] + ["init", "-q"], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-qm", "v"], check=True)
    return repo, subprocess.run(g[:3] + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()


def test_target_items_filter_not_installed_cv(tmp_path, monkeypatch):
    """装的 cv（0.12.16）的 ITEMS 没有 near_groups，目标（0.12.19）有：按目标自己的 ITEMS 过滤，near_groups 文件不算缺。"""
    repo, commit = _target_repo(tmp_path)
    monkeypatch.setattr(CV, "ITEMS", (("variants", "repo", "config/variants/*.json"),), raising=False)
    got = D._ref_files(repo, commit, strict=True)
    assert set(got) == {"config/near_groups/v2.json", "config/near_groups/wenyi.json"}


def test_unreadable_target_items_says_upgrade_not_missing(tmp_path, monkeypatch):
    repo, commit = _target_repo(tmp_path, pin_src="ITEMS = build_items()\n")
    monkeypatch.setattr(CV, "ITEMS", (("variants", "repo", "config/variants/*.json"),), raising=False)
    with pytest.raises(D.ItemsUnreadable):
        D._ref_files(repo, commit, strict=True)
    from guji_manager.jobs.submit_gate import CvTree
    t = CvTree(repo, commit)
    assert t.corpus_files() == {} and t.items_unreadable is True

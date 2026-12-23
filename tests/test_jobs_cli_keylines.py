from guji_manager.jobs.cli import _log_key_lines


def test_log_key_lines_picks_errors_dedup():
    tail = "\n".join(["开始", "  ⚠️  语料库 v24 的清单与当前文件不符：variants.tsv", "  ⚠️  语料库 v24 的清单与当前文件不符：variants.tsv",
                      "普通一行", "report = self._run(steps, pages, force, stop_on_error, jobs)", "Traceback (most recent call last):", "open_guji_cv.core.corpus_pin.CorpusDrift: v24", "✗ glyph_match 返回码 1"])
    got = _log_key_lines(tail)
    assert got == ["⚠️  语料库 v24 的清单与当前文件不符：variants.tsv", "open_guji_cv.core.corpus_pin.CorpusDrift: v24", "✗ glyph_match 返回码 1"]
    assert _log_key_lines("") == []


def test_base_missing(monkeypatch):
    from guji_manager.jobs import cli
    import guji_manager.datastore.packs as P
    monkeypatch.setattr(P, "pack_labels", lambda book, src=None, ws=None: ["c36", "c34"])
    assert "c35" in cli._base_missing({"base": "c35", "book": "vol49"})
    assert cli._base_missing({"base": "c36", "book": "vol49"}) is None
    assert cli._base_missing({"base": "main", "book": "vol49"}) is None
    def boom(book, src=None, ws=None):
        raise SystemExit("没配工作区")
    monkeypatch.setattr(P, "pack_labels", boom)
    assert cli._base_missing({"base": "c35", "book": "vol49"}) is None


def test_base_cv_mismatch(monkeypatch):
    """按页补跑铺底包 cv 版本与本单不同 → 拒（汉书 symb3 #20838：main 是 0.10.7、本单 0.10.12）。"""
    from guji_manager.jobs import cli
    import guji_manager.datastore.packs as P
    mans = {"pins1130b": "0.10.7", "symb2": "0.10.12"}
    monkeypatch.setattr(P, "main_label", lambda book: "pins1130b")
    monkeypatch.setattr(P, "pack_manifest", lambda book, label: {"cv_version": mans[label]})
    sp = {"kind": "rerun", "book": "01", "cv_ref": "v0.10.12", "pages": "61", "steps": {"from": "row_segment"}}
    msg = cli._base_cv_mismatch({**sp, "base": "main"})
    assert msg and "0.10.7" in msg and "pins1130b" in msg
    assert cli._base_cv_mismatch({**sp, "base": None})
    assert cli._base_cv_mismatch({**sp, "base": "symb2"}) is None
    assert cli._base_cv_mismatch({**sp, "base": "main", "pages": "all"}) is None          # 整册不管
    assert cli._base_cv_mismatch({**sp, "base": "main", "steps": {"from": None}}) is None  # 从头跑不管
    assert cli._base_cv_mismatch({**sp, "base": "main", "cv_ref": "dev"}) is None          # 非正式版号不管
    def boom(book):
        raise SystemExit("没配工作区")
    monkeypatch.setattr(P, "main_label", boom)
    assert cli._base_cv_mismatch({**sp, "base": "main"}) is None


def test_base_cv_mismatch_mixed_pack(monkeypatch):
    """铺底包标签版本对得上、但存包时纯净性记了混版本（并页存的包）→ 按页 --from 补跑也拒，指向 --fresh（CV0 12-02）。"""
    from guji_manager.jobs import cli
    import guji_manager.datastore.packs as P
    mans = {"mix": {"cv_version": "0.10.21", "purity": {"pure": False, "code_mixed": {"row_segment": 90, "char_decide": 90}}},
            "clean": {"cv_version": "0.10.21", "purity": {"pure": True, "code_mixed": {}}},
            "src": {"cv_version": "0.10.21", "purity": {"pure": False, "code_mixed": {}, "source": {"status": "mismatch"}}},
            "old": {"cv_version": "0.10.21"}}
    monkeypatch.setattr(P, "main_label", lambda book: "mix")
    monkeypatch.setattr(P, "pack_manifest", lambda book, label: mans[label])
    sp = {"kind": "rerun", "book": "91", "cv_ref": "v0.10.21", "pages": "68", "steps": {"from": "row_segment"}}
    msg = cli._base_cv_mismatch({**sp, "base": "main"})
    assert msg and "混版本" in msg and "--fresh" in msg and "row_segment 90 页" in msg
    for ok in ("clean", "src", "old"):                         # 纯净、只图源不纯、老包没记纯净性：不拦
        assert cli._base_cv_mismatch({**sp, "base": ok}) is None, ok
    assert cli._base_cv_mismatch({**sp, "base": "main", "steps": {"from": None}}) is None   # 从头跑不管

def test_submit_fresh_no_base():
    """--fresh：整页从头跑、不铺底（史記 12-02，CV0 要）：base 显式 null、不从中间步起，按页补跑的铺底版本闸不拦。"""
    import argparse
    import pytest
    from guji_manager.jobs import cli, spec as SP
    p = argparse.ArgumentParser()
    cli.fill(p)
    a = p.parse_args(["submit", "--book", "25", "--cv", "v0.10.17", "--pages", "114,120", "--fresh"])
    raw = cli._spec_from_args(a)
    assert "base" in raw and raw["base"] is None and not (raw.get("steps") or {}).get("from")
    s = SP.normalize(raw, resolve=lambda r: "0" * 40)
    assert s["base"] is None and s["steps"]["from"] is None and s["pages"] == "114,120"
    assert cli._base_cv_mismatch(s) is None and cli._base_missing(s) is None
    for bad in (["--from", "row_segment"], ["--base", "main"]):
        a = p.parse_args(["submit", "--book", "25", "--cv", "v0.10.17", "--pages", "114", "--fresh", *bad])
        with pytest.raises(SystemExit):
            cli._spec_from_args(a)
    # 不给 --fresh 时照旧：从中间步起缺省铺 main
    a = p.parse_args(["submit", "--book", "25", "--cv", "v0.10.17", "--pages", "114", "--from", "row_segment"])
    assert SP.normalize(cli._spec_from_args(a), resolve=lambda r: "0" * 40)["base"] == "main"


def test_is_short_sha():
    from guji_manager.jobs.spec import is_short_sha
    assert is_short_sha("09c4a593c")
    assert not is_short_sha("09c4a593ccc566fa7830291992a1ca95ecffc63d")
    assert not is_short_sha("main")


def test_base_main_without_main_pack_rejected(monkeypatch):
    from guji_manager.jobs import cli
    from guji_manager.datastore import packs as P
    monkeypatch.setattr(P, "main_label", lambda book, *a, **k: None)
    spec = {"base": "main", "book": "43", "steps": {"from": "border_detect"}}
    assert "没有 main 包" in cli._base_missing(spec)
    monkeypatch.setattr(P, "main_label", lambda book, *a, **k: "c1")
    assert cli._base_missing(spec) is None
    assert cli._base_missing({"base": "main", "book": "43", "steps": {"from": None}}) is None


def test_base_missing_uses_ws_from_spec(monkeypatch):
    """交单机没配工作区时，靠单上的 ws_repo 末段查包（#31095：预检只提示「没核」就放过，到执行机才 R2 里没有产物包）。"""
    from guji_manager.jobs import cli
    from guji_manager.datastore import packs as P
    seen = []

    def main_label(book, src=None, ws=None):
        seen.append(ws)
        return None
    monkeypatch.setattr(P, "main_label", main_label)
    monkeypatch.setattr(cli, "_vols_with_packs", lambda ws: {"vol01", "vol03"})
    spec = {"base": "main", "book": "vol02", "steps": {"from": "char_decide"},
            "ws_repo": "guji-workspace/993dm79nup-zi-guan-ji-an-fu-jin-lan-tang-cang-ban"}
    why = cli._base_missing(spec)
    assert "没有 main 包" in why and "vol01 vol03" in why and "vol02／02／2" in why
    assert seen == ["993dm79nup"]
    assert cli._spec_ws({"ws_glob": "988mhdsvsz-*"}) == "988mhdsvsz" and cli._spec_ws({}) is None


def test_missing_pack_is_terminal_not_env():
    from guji_manager.jobs.runner import _is_missing_pack
    m = "FileNotFoundError: R2 里没有 vol02 的产物包（guji products pack list 看看）"
    assert _is_missing_pack("base", m)
    assert not _is_missing_pack("prep", m) and not _is_missing_pack("base", "连不上 R2")

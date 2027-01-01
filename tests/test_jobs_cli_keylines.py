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


def test_pack_name_taken_precheck(monkeypatch):
    """同名包 R2 里已有（后汉书 #31127／#31140：包由别的单存过，409 后被当环境失败反复重派）→ 交单拒。"""
    from guji_manager.jobs import cli
    from guji_manager.datastore import packs as P
    labels = ["cv0.12.17.dev571pgfd389e596c0e-c6-g-b4eb56-a21-relax-on-hhs22-50"]
    monkeypatch.setattr(P, "pack_labels", lambda book, src=None, ws=None: labels)
    spec = {"kind": "rerun", "book": "22", "cv": "fd389e596c0ea2dcf2230d17e7220a8902ee972f",
            "output": {"change": "a21-relax-on-hhs22-50", "pack": True}, "ws_glob": "988g25ri0x-*"}
    assert "同名包已存在" in cli._pack_name_taken(spec)
    assert cli._pack_name_taken({**spec, "output": {"change": "a21-relax-off-hhs22-50", "pack": True}}) is None   # 名字不同
    assert cli._pack_name_taken({**spec, "cv": "0" * 40}) is None                                                 # 别的 cv
    assert cli._pack_name_taken({**spec, "output": {"change": "a21-relax-on-hhs22-50", "pack": False}}) is None    # 不存包
    monkeypatch.setattr(P, "pack_labels", lambda *a, **k: (_ for _ in ()).throw(SystemExit("没配")))
    assert cli._pack_name_taken(spec) is None                                                                     # 查不了放过


def test_pack_exists_409_is_terminal():
    from guji_manager.jobs.runner import _is_pack_exists
    m = "CentralError: 409 exists: 包 products/x/19/a/part-000.tgz 已存在，只增不改；换个名字"
    assert _is_pack_exists("push", m)
    assert not _is_pack_exists("base", m) and not _is_pack_exists("push", "连接超时")


def test_base_cv_warn(monkeypatch):
    from guji_manager.jobs import cli as C
    from guji_manager.datastore import packs as P
    monkeypatch.setattr(P, "main_label", lambda b, ws=None: "L")
    monkeypatch.setattr(P, "pack_manifest", lambda b, l, ws=None: {"cv_commit": "92fe0c6a18f5121cc815d224755d0c1922f9f2d9"})
    spec = {"kind": "rerun", "book": "1", "ws_glob": "98y6h42f41-*", "cv": "54a768c96e38b621969e0d386417da79f0792a36", "base": "main", "steps": {"from": "char_decide"}}
    assert "底包可能过期" in C._base_cv_warn(spec)
    assert C._base_cv_warn({**spec, "steps": {"from": "border_detect"}}) is None
    assert C._base_cv_warn({**spec, "cv": "92fe0c6a18f5121cc815d224755d0c1922f9f2d9"}) is None


def test_pack_name_taken_by_version_label(monkeypatch):
    """12-24 三国志 05 #31841：cv 正好在标签上，包名是 cv0.12.24-c…（不带提交号），旧查法漏掉 → 409。"""
    from guji_manager.jobs import cli
    from guji_manager.jobs import submit_light as SL
    from guji_manager.datastore import packs as P
    labels = ["cv0.12.24-c6-g-dc232a-cv2-hekuang-sgz05"]
    monkeypatch.setattr(P, "pack_labels", lambda book, src=None, ws=None: labels)
    monkeypatch.setattr(cli.S, "DB", lambda: (lambda *a, **k: []))
    spec = {"kind": "rerun", "book": "05", "cv": "d2211a942135265e168b01ec30fb71a51ff9093e",
            "output": {"change": "cv2-hekuang-sgz05", "pack": True}, "ws_glob": "988g44mdch-*"}
    monkeypatch.setattr(SL, "exact_tag", lambda c: "v0.12.24")
    assert "同名包已存在" in cli._pack_name_taken(spec)
    monkeypatch.setattr(SL, "exact_tag", lambda c: None)            # 标签之后的提交：包名带 pg，不误拦
    assert cli._pack_name_taken(spec) is None


def test_pack_name_queued(monkeypatch):
    from guji_manager.jobs import cli
    from guji_manager.datastore import packs as P
    monkeypatch.setattr(P, "pack_labels", lambda book, src=None, ws=None: [])
    cv = "d" * 40
    q = [{"id": 31900, "status": "queued", "spec": {"book": "05", "cv": cv, "output": {"change": "x1", "pack": True}}}]
    monkeypatch.setattr(cli.S, "DB", lambda: (lambda *a, **k: q))
    spec = {"kind": "rerun", "book": "05", "cv": cv, "output": {"change": "x1", "pack": True}, "ws_glob": "988g44mdch-*"}
    assert "已有同名单在排队：#31900" in cli._pack_name_taken(spec)
    assert cli._pack_name_taken({**spec, "output": {"change": "x2", "pack": True}}) is None
    monkeypatch.setattr(cli.S, "DB", lambda: (lambda *a, **k: (_ for _ in ()).throw(SystemExit("库连不上"))))
    assert cli._pack_name_taken(spec) is None                         # 查不了放过


def test_spec_ws_repo_name_without_book_id():
    """书仓名带连字符又不带书 id（脉经 mai-jing）：按登记表／ws_glob 认书，不能截仓名首段（01-01 交单被误拦「没有 main 包」）。"""
    from guji_manager.jobs import cli, spec as SP
    for bid, repo in SP.WS_REPOS.items():
        assert cli._spec_ws({"ws_repo": repo, "ws_glob": f"{bid}-*"}) == bid, repo
        assert cli._spec_ws({"ws_repo": repo}) == bid, repo
    assert cli._spec_ws({"ws_repo": "me/some-new-book", "ws_glob": "99k3i35yww-*"}) == "99k3i35yww"
    assert cli._spec_ws({"ws_repo": "guji-workspace/beixing-guben"}) == "988g7gsqhd"
    assert cli._spec_ws({"ws_glob": "siku-zongmu*"}) == "96mid1ogzk"

import ast, pathlib


def test_module_parses():
    p = pathlib.Path(__file__).resolve().parents[1] / "guji_manager" / "ops" / "uid_book_diff.py"
    ast.parse(p.read_text(encoding="utf-8"))


def test_classes_documented():
    p = pathlib.Path(__file__).resolve().parents[1] / "guji_manager" / "ops" / "uid_book_diff.py"
    s = p.read_text(encoding="utf-8")
    for k in ("U_MOVED", "U_RETIRED_REUSED", "LEDGER_ONLY_CELL", "PAGE_BOOK_SHORT_CELL", "FORM_ONLY"):
        assert k in s


def test_git_mode_book_reads_ledger_from_book_repo(tmp_path, monkeypatch):
    """书仓为真源的书：账从书仓稀疏克隆 feedback/uid，不走 guji db pull（01-01、01-02 每日档后汉书、史記、三国志报『已登记为书仓为真源』）。"""
    from guji_manager.datastore import archived, gitmode
    from guji_manager.ops import uid_book_diff as U
    seen = {}

    def fake_copy(ws, root, *, paths=()):
        seen["a"] = (ws, paths)
        (root / ".git").mkdir(parents=True)
        (root / "feedback" / "uid").mkdir(parents=True)
        (root / "feedback" / "uid" / "02.jsonl").write_text("")
        (root / "feedback" / "uid" / "01.jsonl").write_text("")
        return "abc"
    monkeypatch.setattr(archived, "git_books", lambda conn=None: {"wgit"})
    monkeypatch.setattr(gitmode, "lender_copy", fake_copy)
    assert U.list_ledger_vols("wgit", tmp_path) == ["01", "02"]
    assert seen["a"] == ("wgit", ("feedback/uid",))
    assert U.pull_ledger("wgit", "02", tmp_path) == tmp_path / "data" / "main" / "wgit"

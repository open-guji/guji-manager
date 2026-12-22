import ast, pathlib


def test_module_parses():
    p = pathlib.Path(__file__).resolve().parents[1] / "guji_manager" / "ops" / "uid_book_diff.py"
    ast.parse(p.read_text(encoding="utf-8"))


def test_classes_documented():
    p = pathlib.Path(__file__).resolve().parents[1] / "guji_manager" / "ops" / "uid_book_diff.py"
    s = p.read_text(encoding="utf-8")
    for k in ("U_MOVED", "U_RETIRED_REUSED", "LEDGER_ONLY_CELL", "PAGE_BOOK_SHORT_CELL", "FORM_ONLY"):
        assert k in s

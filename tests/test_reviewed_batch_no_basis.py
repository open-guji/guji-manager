"""已复核批登记不许带 ~basis 后缀（GM3 12-28）：查复核时「X~basis」会还原成老批名 X，登记 X~basis 起不了作用，还会让人误以为只放了补依据的格。
要从大批里挑格落，用全新批名登记。"""
from pathlib import Path

from guji_manager import ai_hold as H


def test_registry_file_has_no_basis_suffix():
    f = Path(H.__file__).resolve().parents[1] / "tools" / "dianjiao" / "ai_hold" / "已复核批.tsv"
    bad = [ln.split("\t")[1] for ln in f.read_text(encoding="utf-8").splitlines()
           if ln.strip() and not ln.startswith("#") and len(ln.split("\t")) > 1 and ln.split("\t")[1].endswith("~basis")]
    assert not bad, f"已复核批登记不许带 ~basis（查复核时会还原成老批名，登记无效）：{bad}；要从大批里挑格落，改登全新批名"


def test_reader_ignores_basis_names(tmp_path, monkeypatch):
    f = tmp_path / "已复核批.tsv"
    f.write_text("w1\tX~basis\tA\td\tn\tB\t出处\nw1\tY-new\tA\td\tn\tB\t出处\n", encoding="utf-8")
    monkeypatch.setattr(H, "_REV", f)
    monkeypatch.setattr(H._ahd, "read_text", lambda p: Path(p).read_text(encoding="utf-8"))
    assert H.reviewed_batches("w1") == {"Y-new": "A"}

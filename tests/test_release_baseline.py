"""干净环境基线脚本（tools/dianjiao/release_baseline.py）：读 dataset 分片算放行数／放错数／覆盖率。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "dianjiao"))
import release_baseline as RBL  # noqa: E402


def test_ref_gap_rules():
    items = [{"cell": "1:1:1:1", "lib_cov": 0.98, "lib_margin": 0.05, "top1_correct": True},
             {"cell": "1:1:1:2", "lib_cov": 0.98, "lib_margin": 0.05, "top1_correct": False},
             {"cell": "1:1:1:3", "lib_cov": 0.98, "lib_margin": 0.001, "top1_correct": True},
             {"cell": "1:1:1:4", "lib_cov": 0.5, "lib_margin": 0.3, "top1_correct": True}]
    rows = {r["规则"]: r for r in RBL.score_ref_gap(items)}
    assert rows["现行 C 档（ref_gap 不放）"]["放行"] == 0
    r = rows["库首位θ0.97δ0.02（试案）"]
    assert (r["放行"], r["放对"], r["放错"], r["错格"]) == (2, 1, 1, "1:1:1:2") and r["覆盖率"] == 0.5
    assert rows["库首位θ0.97（试案）"]["放行"] == 3


def test_main_skips_missing(tmp_path, capsys):
    d = tmp_path / "decide-bench" / "ref-gap"
    d.mkdir(parents=True)
    (d / "items.jsonl").write_text(json.dumps({"cell": "1:1:1:1", "lib_cov": 0.99, "lib_margin": 0.1, "top1_correct": True}) + "\n", encoding="utf-8")
    assert RBL.main(["--dataset", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "ref_gap" in out and "千干：没给 --ai-table" in out

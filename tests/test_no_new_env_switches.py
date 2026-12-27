"""新开关准入（GM3 12-27，GM2 定稿 §一.3）：代码里读的 GUJI_* 环境变量只许减少；新加的只能是 env_temp.tsv 里带到期日的临时开关。"""
import csv
import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "guji_manager"
_R = re.compile(r"""["'](GUJI_[A-Z0-9_]+)["']""")


def _names() -> set[str]:
    out: set[str] = set()
    for p in PKG.rglob("*.py"):
        out |= set(_R.findall(p.read_text(encoding="utf-8", errors="replace")))
    return out


def test_env_names_only_shrink_or_temp_with_expiry():
    base = set(json.loads((ROOT / "tests" / "data" / "env_baseline.json").read_text(encoding="utf-8"))["names"])
    temp = {r["名"]: r for r in csv.DictReader(open(ROOT / "tests" / "data" / "env_temp.tsv", encoding="utf-8"), delimiter="\t")}
    new = sorted(_names() - base)
    bad = []
    for n in new:
        r = temp.get(n)
        if not r or not all((r.get(k) or "").strip() for k in ("原因", "负责人", "到期", "对应性质或例外")):
            bad.append(f"{n}：新增环境变量没登记（env_temp.tsv 要写 原因、负责人、到期、对应性质或例外）；常规做法是书性质＋规则表或例外登记，不加 env")
        elif r["到期"] < date.today().isoformat():
            bad.append(f"{n}：临时开关已过期（{r['到期']}），删掉或写明续期出处")
    assert not bad, "\n".join(bad)


def test_temp_register_has_no_stale_rows():
    temp = list(csv.DictReader(open(ROOT / "tests" / "data" / "env_temp.tsv", encoding="utf-8"), delimiter="\t"))
    names = _names()
    assert not [r["名"] for r in temp if r["名"] not in names], "env_temp.tsv 里有代码里已没有的名字，删行"

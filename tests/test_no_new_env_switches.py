"""新开关准入（GM3 12-27）：代码里新出现的 GUJI_* 环境变量名必须登记在 tests/data/env_baseline.json 的 allow_new（带理由、到期日、对应性质或例外），否则红。基线里的名字只许删不许加。"""
import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "guji_manager"
_R = re.compile(r"""["'](GUJI_[A-Z0-9_]+)["']""")


def test_env_switches_only_shrink():
    cfg = json.loads((ROOT / "tests" / "data" / "env_baseline.json").read_text(encoding="utf-8"))
    base, allow = set(cfg["names"]) | set(cfg.get("retired") or []), cfg.get("allow_new") or {}
    found: set = set()
    for p in PKG.rglob("*.py"):
        found |= set(_R.findall(p.read_text(encoding="utf-8", errors="replace")))
    new = sorted(found - base)
    bad = []
    for n in new:
        a = allow.get(n)
        if not (a and a.get("reason") and a.get("expires") and a.get("maps_to")):
            bad.append(n)
        elif a["expires"] < date.today().isoformat():
            bad.append(f"{n}（allow_new 已过期 {a['expires']}）")
    assert not bad, "新增了环境变量开关（要有 reason、expires、maps_to＝对应性质/例外登记）：" + ", ".join(bad)

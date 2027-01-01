"""启动时扫已退役变量名（GM3 12-28）：清单随包、与 env_registry 的 retired 一致、只返回名字不返回值。"""
import json
from pathlib import Path

from guji_manager import retired_env as R


def test_scan_names_only_and_values_conditional():
    env = {"GUJI_SWAP_PAGE_WAIVE": "秘密理由", "GUJI_AI_HOLD_GUARD": "on", "GUJI_BOX_GATE": "0",
           "GUJI_NO_SRCREV_CHECK": "1", "GUJI_LAND_STOP": "off", "GUJI_OTHER": "x"}
    hit = R.scan(env)
    assert hit == sorted(["GUJI_SWAP_PAGE_WAIVE", "GUJI_BOX_GATE", "GUJI_NO_SRCREV_CHECK", "GUJI_LAND_STOP"])
    assert "秘密理由" not in " ".join(hit)
    assert R.scan({"GUJI_AI_HOLD_GUARD": "on"}) == []


def test_scan_never_raises():
    class Bad(dict):
        def get(self, *a, **k):
            raise RuntimeError("x")
    assert R.scan(Bad()) == []


def test_startup_note_prints_names_only(capsys):
    import os
    os.environ["GUJI_SWAP_PAGE_WAIVE"] = "理由XYZ"
    try:
        R.startup_note()
    finally:
        del os.environ["GUJI_SWAP_PAGE_WAIVE"]
    err = capsys.readouterr().err
    assert "GUJI_SWAP_PAGE_WAIVE" in err and "理由XYZ" not in err


def test_list_matches_env_registry_retired():
    reg = json.loads((Path(__file__).parent / "data" / "env_registry.json").read_text(encoding="utf-8"))
    allnames = set(R.RETIRED_ANY) | set(R.RETIRED_OFF) | set(R.RETIRED_ON)
    assert set(reg["retired"]) <= allnames, sorted(set(reg["retired"]) - allnames)


#: 新建的豁免门（从来没有过对应的环境变量，不是退役的旧变量）；新增要在这里登记并说明
NEW_GATES = frozenset({"blank_regress_waive", "r1_unchecked", "swap_image_waive", "archive_lender_ok", "gitreg_check_ok"})


def test_waive_gates_in_code_are_listed():
    import re
    pkg = Path(__file__).resolve().parent.parent / "guji_manager"
    allnames = set(R.RETIRED_ANY) | set(R.RETIRED_OFF) | set(R.RETIRED_ON)
    miss = set()
    for p in pkg.rglob("*.py"):
        for m in re.finditer(r"""_waive(?:_on)?\.?(?:on|reason|add|internal)?\(\s*["']([a-z0-9_]+)["']""", p.read_text(encoding="utf-8", errors="replace")):
            n = "GUJI_" + m.group(1).upper()
            if n not in allnames and not m.group(1).startswith(("test",)) and m.group(1) not in NEW_GATES:
                miss.add(n)
    assert not miss, sorted(miss)


def test_reject_calls_in_code_are_listed():
    import re
    pkg = Path(__file__).resolve().parent.parent / "guji_manager"
    allnames = set(R.RETIRED_ANY) | set(R.RETIRED_OFF) | set(R.RETIRED_ON)
    found = set()
    for p in pkg.rglob("*.py"):
        found |= set(re.findall(r"""(?:_reject_env|reject)\(\s*["'](GUJI_[A-Z0-9_]+)""", p.read_text(encoding="utf-8", errors="replace")))
    assert found <= allnames, sorted(found - allnames)

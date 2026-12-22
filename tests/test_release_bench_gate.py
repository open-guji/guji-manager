"""release_bench 进 CI：现行放行规则（v1213）在金标上放了多少、放错多少，错数比基线多就红（GM3 12-22，协调者令）。

触发：放行规则（collect.release_tier／majority／一致闸）、形近字组表、金标种子（release_bench/*-seed.tsv）一变，这条测试就会比对。
基线在 tools/dianjiao/release_bench/baseline.json。放错变少或金标变了，同一次提交里改基线并写原因；变多不许改基线盖过去。
"""
import glob
import importlib.util
import json
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parents[1] / "tools" / "dianjiao"


def _rb():
    spec = importlib.util.spec_from_file_location("release_bench", BENCH / "release_bench.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run(rule):
    from guji_manager import collect as CO
    rb = _rb()
    groups = CO.near_group_mates()
    if not groups:
        pytest.fail("读不到 cv 形近字组表：G 档不生效，release_bench 结果不可信（CI 须装 cv，同 test_cand_guard_negative）")
    files = sorted(glob.glob(str(BENCH / "release_bench" / "*-seed.tsv"))) + sorted(glob.glob(str(BENCH / "release_bench" / "*补充*.tsv")))
    seen = {}
    for c in rb.load_cases(files):
        seen.setdefault(c["id"], c)
    same = rb.mk_same(rb.load_equiv())
    scored = [c for c in seen.values() if c.get("truth")]
    released = [c for c in scored if rb.decide(rule, c, same, groups)]
    wrong = [c for c in released if not same(c["ai"], c["truth"])]
    return released, wrong


@pytest.mark.parametrize("rule", ["v1213", "v1213h"])
def test_release_bench_not_worse_than_baseline(rule):
    """v1213＝旧口径对照；v1213h＝CI 量的真实路径（叠上今天已进代码的全部拦）。放错比基线多＝红；放行少一成以上＝红。"""
    base = json.loads((BENCH / "release_bench" / "baseline.json").read_text(encoding="utf-8"))["rules"][rule]
    released, wrong = _run(rule)
    cells = sorted(c["cell"] for c in wrong)
    assert len(wrong) <= base["wrong"], (
        f"release_bench {rule} 放错 {len(wrong)} 格，比基线 {base['wrong']} 多；多出的：{sorted(set(cells) - set(base['wrong_cells']))}。"
        "放行规则或金标变坏了（新拦坏了也会在这里红），不要改基线盖过去。")
    assert len(released) >= base["released"] * 0.9, f"{rule} 放行数 {len(released)} 比基线 {base['released']} 少了一成以上：覆盖率降了，要说明原因后改基线"

"""read_progress：键合规、标签、行格式（不连库）。"""
import re
from types import SimpleNamespace as S

from guji_manager.eval.read_progress import rows


def test_rows_keys_valid_and_sorted():
    stats = {("read_3a", "same_rate"): S(value=0.5, unit="rate", text="", detail=None),
             ("read_final", "p_src.near:cnn_small:gong@1"): S(value=0.1, unit="rate", text="", detail=None),
             ("read_3b", "trigger_rate.jys"): S(value=0.02, unit="rate", text="", detail=None)}
    rs = rows(stats, "96mid1ogzk", "01")
    assert len(rs) == 3
    for r in rs:
        assert re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", r[3]), r[3]
        assert r[0] == "96mid1ogzk" and r[1] == "01"
    assert [r[2] for r in rs] == ["read_3a", "read_3b", "read_final"]
    assert rs[1][4] == "触发格占比·jys"


def test_rows_skip_unmeasured():
    """分母为 0、缺产物的键（value 空、无文字）不写空行（CV3 12-22）。"""
    stats = {("read_3a", "ref_disagree_rate"): S(value=None, unit="rate", text="", detail=None),
             ("read_3a", "same_rate"): S(value=0.5, unit="rate", text="", detail=None)}
    assert [r[3] for r in rows(stats, "99k3i35yww", "4")] == ["same_rate"]

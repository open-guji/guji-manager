"""排除名单清空旧字检查（三国志 15 册 col1「欽定四庫全書」整列被 banxin2 规则排掉）。"""
from guji_manager import waive as _waive
import json

from guji_manager.swap import excluded_check as EX


def _products(tmp_path, excl_ids, why="pipeline:not_text"):
    cd = tmp_path / "char_decide"
    cd.mkdir(parents=True, exist_ok=True)
    chars = [{"id": f"15:179:1:{i}", "admit": i not in excl_ids, "doubts": [] if i not in excl_ids else ["excluded"],
              "evidence": {"excluded": why} if i in excl_ids else {}} for i in range(1, 7)]
    (cd / "p0179.json").write_text(json.dumps({"char_decide": {"columns": [{"chars": chars}]}}), encoding="utf-8")
    return tmp_path


def _rows(chars, nc=""):
    return [dict(old=f"179:1:{i + 1}", new="", oc=c, nc=nc, kind="删" if not nc else "同格") for i, c in enumerate(chars)]


def test_excluded_column_hit_and_summarized(tmp_path, monkeypatch):
    ex = EX.load_excluded(_products(tmp_path, {1, 2, 3, 4, 5, 6}))
    assert len(ex) == 6 and "179:1:1" in ex
    g = EX.excluded_lost(_rows("欽定四庫全書"), ex)
    assert list(g) == [(179, 1)] and len(g[(179, 1)]["cells"]) == 6 and g[(179, 1)]["chars"] == "欽定四庫全書"
    _waive.revoke(monkeypatch, "swap_excluded_ok")
    bad, ok, hum = EX.summarize(g)
    assert len(bad) == 1 and "pipeline:not_text" in bad[0] and not ok
    _waive.grant(monkeypatch, "swap_excluded_ok", "179:1=卷首大字题已改名单重算")
    bad, ok, hum = EX.summarize(g)
    assert not bad and len(ok) == 1


def test_not_hit_when_new_char_present_or_human_exclusion_or_not_excluded(tmp_path):
    ex = EX.load_excluded(_products(tmp_path, {1, 2, 3, 4, 5, 6}))
    assert EX.excluded_lost(_rows("欽定四庫全書", nc="X"), ex) == {}            # 新包有字：不算
    assert EX.excluded_lost(_rows("□□□□□□"), ex) == {}                         # 旧书文本来就没字
    assert EX.excluded_lost(_rows("欽定四庫全書"), {}) == {}                    # 新包没排：不算
    sub = tmp_path / "x"
    assert len(EX.load_excluded(_products(sub, {1, 2}, why="human:排除"))) == 2  # 人排的也读进来（单列提示，不拦）
    assert len(EX.load_excluded(_products(tmp_path / "y", {1, 2}))) == 2        # 只排 2 格：只报那 2 格
    assert len(EX.excluded_lost(_rows("欽定四庫全書"), EX.load_excluded(tmp_path / "y"))[(179, 1)]["cells"]) == 2


def test_human_exclusion_listed_apart_not_blocked(tmp_path):
    """史記／全唐文人点的「无法识别／破损」排除：旧书文有字时单列提示，不进拦下清单。"""
    ex = EX.load_excluded(_products(tmp_path, {1, 2}, why="human:figure"))
    assert len(ex) == 2
    bad, ok, hum = EX.summarize(EX.excluded_lost(_rows("欽定四庫全書"), ex))
    assert not bad and not ok and len(hum) == 1

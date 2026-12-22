"""缺模型不当基线（CV3 12-22：殿本 read-final 缺数据目录别名，book_knn 被静默跳过）。"""
import json

import pytest

from guji_manager.bench import baseline, publish


def test_untrusted_missing_nonempty():
    why = baseline.untrusted_reason({"env": {"models": {"missing": ["book_knn"]}}, "metrics": {}})
    assert why and "缺模型" in why and "book_knn" in why


def test_untrusted_missing_model_count():
    why = baseline.untrusted_reason({"metrics": {"missing_model": 2}})
    assert why and "缺模型" in why


def test_untrusted_clean():
    assert baseline.untrusted_reason({"env": {"models": {"missing": []}}, "metrics": {"missing_model": 0}}) is None
    assert baseline.untrusted_reason({"metrics": {}}) is None


def _row(result, baseline_flag=True):
    return {"baseline": 1 if baseline_flag else 0, "result": json.dumps(result)}


def test_publish_baseline_rejects_missing():
    with pytest.raises(ValueError, match="缺模型"):
        publish._check_baseline_trust(_row({"env": {"models": {"missing": ["x"]}}, "metrics": {}}))
    with pytest.raises(ValueError, match="缺模型"):
        publish._check_baseline_trust(_row({"metrics": {"missing_model": 1}}))


def test_publish_baseline_allows_clean_and_non_baseline():
    publish._check_baseline_trust(_row({"env": {"models": {"missing": []}}, "metrics": {"missing_model": 0}}))
    publish._check_baseline_trust(_row({"metrics": {"missing_model": 3}}, baseline_flag=False))   # 非基线发布不拦


def test_skip_runs_only_dian():
    assert baseline.SKIP_RUNS == {"read-final/96mid1ogzk/20261222-075227-1a9e6a45"}

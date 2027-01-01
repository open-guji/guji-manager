"""git 模式书落字前核本机决定缓存：缺中心库人裁、或问不到中心库，一律拒落（2027-01-01 康熙 03 人裁「增」被读者票「増」盖掉）。"""
import json

import pytest

from guji_manager import decisions_guard as DG


class FakeClient:
    def __init__(self, rows, boom=False):
        self.rows, self.boom = rows, boom

    def rows_page(self, ws, *, since_seq=0, level=None, book=None, limit=1000, cache=False):
        if self.boom:
            raise OSError("D1 down")
        return [r for r in self.rows if r["level"] == level and r["book"] == book], 1, False


def _repo(tmp_path, git=True):
    (tmp_path / "workspace.yaml").write_text("id: 988mhdsvsz\n" + ("storage: git\n" if git else ""))
    return tmp_path


def _cache(repo, rows):
    d = repo / "feedback" / "decisions"
    d.mkdir(parents=True)
    (d / "03.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")


HUMAN = {"id": "evt_human_zeng", "book": "03", "level": "human", "value": "增", "cell_key": "03:17:8:15b", "kind": "confirm"}


def test_stale_cache_is_refused(tmp_path):
    repo = _repo(tmp_path)
    with pytest.raises(DG.DecisionsStale) as e:
        DG.check(repo, "03", client=FakeClient([HUMAN]))            # 书仓里没有决定缓存：康熙 03 的 9 格就是这样被票盖掉
    assert "缺 1 条" in str(e.value)


def test_cache_with_all_central_human_rows_passes(tmp_path):
    repo = _repo(tmp_path)
    _cache(repo, [HUMAN, {"id": "vote1", "book": "03", "level": "reader", "value": "増"}])
    DG.check(repo, "03", client=FakeClient([HUMAN]))


def test_central_unreachable_refuses_not_treated_as_none(tmp_path):
    repo = _repo(tmp_path)
    _cache(repo, [HUMAN])
    with pytest.raises(DG.DecisionsStale) as e:
        DG.check(repo, "03", client=FakeClient([HUMAN], boom=True))
    assert "问不到中心库" in str(e.value)


def test_non_git_book_is_not_checked(tmp_path):
    DG.check(_repo(tmp_path, git=False), "03", client=FakeClient([HUMAN], boom=True))

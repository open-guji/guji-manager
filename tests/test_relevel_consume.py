"""新行认旧号（payload.relevel_of）：旧号各消费者已记账的，新号替它记；旧号没记的不替；幂等；漏消费报告不算漏。"""
from types import SimpleNamespace as NS

from guji_manager.feedback.relevel_consume import carried_ids, carry, pairs


class Log:
    def __init__(self, evs, consumed):
        self.evs, self.c, self.marks = evs, {k: set(v) for k, v in consumed.items()}, []

    def iter_all(self): return iter(self.evs)
    def consumers(self): return sorted(self.c)
    def consumed_ids(self, c): return frozenset(self.c.get(c, ()))

    def mark_consumed(self, c, events, note=""):
        evs = [e for e in events if e.id not in self.c[c]]
        self.c[c] |= {e.id for e in evs}
        self.marks.append((c, [e.id for e in evs], note))
        return len(evs)


def _evs():
    return [NS(id="old1", payload={}), NS(id="old2", payload={}),
            NS(id="new1", payload={"relevel_of": "old1"}), NS(id="new2", payload={"relevel_of": "old2"}),
            NS(id="plain", payload={})]


def test_pairs_only_relevel_rows():
    assert [(e.id, o) for e, o in pairs(_evs())] == [("new1", "old1"), ("new2", "old2")]


def test_carry_only_where_old_consumed_and_idempotent():
    log = Log(_evs(), {"glyphdb_admit": {"old1", "old2"}, "product_invalidate": {"old1"}, "crop_exclude": set()})
    assert carry(log, dry_run=True) == {"glyphdb_admit": 2, "product_invalidate": 1}
    assert not log.marks                                  # 演练不写
    assert carry(log) == {"glyphdb_admit": 2, "product_invalidate": 1}
    assert log.c["product_invalidate"] == {"old1", "new1"} and log.c["crop_exclude"] == set()
    assert all(n == "relevel_of 承接" for _, _, n in log.marks)
    assert carry(log) == {}                               # 再跑 0 条


def test_carried_ids_for_report():
    log = Log(_evs(), {"glyphdb_admit": {"old1"}})
    assert carried_ids(log, _evs(), "glyphdb_admit") == {"new1"}

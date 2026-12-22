"""收轮检查：只有左行的夹注段（cv 列旗 jiazhu_left_solo）不记漏半格；没旗、右行整段丢了的仍要报。"""
from types import SimpleNamespace as NS

from guji_manager.eval import round_check as RC


def test_parse_left_solo():
    assert RC.parse_left_solo(["x", "jiazhu_left_solo:9-18", "jiazhu_left_solo:22-23", "jiazhu_left_solo:5-2"]) \
        == [(9, 18), (22, 23)]
    assert RC.parse_left_solo(None) == []


def test_is_left_solo_seg():
    r = [(9, 18)]
    assert RC.is_left_solo_seg(r, [9, 10, 18], 0, 5)
    assert not RC.is_left_solo_seg(None, [9, 10], 0, 5)          # 没旗：右行整段丢了，照报
    assert not RC.is_left_solo_seg(r, [9, 19], 0, 5)             # 有一格出了旗标段：不是整段都只左行，照报
    assert not RC.is_left_solo_seg(r, [9, 10], 3, 5)             # 右行有格：走原来的差>1 规则
    assert not RC.is_left_solo_seg(r, [9, 10], 0, 0)


class _Store:
    def __init__(self, flags):
        self.flags = flags

    def read(self, book, step, pk, name):
        return NS(columns=[NS(col=2, flags=self.flags), NS(col=3, flags=[])])


def test_left_solo_cols_reads_flag():
    assert RC._left_solo_cols(_Store(["jiazhu_left_solo:1-9"]), "b", "p0001") == {2: [(1, 9)]}
    assert RC._left_solo_cols(_Store([]), "b", "p0001") == {}


def test_left_solo_cols_tolerates_missing_product():
    class Bad:
        def read(self, *a):
            raise KeyError("x")
    assert RC._left_solo_cols(Bad(), "b", "p0001") == {}


def _run(monkeypatch, flags, n_a, n_b):
    """一页一列一段夹注：n_a 个 a 格、n_b 个 b 格，整理本全覆盖；返回 jiazhu_rates 的 n_lost。"""
    from guji_manager.gold import v2_align

    def ch(slot, sub):
        return NS(id=f"b:1:2:{slot}{sub}", slot=slot, sub=sub, char="字", admit=True, doubts=[], channel="x")
    chars = [ch(i + 1, "a") for i in range(n_a)] + [ch(i + 1, "b") for i in range(n_b)]
    page = NS(columns=[NS(col=2, chars=chars)])
    monkeypatch.setattr(RC, "read_decide", lambda st, book, pk: page)
    monkeypatch.setattr(v2_align, "align_book",
                        lambda book, pages, st: [NS(anchored=True, chars=[NS(id=c.id) for c in chars])])

    class St:
        def read(self, book, step, pk, name):
            return NS(columns=[NS(col=2, flags=flags)])
    return RC.jiazhu_rates("b", [1], store=St())["n_lost"]


def test_jiazhu_rates_left_solo_not_lost(monkeypatch):
    assert _run(monkeypatch, ["jiazhu_left_solo:1-6"], 0, 6) == 0
    assert _run(monkeypatch, ["jiazhu_left_solo:1-3"], 0, 6) == 1      # 旗只盖前三格，整段不都在旗内，照报


def test_jiazhu_rates_right_row_dropped_still_lost(monkeypatch):
    assert _run(monkeypatch, [], 0, 6) == 1                    # 没旗：右行整段丢了，照报
    assert _run(monkeypatch, [], 6, 6) == 0                    # 正常双行不报

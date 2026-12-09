from guji_manager.render import guji_markdown as g
import dataclasses


def test_bare_jiazhu_kind_rendered_as_pair(monkeypatch):
    """人钉列 kind=jiazhu＋sub a/b 也要出 <a|b>。"""
    from guji_manager._cv import SlotRec
    import inspect
    fields = {f.name for f in dataclasses.fields(SlotRec)}
    base = {f.name: None for f in dataclasses.fields(SlotRec)}
    def rec(slot, sub, ch):
        d = dict(base); d.update(col=1, slot=slot, sub=sub, kind="jiazhu", char=ch, excluded=False)
        for k in ("doubts",):
            if k in fields: d[k] = []
        return SlotRec(**{k: v for k, v in d.items() if k in fields})
    slots = [rec(1, "a", "甲"), rec(2, "a", "乙"), rec(1, "b", "丙"), rec(2, "b", "丁")]
    fixed = g.normalize_bare_jiazhu(slots)
    out = g.render_column(fixed, 0, 0, None)
    assert "<甲乙|丙丁>" in out

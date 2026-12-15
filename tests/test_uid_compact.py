"""字格身份账压缩（uid/compact.py）：读者看到的东西压缩前后一样。"""
from guji_manager.uid import compact as C
from guji_manager.uid.booktext import required
from guji_manager.uid.ledger import Ledger, make_line, verify

B = "vol31"


def row(page, sha, umap, *, ts, src="advance", lineage=None, view=None, for_sha=None):
    d = make_line(B, page, sha, umap, lineage=lineage, src=src, ts=ts, by="t")
    if view:
        d["view"] = view
        d["for_sha"] = for_sha
        d["id"] += "-v"
    return d


def build():
    led = Ledger(B, None, [])      # type: ignore[arg-type]
    led.lines = [
        row(1, None, {f"{B}:1:1:1": 1, f"{B}:1:1:2": 2}, ts="2026-11-01T00:00:00Z", src="init"),
        row(1, "s1+a", {f"{B}:1:1:1": 1, f"{B}:1:1:2": 2}, ts="2026-11-02T00:00:00Z"),
        row(1, "s1+b", {f"{B}:1:1:1": 1, f"{B}:1:1:2": 2}, ts="2026-11-03T00:00:00Z"),
        row(1, "s1@alt1+b", {f"{B}:1:1:1": 1, f"{B}:1:1:2": 2}, ts="2026-11-03T00:00:01Z", view="alt_cand", for_sha="s1+b"),
        row(1, "s1@alt2+b", {f"{B}:1:1:1": 1}, ts="2026-11-03T00:00:02Z", view="alt_cand", for_sha="s1+OLD"),
        row(2, "s2+a", {f"{B}:2:1:1": 3, f"{B}:2:1:2": 4}, ts="2026-11-02T00:00:00Z"),
        row(2, "s2+b", {f"{B}:2:1:1": 3, f"{B}:2:1:2": 5}, ts="2026-11-04T00:00:00Z",
            lineage=[{"u": 4, "gone": True}, {"u": 5, "new": True}]),
        {**row(0, None, {}, ts="2026-11-05T00:00:00Z", src="sync"), "label": "pkg1"},
    ]
    return led


def test_compact_keeps_readers_view():
    old = build()
    new = Ledger(B, None, list(build().lines))   # type: ignore[arg-type]
    rep = C.compact(new)
    assert rep["rows"][0] == 8 and rep["rows"][1] == 4          # p1 末行、view 一条、p2 末行、汇总
    assert C.check_equivalent(old, new) == []
    assert verify(new) == []
    assert new.u_max() == 5 and set(new.retired()) == {4}
    assert new.lines[-1]["ts"] == "2026-11-05T00:00:00Z"        # 自检按最晚 ts 判断，不能变早
    assert new.by_sha(1, "s1@alt1+b") is not None               # cv 查别名行照常
    assert new.by_sha(1, "s1+a") is None                        # 老切分没了
    assert new.page_pair(2)[0] is None


def test_compact_idempotent_and_revive():
    old = build()
    old.lines.append(row(2, "s2+c", {f"{B}:2:1:1": 3, f"{B}:2:1:2": 4, f"{B}:2:1:3": 5}, ts="2026-11-06T00:00:00Z",
                         lineage=[{"u": 4, "revived": True}, {"u": 5, "gone": True}]))
    new = Ledger(B, None, list(old.lines))   # type: ignore[arg-type]
    C.compact(new)
    assert C.check_equivalent(old, new) == []
    assert set(new.retired()) == {5}
    again = Ledger(B, None, list(new.lines))   # type: ignore[arg-type]
    C.compact(again)
    assert len(again.lines) == len(new.lines)
    assert C.check_equivalent(new, again) == [] and again.retired() == new.retired()


def test_compact_marks_book_text_origin():
    led = build()
    assert required(led)
    new = Ledger(B, None, list(build().lines))   # type: ignore[arg-type]
    C.compact(new)
    assert not any(d.get("src") == "init" for d in new.lines) and required(new)


def test_equivalence_check_catches_lost_retired():
    old = build()
    new = Ledger(B, None, list(build().lines))   # type: ignore[arg-type]
    C.compact(new)
    for d in new.lines:
        d["lineage"] = []
    assert any("作废号" in e for e in C.check_equivalent(old, new))


def test_slim_drops_chars_and_lineage_keeps_retired():
    old = build()
    for d in old.lines:
        d["chars"] = {k: "字" for k in d["map"]}
    new = Ledger(B, None, [dict(d) for d in old.lines])   # type: ignore[arg-type]
    C.compact(new, slim=True)
    assert C.check_equivalent(old, new) == [] and verify(new) == []
    assert all("chars" not in d for d in new.lines) and set(new.retired()) == {4}
    assert all(d["lineage"] == [] for d in new.lines[:-1])

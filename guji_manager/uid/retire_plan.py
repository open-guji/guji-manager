"""`guji uid retire-plan`：按现行 main 包重算「要退的号」，剔掉还在用、还有人挂着的，出名单；缺省只干跑（GM2 12-23，康熙 03 空号善后）。

数据来源：advance 干跑（账现行号 vs 现行 main 包切分）给 gone_u／into_u；排除：
- 书文在用（book-text 格上还是这个 u）——退了会让书文号变作废号；
- 有人挂着：本机 feedback 里的决定（decisions）、未关待审条目、事件锚（人裁／钉）按 u 引用它。
**刻例（字形库实例）本机没有按 u 的索引，没核**：写之前要人核完加 ``--glyph-checked``。
只标 gone（账只增不改），写前备份账文件，写后 verify；推中心库另跑 ``guji db push --only``。清单外还有要退的（into／退页／叠格并回）、
或有被挡住的号，``--write`` 一律不写（要先人看）。"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path


def classify(gone: list[int], bt_us: set[int], refs: dict[str, set[int]]) -> dict:
    """纯函数。→ {"可退": [u], "保留": {u: [理由]}}。"""
    keep: dict[int, list[str]] = {}
    for u in gone:
        why = []
        if u in bt_us:
            why.append("书文在用")
        for name, s in refs.items():
            if u in s:
                why.append(name)
        if why:
            keep[u] = why
    return {"可退": [u for u in gone if u not in keep], "保留": keep}


def _names(book: str) -> list[str]:
    b = str(book)
    return list(dict.fromkeys([b, b.zfill(2), b.zfill(3), b.lstrip("0") or "0"]))


def collect_refs(book: str, ws_root: Path) -> tuple[dict[str, set[int]], list[str]]:
    """本机 feedback 里按 u 挂着的：{类别: u 集合}，另返回没读到的来源说明。"""
    fb = ws_root / "feedback"
    refs: dict[str, set[int]] = {"决定": set(), "待审": set(), "事件锚": set()}
    notes: list[str] = []
    for n in _names(book):
        p = fb / "decisions" / f"{n}.jsonl"
        if p.exists():
            for ln in p.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    u = json.loads(ln).get("u")
                    if isinstance(u, int):
                        refs["决定"].add(u)
    seen = False
    for p in (fb / "lists" / "pending").glob("*/*.items.jsonl") if (fb / "lists" / "pending").is_dir() else []:
        if p.name.split(".")[0] not in _names(book):
            continue
        seen = True
        latest: dict[str, dict] = {}
        for ln in p.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                it = json.loads(ln)
                if it["id"] not in latest or it.get("ver", 0) >= latest[it["id"]].get("ver", 0):
                    latest[it["id"]] = it
        refs["待审"] |= {it["u"] for it in latest.values() if it.get("state") != "closed" and isinstance(it.get("u"), int)}
    if not seen:
        notes.append("没读到待审条目文件（先 guji db pull --only feedback/lists/）")
    if not (fb / "decisions").is_dir():
        notes.append("没读到决定（先 guji db pull --only feedback/decisions/）")
    try:
        from .._cv import EventLog
        for e in EventLog().iter_all(raw=True):
            a = (getattr(e.target, "anchor", None) or {})
            if isinstance(a.get("u"), int) and str(e.target.key).split(":", 1)[0] in _names(book):
                refs["事件锚"].add(a["u"])
    except Exception as ex:  # noqa: BLE001
        notes.append(f"事件锚没读到（{type(ex).__name__}）")
    return refs, notes


def plan(book: str, store, ws_root: Path, label: str | None = None) -> dict:
    from . import advance
    from . import booktext as BT
    dry = advance(book, store, src="retire-plan", label=label, dry_run=True)
    gone = sorted({int(x["u"]) if isinstance(x, dict) else int(x) for x in dry.get("gone_u") or []})
    bt = BT.load(book)
    bt_us = {u for cs in bt.cells.values() for u, _, _ in cs} if bt else set()
    refs, notes = collect_refs(book, ws_root)
    cl = classify(gone, bt_us, refs)
    return {"book": book, "label": label, "gone_u": len(gone), "into_u": len(dry.get("into_u") or []),
            "reverted_pages": list(dry.get("reverted_pages") or []), "stack_pages": list(dry.get("stack_pages") or []),
            "book_text": bool(bt), "notes": notes, **cl, "_dry": dry}


def backup(path: Path) -> Path:
    bak = path.with_name(path.name + f".bak-retire-{time.strftime('%Y%m%dT%H%M%S')}")
    shutil.copy2(path, bak)
    return bak

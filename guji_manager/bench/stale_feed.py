"""评测陈旧：只认 CV0 每天推的判定（接入契约第 4 节），本包不另算（协调者／CV0 12-22）。

读 ai-team 仓 `domain/CV/CV0/metrics/YYYY-MM-DD.jsonl` 里最新一份的 `BOOK.<册>.ALL.BENCH.<族>_STALE` 行：
value 0＝ok、1＝黄、2＝红；无基线 value 为 null 且 detail.nobase。读不到文件或没有这一行＝**未知**（None），不当「新鲜」。
族＝CUT／DEC／LAY／READ；评测名→族：cut-*→CUT、decide*→DEC、layout→LAY、read-*→READ，别的评测不在 CV0 的判定里（None）。
仓位置：环境 GUJI_AI_TEAM_DIR，缺省 /home/user/ai-team。"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}\.jsonl$")


def family_of(bench: str) -> str | None:
    b = bench or ""
    if b.startswith("cut-"):
        return "CUT"
    if b.startswith("decide"):
        return "DEC"
    if b == "layout" or b.startswith("layout-"):
        return "LAY"
    if b.startswith("read-"):
        return "READ"
    return None


def feed_file(root: str | Path | None = None) -> Path | None:
    base = Path(root or os.environ.get("GUJI_AI_TEAM_DIR") or "/home/user/ai-team") / "domain" / "CV" / "CV0" / "metrics"
    try:
        fs = sorted(p for p in base.iterdir() if _DAY.match(p.name))
    except OSError:
        return None
    return fs[-1] if fs else None


def load(root: str | Path | None = None) -> dict[tuple[str, str], dict] | None:
    """{(册, 族): {"stale": 0/1/2/None, "nobase": bool, "ts": ...}}；文件读不到返回 None（＝未知）。"""
    f = feed_file(root)
    if f is None:
        return None
    out: dict[tuple[str, str], dict] = {}
    try:
        for ln in f.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            m = re.fullmatch(r"BOOK\.([^.]+)\.ALL\.BENCH\.([A-Z]+)_STALE", str(r.get("tag") or ""))
            if not m:
                continue
            k = (m.group(1), m.group(2))
            if k in out and str(out[k]["ts"]) > str(r.get("ts") or ""):
                continue
            v = r.get("value")
            out[k] = {"stale": int(v) if isinstance(v, (int, float)) else None,
                      "nobase": bool((r.get("detail") or {}).get("nobase")), "ts": r.get("ts") or ""}
    except OSError:
        return None
    return out


def stale_of(feed: dict | None, book: str, bench: str) -> int | None:
    """这本书这个评测族现在的陈旧等级：0 ok／1 黄／2 红；未知（读不到、没这一行、无基线、族不在判定里）＝None。"""
    fam = family_of(bench)
    if feed is None or fam is None:
        return None
    return (feed.get((book, fam)) or {}).get("stale")

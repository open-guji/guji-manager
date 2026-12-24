"""列首缺字（口径 F）的统一汇报：收尾检查、换包干跑、标 main 前共用同一个函数，同一行输出（GM2 12-24，进告警数、只告警不拦）。

``head_gap_check(char, ws, vol)`` 返回 {checked, why, n_gap（缺字）, n_doubt（疑漏切）, suppressed, hits}；
没有参校本或锚点不足：``checked=False``，``head_gap_line`` 印「未核（原因）」，**不是 0**。
参校本从工作区数据目录的 ``corpus/*_wyg_daizhige.txt`` 取，没有再试 book-text 的 wyg-cd 版本（同 ``missing_columns.load_ref``）。
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def _data_root() -> str:
    for v in ("GUJI_DATA_HOME",):
        if os.environ.get(v):
            return str(Path(os.environ[v]) / "main")
    return str(Path.home() / ".guji-data" / "main")


def _flatten(doc: dict) -> tuple[str, list, dict]:
    s, where, meta = [], [], {}
    for p in doc.get("pages", []):
        for c in p.get("columns", []):
            if c.get("lead_blank"):
                meta[(p["page"], c["col"])] = c["lead_blank"]
            for x in c.get("cells", []):
                for k in (x.get("c") or ""):
                    s.append(k)
                    where.append((p["page"], c["col"]))
    return "".join(s), where, meta


def head_gap_check(char, ws: str, vol: str, *, data: str | None = None, bt: str | None = None) -> dict:
    """``char``：char.json 的路径或已解析的 dict。出错一律当「未核」（写明原因），不抛、不当 0。"""
    from . import missing_columns as MC
    try:
        doc = char if isinstance(char, dict) else json.loads(Path(char).read_text(encoding="utf-8"))
        s, where, meta = _flatten(doc)
        R = MC.load_ref(data or _data_root(), ws, bt)
        r = MC.check_head(s, where, R, meta, MC.head_allow(ws, vol))
    except Exception as e:                     # noqa: BLE001
        return {"checked": False, "why": f"{type(e).__name__}: {e}", "n_gap": 0, "n_doubt": 0, "suppressed": {}, "hits": []}
    hits = r.get("hits") or []
    return {"checked": r["checked"], "why": r.get("why", ""), "n_gap": sum(1 for h in hits if h.get("kind") == "缺字"),
            "n_doubt": sum(1 for h in hits if h.get("kind") == "疑漏切"), "suppressed": r.get("suppressed") or {}, "hits": hits}


def head_gap_line(r: dict, limit: int = 8) -> str:
    """一行汇报。未核印原因；排除数也印（列首留空／固定异文／已核放行）。只告警，不拦。"""
    if not r["checked"]:
        return f"列首缺字：未核（{r['why']}）——不是 0，没有参校本或锚点不足就查不了"
    sup = "、".join(f"{k}{v}" for k, v in sorted(r["suppressed"].items())) or "无"
    n = r["n_gap"] + r["n_doubt"]
    head = "、".join(f"{h['next'][0]}:{h['next'][1]}「{h['ref']}」" + ("（疑漏切）" if h.get("kind") == "疑漏切" else "") for h in r["hits"][:limit])
    warn = "⚠" if n else ""
    return (f"{warn}列首缺字：缺字 {r['n_gap']} 处、疑漏切 {r['n_doubt']} 处（只告警；排除：{sup}）"
            + (f"：页:列「参校多出的字」{head}" + ("…" if len(r["hits"]) > limit else "") if n else ""))

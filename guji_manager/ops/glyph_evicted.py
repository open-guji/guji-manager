"""「这例现在撤没撤」的统一判法（CV0 12-04 转总管）：**evict 之后又有 admit 的算在库**。

撤例表（`evictions`／`evictions.jsonl`）只增不删，同一实例撤过、后来又补回（QTW 字形线 12-04 原样补回 6 条人裁来路
刻例）时，老读法「evictions 里有就算撤了」会把补回的算成不在库。现判法：某实例最后一次撤例之后

- 有准入（`admissions.admitted_at` ≥ 撤例 `at`），或
- 那条撤例带补回标记（jsonl 字段 `restored` 为真，或 `reason` 里含 `restored`；glyph.db 的撤例表只有
  instance_id／char／reason／at 四列，标记要写进 reason 才过得了重建）

就算在库，不算撤了。时间按 ISO 字符串比（库里统一 UTC ISO）。
"""
from __future__ import annotations

from collections.abc import Iterable


def _restored(r: dict) -> bool:
    return bool(r.get("restored")) or "restored" in str(r.get("reason") or "")


def evicted_now(evictions: Iterable[dict], admissions: Iterable[dict]) -> set[str]:
    """撤例行（要 instance_id、at，可带 reason／restored）＋准入行（要 instance_id、admitted_at）→ 现在仍算撤了的实例。"""
    last: dict[str, dict] = {}
    for r in evictions:
        iid, at = r.get("instance_id"), str(r.get("at") or "")
        if iid and (iid not in last or at >= str(last[iid].get("at") or "")):
            last[iid] = r
    if not last:
        return set()
    adm: dict[str, str] = {}
    for r in admissions:
        iid = r.get("instance_id")
        if iid in last:
            t = str(r.get("admitted_at") or "")
            if t > adm.get(iid, ""):
                adm[iid] = t
    out = set()
    for iid, r in last.items():
        if _restored(r):
            continue
        if iid in adm and adm[iid] >= str(r.get("at") or ""):
            continue
        out.add(iid)
    return out


def evicted_now_db(conn) -> set[str]:
    """glyph.db（sqlite 连接）版。"""
    def cols(t):
        return {r[1] for r in conn.execute(f"PRAGMA table_info({t})")}
    ec, ac = cols("evictions"), cols("admissions")
    why = "reason" if "reason" in ec else "NULL"
    at = "at" if "at" in ec else "''"
    ev = [{"instance_id": i, "reason": w, "at": a}
          for i, w, a in conn.execute(f"SELECT instance_id, {why}, {at} FROM evictions")]
    if not ev:
        return set()
    if "at" not in ec or "admitted_at" not in ac:          # 老库／测试小库缺时间列：退回老读法（撤过就算撤）
        return {r["instance_id"] for r in ev if "restored" not in str(r["reason"] or "")}
    ad = [{"instance_id": i, "admitted_at": t}
          for i, t in conn.execute("SELECT instance_id, admitted_at FROM admissions")]
    return evicted_now(ev, ad)

"""cv 发版护栏自动化的判定逻辑（用户 12-01 同意自动化，GM2 实现；编排在 scripts/cv_guard_auto.py）。

两处判定：
- **收单后判新回归**（`verdict`）：护栏口径不过（`_judge` 的 bad）的单里，去掉「已知项」——上一轮（较低版本已出结论的那轮）
  同 bench×书 也不过的、或登记在已知清单里的——剩下的才是「新不过」，要 CV0／PR 作者看；没有新不过＝可打 tag。
- **发版后自动升基线**（`hold_reason`）：rc 护栏单的 ok 结果，满足全部条件才自动升为正式版基线，否则留给用户点卡：
  trust ok、金标与基线同、无冻结包漂移、计分口径（`score_rev`）未变、每个带方向的护栏指标对基线持平或变好、
  主指标没登记方向时数值不变。没有基线的（首个基线）直接升。
"""
from __future__ import annotations

#: 浮点比较容差（相对）
TOL = 1e-9


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _worse(dir_: str, cur: float, base: float) -> bool:
    tol = TOL * max(1.0, abs(base))
    return cur > base + tol if dir_ == "max" else cur < base - tol


def score_rev(d: dict | None) -> int:
    """结果的计分口径版本（cv BenchSpec.score_rev，没写＝1）。"""
    v = (d or {}).get("score_rev")
    if v is None:
        v = ((d or {}).get("env") or {}).get("score_rev")
    try:
        return int(v) if v is not None else 1
    except (TypeError, ValueError):
        return 1


def hold_reason(d: dict, base: dict | None, cmp: dict | None, drift: str = "") -> str | None:
    """这张 ok 结果为什么不能自动升基线；None＝可以自动升。

    `d`：result.json 的 dict；`base`：护栏所比的基线行（`baseline.rows` 的一行，带 metrics、score_rev）；
    `cmp`：`baseline.compare(d, base)`；`drift`：冻结包漂移说明（`cli.frozen_drift`）。"""
    from .baseline import effective_status
    if effective_status(d) != "ok":
        return f"状态 {effective_status(d)}"
    _c = d.get("comparable")
    if isinstance(_c, dict) and _c.get("state") == "不可比":
        return f"不可比（{_c.get('reason')}）"
    trust = d.get("trust") or {}
    if trust and not trust.get("ok", True):
        return f"可信门没过（{trust.get('reason') or ''}）"
    if drift:
        return f"书层换钉·需重冻（{drift}）"
    if base is None:
        return None                                       # 首个基线：过了护栏阈值即可
    if score_rev(d) != score_rev({"score_rev": base.get("score_rev")}):
        return f"计分口径变了（score_rev {score_rev({'score_rev': base.get('score_rev')})}→{score_rev(d)}）"
    gc = (cmp or {}).get("gold_changed")
    if gc:
        return "金标变化，待重标"
    if gc is None:
        return "金标与基线核不了"
    bm = base.get("metrics") or {}
    worse, dirs = [], {}
    for g in d.get("guards") or []:
        m, dr, v = g.get("metric"), g.get("dir"), g.get("value")
        if dr not in ("max", "min") or not m:
            continue
        dirs[m] = dr
        b = bm.get(m)
        if _num(v) and _num(b) and _worse(dr, v, b):
            worse.append(f"{m} {b}→{v}")
    worse += [f"册 {v} " + "、".join(x["worse"]) for v, x in ((cmp or {}).get("by_vol") or {}).items() if x.get("worse")]
    if worse:
        return "变差但没越线：" + "、".join(worse)
    pv = d.get("primary") or {}
    name, cur, old = pv.get("name"), pv.get("value"), base.get("primary_value")
    if name and name not in dirs:
        if _num(cur) and _num(old) and abs(cur - old) > TOL * max(1.0, abs(old)):
            return f"主指标 {name} 没登记方向且变了（{old}→{cur}）"
        if cur != old and not (_num(cur) and _num(old)):
            return f"主指标 {name} 没登记方向且变了（{old}→{cur}）"
    return None


def reason_class(r: dict) -> str:
    """一行判定的原因类（总表最后一列）：单子层开关未入书层／书层换钉·需重冻／金标变化／空。"""
    if r.get("joblayer"):
        return "单子层开关未入书层"
    if r.get("drift"):
        return "书层换钉·需重冻"
    if (r.get("cmp") or {}).get("gold_changed"):
        return "金标变化"
    return ""


def sig(r: dict) -> tuple:
    """「同前已知」的比对键（CV0 12-01）：同 bench＋书＋同状态＋同五类＋同原因类，原因类变了不放过。"""
    return (r.get("bench"), r.get("book"), r.get("status"), r.get("cls"), r.get("rcls", reason_class(r)))


def live_known(extra: list[dict] | None) -> list[dict]:
    """known.json 里参与比对的项：去掉 `in_baseline` 的（已随用户点卡升进基线的错格，只作记录、带 cells 格号；
    不拿来放过新回归，也不列「可撤已知」）。"""
    return [e for e in extra or [] if not e.get("in_baseline")]


def known_keys(prev_rows: list[dict] | None, extra: list[dict] | None = None) -> dict[tuple, str]:
    """已知项：上一轮判定里不过的行（按 `sig`），加已知清单 known.json 里登记的
    （各项 bench、book、status、cls、match_rcls、rcls 标签、why、owner、until；CV0 维护）。"""
    out: dict[tuple, str] = {}
    for r in prev_rows or []:
        if r.get("bad"):
            out[sig(r)] = f"同前（上一轮 #{str(r.get('id', '')).lstrip('#')}）"
    for r in live_known(extra):
        if r.get("bench") and r.get("book"):
            # 清单项：rcls 是给总表的原因类标签（已知项／已知项·缺省变化…），比对用 match_rcls（本单算出的原因类，缺省空）
            k = sig({**r, "rcls": r.get("match_rcls", "")})
            tail = "；".join(x for x in (f"负责 {r['owner']}" if r.get("owner") else "",
                                         f"撤销：{r['until']}" if r.get("until") else "") if x)
            out[k] = f"【{r.get('rcls') or '已知项'}】{r.get('why') or ''}" + (f"（{tail}）" if tail else "")
    return out


def verdict(rows: list[dict], known: dict[tuple, str]) -> dict:
    """{new_bad: [行], known_bad: [(行, 说明)], ok: 张数, total}；new_bad 为空＝没有新回归。"""
    new_bad, known_bad = [], []
    for r in rows:
        if not r.get("bad"):
            continue
        k = sig(r)
        if k in known:
            known_bad.append((r, known[k]))
        else:
            new_bad.append(r)
    return {"new_bad": new_bad, "known_bad": known_bad, "total": len(rows),
            "unchecked": [r for r in rows if r.get("no_against") and not r.get("bad")],
            "ok": sum(1 for r in rows if not r.get("bad"))}


def stale_known(rows: list[dict], extra: list[dict] | None) -> list[tuple[dict, str]]:
    """已知清单里本轮没对上任何不过单的条目（CV0 12-01：连续一轮没对上就列进总表「可撤已知」，CV0 确认后再撤）。
    → [(清单项, 本轮该 bench×书 的情况)]。"""
    hit = {sig(r) for r in rows if r.get("bad")}
    by = {(r.get("bench"), r.get("book")): r for r in rows}
    out = []
    for e in live_known(extra):
        if not (e.get("bench") and e.get("book")):
            continue
        if sig({**e, "rcls": e.get("match_rcls", "")}) in hit:
            continue
        r = by.get((e["bench"], e["book"]))
        now = (f"本轮 {r.get('id')} {r.get('status')}【{r.get('cls')}】{r.get('rcls') or ''}"
               f"{'' if r.get('bad') else '，不算不过'}") if r else "本轮没跑这张"
        out.append((e, now))
    return out

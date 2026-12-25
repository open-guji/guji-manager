"""bench 基线按 cv 版本留、护栏取「比 rc 低的最新正式版基线」（CV0《bench与护栏可信度-2026-11-30》第三节，GM2 实现）。

- 基线不互相顶掉：`--baseline` 只加标记，不清同 bench＋书的旧基线；每行带 `cv`（版本）。
- 只有正式版 cv（三段数字 `X.Y.Z`，不带 .dev／+g／+dirty）才能标基线：重标一律用已发的 main 版 cv，rc／dev 期间标的
  基线不会顶掉正在比的那条。
- 护栏跑 rc／dev（cv 记作 `X.Y.Z.devN+g…`，即将成为 X.Y.Z）时取同 bench＋书、`baseline=1`、未作废、正式版且版本
  **低于 X.Y.Z** 的最高一版；同版取 `ran_at` 最新。
- 过渡：一条正式版基线都没有时，退用该 bench＋书最新一条非正式基线，标「过渡基线（非正式版 cv）」（11-30 时 84 条
  基线里只有 4 条是正式版）。用正式版重标后自然退出。
- 金标比对按**分片**：结果 env 的 `gold_tree`（金标各分片 rel → git tree／blob sha）；`dataset` 列是整个测试集仓的
  HEAD，任何分片一提交就变，不拿来判。旧行没有 `gold_tree` 的，按旧行 `dataset` 提交在本机测试集仓里现算同几个分片。
  金标不同 → 「金标变化·待重标」：不算 ok 也不算 regressed。
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

_FORMAL = re.compile(r"^\d+\.\d+\.\d+$")
_LEAD = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)")
TRANSITION = "过渡基线（非正式版 cv）"


def is_formal(v: str | None) -> bool:
    """正式版 cv：只有三段数字。`0.10.8` 是；`0.10.9.dev3+g…`、`0.10.8+dirty`、`dev+g…` 不是。"""
    return bool(_FORMAL.match(str(v or "")))


def ver_key(v: str | None) -> tuple[int, int, int] | None:
    """cv 版本的前三段；rc／dev 的 `0.10.9.dev3+g…` 记 (0, 10, 9)（cv 口径：不在 tag 上写下一个 PATCH 的 dev 号）。
    `v0.10.9`（tag 名）也认。读不出（`dev+g…` 浅克隆）返回 None。"""
    m = _LEAD.match(str(v or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None   # type: ignore[return-value]


#: 补丁线标记表：补丁线 tag → 基点（它是从哪个版本分出来的，不含基点之后的版本）。以后加一行即可（CV0 12-22）。
#: 补丁线 tag 不当别的版本的对照（它不含主线上更晚的改动）；补丁线自己的对照取基点。
PATCH_LINES = {"0.12.14": "0.12.3", "0.12.13": "0.12.3", "0.10.55": "0.10.36"}
_PATCH_KEYS = {ver_key(k): ver_key(v) for k, v in PATCH_LINES.items()}


def _result_of(row: dict) -> dict:
    r = row.get("result")
    if isinstance(r, str):
        try:
            r = json.loads(r)
        except ValueError:
            r = None
    return r if isinstance(r, dict) else {}


def _env_of(row: dict) -> dict:
    return _result_of(row).get("env") or {}


#: 来历没说清、暂不当基线的行（不改库不删行，只在取基线时跳过；CV0 12-22）。查清后从这里撤。
SKIP_RUNS = frozenset({
})


def rows(bench: str, book: str, conn=None) -> list[dict]:
    """同 bench＋书所有未作废的基线行（新的在前）。"""
    from .publish import TABLE
    if conn is None:
        from ..datastore import d1conn
        conn = d1conn.connect()
    cur = conn.cursor()
    keys = ("run_id", "status", "primary_name", "primary_value", "n", "vols", "cv", "cv_git", "dataset", "by", "ran_at", "result")
    cur.execute(f'SELECT {", ".join(chr(34) + k + chr(34) for k in keys)} FROM {TABLE} '
                f"WHERE bench = %s AND book = %s AND baseline = 1 AND status <> 'void' ORDER BY ran_at DESC", (bench, book))
    got = cur.fetchall()
    from .publish import incomplete_versions
    partial = incomplete_versions(conn)                  # 整批升基线写到一半的版本：半批不当基线（CV0 12-01）
    out = []
    for t in got:
        d = dict(zip(keys, t))
        if d.get("cv") in partial or d.get("run_id") in SKIP_RUNS:
            continue
        d["gold_tree"] = _env_of(d).get("gold_tree")
        res = _result_of(d)
        d["metrics"] = res.get("metrics") or {}           # 自动升基线比各护栏指标方向用（autoguard）
        d["score_rev"] = res.get("score_rev", (res.get("env") or {}).get("score_rev"))
        d.pop("result", None)
        out.append(d)
    return out


def pick(cands: list[dict], for_cv: str | None = None) -> dict | None:
    """从基线行里取护栏要比的那条（见模块头）。返回行（加 `kind`：`formal`／`transition`）或 None。
    `for_cv`：本次跑的 cv（rc／dev 版本串或 `vX.Y.Z`）；None 或读不出版本＝取最新正式版。"""
    top = ver_key(for_cv) if for_cv else None
    base_pt = _PATCH_KEYS.get(top) if top else None
    if base_pt is not None:                               # 补丁线：对照取分出点，不取线外更晚的版本
        top = base_pt
        formal = [r for r in cands if is_formal(r.get("cv")) and ver_key(r["cv"]) <= top
                  and (ver_key(r["cv"]) not in _PATCH_KEYS)]
    else:
        formal = [r for r in cands if is_formal(r.get("cv")) and (top is None or ver_key(r["cv"]) < top)
                  and ver_key(r["cv"]) not in _PATCH_KEYS]   # 补丁线 tag 不当别的版本的对照
    if formal:
        best = max(formal, key=lambda r: (ver_key(r["cv"]), str(r.get("ran_at") or "")))
        return {**best, "kind": "formal"}
    rest = [r for r in cands if not is_formal(r.get("cv"))]
    if rest:
        best = max(rest, key=lambda r: str(r.get("ran_at") or ""))
        return {**best, "kind": "transition"}
    return None


def find(bench: str, book: str, for_cv: str | None = None, conn=None) -> dict | None:
    return pick(rows(bench, book, conn=conn), for_cv)


# ------------------------------------------------------------------ 金标比对
def gold_tree(ds: Path, rels: list[str], ref: str = "HEAD") -> dict[str, str]:
    """测试集仓 `ref` 下各分片的 git 对象 sha（目录＝tree、文件＝blob）；取不到的分片不列。"""
    out = {}
    for rel in sorted({r.strip("/") for r in rels if r and r.strip("/")}):
        try:
            sha = subprocess.run(["git", "rev-parse", f"{ref}:{rel}"], cwd=ds, capture_output=True, text=True,
                                 timeout=30).stdout.strip()
        except Exception:                                  # noqa: BLE001
            sha = ""
        if re.fullmatch(r"[0-9a-f]{40,64}", sha):
            out[rel] = sha
    return out


def _fetch_commit(ds: Path, commit: str) -> None:
    try:
        subprocess.run(["git", "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit], cwd=ds,
                       capture_output=True, text=True, timeout=120)
    except Exception:                                      # noqa: BLE001
        pass


def gold_changed(cur_env: dict, base: dict, ds: Path | None = None) -> bool | None:
    """本次金标与基线金标是否不同：True 变了、False 没变、None 核不了（附在结果里，不判）。"""
    cur = cur_env.get("gold_tree") or {}
    old = base.get("gold_tree")
    if cur and old:
        return any(old.get(k) != v for k, v in cur.items()) or not set(cur) <= set(old)
    if not cur:
        # 旧版执行方（没记 gold_tree）：只能比整个测试集仓的提交，同提交必然没变，不同提交核不了
        a, b = str(cur_env.get("dataset") or ""), str(base.get("dataset") or "")
        return False if a and a == b else None
    commit = str(base.get("dataset") or "").replace("+dirty", "")
    if ds is None or not re.fullmatch(r"[0-9a-f]{40}", commit):
        return None
    old = gold_tree(ds, list(cur), commit)
    if len(old) < len(cur):
        _fetch_commit(ds, commit)
        old = gold_tree(ds, list(cur), commit)
    if len(old) < len(cur):
        return None
    return any(old[k] != v for k, v in cur.items())


def delta(cur: float | None, base: float | None) -> float | None:
    """主指标相对差（|新−旧| / max(|旧|, 1e-9)）；任一边没数返回 None。"""
    if not isinstance(cur, (int, float)) or not isinstance(base, (int, float)):
        return None
    return abs(cur - base) / max(abs(base), 1e-9)


def by_vol(d: dict | None) -> dict[str, dict]:
    """结果里按册分报的指标（cv 写在 `metrics.by_vol`：{册: {指标…, guards?: [护栏…]}}，CV0 12-03）；没有＝{}。"""
    bv = ((d or {}).get("metrics") or {}).get("by_vol")
    return {str(k): v for k, v in bv.items() if isinstance(v, dict)} if isinstance(bv, dict) else {}


def vol_regressed(d: dict | None) -> list[str] | None:
    """按册判护栏（CV0 12-03：一张单跑全书、各册各按自己的护栏判）：各册 `guards` 里 status=regressed 的
    「册 指标 值」；None＝结果没有按册护栏（照总的 status 判）。"""
    bv = by_vol(d)
    if not bv or not any(isinstance(v.get("guards"), list) for v in bv.values()):
        return None
    return [f"册 {v} {g.get('metric')}={g.get('value')}（上限 {g.get('limit')}）"
            for v, m in sorted(bv.items()) for g in (m.get("guards") or []) if g.get("status") == "regressed"]


UID_GAP_FIX = "先 guji uid advance，再 guji db sync，再重跑 decide"


def untrusted_reason(d: dict | None) -> str | None:
    """不能升基线的可信问题（promote 兜底，CV0 12-02／12-03）；None＝可信。
    - cv 可信门判过不可信（trust.ok false）；
    - 人裁泄漏 human_leak > 0；
    - 身份账缺口 uid_gap_pages > 0：**不论本次带没带 strict_uid 一律拒升**（cv 可信门不带 strict 只记不判，
      promote 拒升与 strict 无关；CV0 12-03）；
    - 身份账接不上的裁定 uid_gone_ruled > 0（bench 副本两段走，cv 可信门第 7 条，CV0 12-03）。"""
    if not d:
        return None
    m = d.get("metrics") or {}
    why = []
    if (d.get("trust") or {}).get("ok") is False:
        why += list((d.get("trust") or {}).get("why") or []) or ["cv 可信门判不可信"]
    hl = m.get("human_leak")
    if isinstance(hl, (int, float)) and hl > 0 and not any("人裁泄漏" in w for w in why):
        why.append(f"human_leak={hl}")
    ug = m.get("uid_gap_pages")
    if isinstance(ug, (int, float)) and ug > 0:
        why.append(f"身份账没覆盖现行切分 {ug} 页（uid_gap_pages；补法：{UID_GAP_FIX}）")
    gr = m.get("uid_gone_ruled")
    if isinstance(gr, (int, float)) and gr > 0 and not any("身份账接不上的裁定" in w for w in why):
        why.append(f"身份账接不上的裁定 {gr} 格（uid_gone_ruled：现行切分上旧 u 落空却挂着人裁／AI 裁定／钉子）")
    mm = ((d.get("env") or {}).get("models") or {}).get("missing")
    mn = m.get("missing_model")
    if mm or (isinstance(mn, (int, float)) and mn > 0):     # 缺模型时 cv 可能静默跳过一路（殿本 read-final book_knn，CV3 12-22）
        why.append(f"缺模型 missing_model={mn if mn else len(mm)}（env.models.missing={mm or []}）：不当基线")
    return "；".join(why) or None


def effective_status(d: dict | None) -> str | None:
    """护栏与升基线认的状态：有按册护栏时 ok／regressed 按册定（任一册 regressed 即 regressed），其余照结果 status。"""
    st = (d or {}).get("status")
    if st not in ("ok", "regressed"):
        return st
    bad = vol_regressed(d)
    if bad is None:
        return st
    if bad:
        return "regressed"
    # 各册都过：总的护栏里只有按册管着的指标越线才改判 ok；别的指标（如 flip_worse）总的越线照旧 regressed
    per_vol = {g.get("metric") for m in by_vol(d).values() for g in (m.get("guards") or [])}
    other = [g for g in d.get("guards") or [] if g.get("status") == "regressed" and g.get("metric") not in per_vol]
    return "regressed" if other else "ok"


def _vol_cmp(d: dict, base: dict) -> dict[str, dict]:
    """按册对基线：{册: {cur, base, delta, worse: [指标 旧→新…]}}；基线没分册的册 base 为 None。"""
    bv = by_vol(d)
    if not bv:
        return {}
    bm = by_vol({"metrics": base.get("metrics") or {}})
    pname = (d.get("primary") or {}).get("name")
    dirs = {g.get("metric"): g.get("dir") for g in d.get("guards") or [] if g.get("dir") in ("max", "min")}
    if pname and pname not in dirs:
        dirs.setdefault(pname, "min")                      # 主指标没登记方向：按越大越好看「变差」
    out = {}
    for v, m in sorted(bv.items()):
        old = bm.get(v) or {}
        worse = []
        for k, dr in dirs.items():
            c, b = m.get(k), old.get(k)
            if isinstance(c, (int, float)) and isinstance(b, (int, float)) and \
                    ((c > b + 1e-9) if dr == "max" else (c < b - 1e-9)):
                worse.append(f"{k} {b}→{c}")
        out[v] = {"cur": m.get(pname), "base": old.get(pname) if old else None,
                  "delta": delta(m.get(pname), old.get(pname)) if old else None, "worse": worse}
    return out


def score_rev_change(d: dict, base: dict) -> tuple[int, int] | None:
    """计分口径版本（cv BenchSpec.score_rev，没写＝1）与基线不同时给 (基线, 本次)，否则 None。
    口径换代后的数值与旧基线不可直比，总表按「口径变化」归，不当 rc 变化追（cut-gate 朱楓林集 12-06 教训）。"""
    def rev(x):
        v = (x or {}).get("score_rev")
        if v is None:
            v = ((x or {}).get("env") or {}).get("score_rev")
        return int(v) if v is not None else 1
    a, b = rev(base), rev(d)
    return (a, b) if a != b else None


N_TOL = 0.10        # 同一评测×书对基线，n 相差超过这个比例＝不可比


def _norm_vol(v) -> str:
    """比册集合前先规范册号：去 `vol` 前缀、数字部分去前导零（`vol02`／`02`／`002`／`2` 同一册）。
    不用 volkey.label_key：它只取第一段数字，会把 `1a`／`1-2`／`03_2` 并成 `1`／`3`，真不同的册会被并掉；
    这里只动开头的数字，后缀（字母、分段）原样保留。"""
    s = str(v).strip().lower()
    if s.startswith("vol"):
        s = s[3:].lstrip("-_ ")
    m = re.match(r"(\d+)(.*)$", s)
    return f"{int(m.group(1))}{m.group(2)}" if m else s


def _vol_set(x) -> list[str]:
    if isinstance(x, str):
        x = [v for v in x.split(",") if v]
    return sorted({_norm_vol(v) for v in (x or [])})


def comparability(d: dict, base: dict | None) -> dict:
    """本次结果对基线可不可比（CV0 12-22，由 manager 判、cv 的 status 不动；写进 result.comparable）。
    `ok` 为 True＝可比；为 False 时 `state` 是「无基线」（还没有对照）或「不可比」（册集合不同／n 相差超 10%），
    带两侧 n 与册集。下游一律只认 status∈{ok,regressed} 且 comparable.ok≠False。"""
    n, vols = d.get("n"), _vol_set(d.get("vols"))
    if base is None:
        return {"ok": False, "state": "无基线", "reason": "没有对照基线，不记 ok", "n": n, "vols": vols}
    nb, vb = base.get("n"), _vol_set(base.get("vols"))
    out = {"ok": True, "n": n, "n_base": nb, "vols": vols, "vols_base": vb}
    why = []
    if vb and vols and vb != vols:
        why.append(f"册集合不同（本次 {','.join(vols)}，基线 {','.join(vb)}）")
    if isinstance(n, (int, float)) and isinstance(nb, (int, float)) and nb and abs(n - nb) / max(abs(nb), 1) > N_TOL:
        why.append(f"n 相差超过 {int(N_TOL * 100)}%（本次 {n}，基线 {nb}）")
    if why:
        out.update(ok=False, state="不可比", reason="；".join(why))
    return out


def incomparable(d: dict | None) -> bool:
    """结果带了 comparable 且 ok 为 False（含「无基线」）。旧结果没有这个字段＝按可比。"""
    c = (d or {}).get("comparable")
    return isinstance(c, dict) and c.get("ok") is False


def compare(d: dict, base: dict | None, ds: Path | None = None) -> dict:
    """一份结果（result.json 的 dict）对基线：{baseline: 简要, gold_changed, delta, value_changed, by_vol}。
    结果按册分报（`metrics.by_vol`）时 `by_vol` 给各册对基线同册的差（基线没分册的册记 base None），任一册差 >1% 也算数值变了。"""
    if base is None:
        return {"baseline": None, "gold_changed": None, "delta": None, "value_changed": False, "by_vol": {}}
    pv = (d.get("primary") or {}).get("value")
    dl = delta(pv, base.get("primary_value"))
    vc = _vol_cmp(d, base)
    return {"baseline": {k: base.get(k) for k in ("run_id", "cv", "kind", "dataset", "primary_value", "n", "ran_at")},
            "gold_changed": gold_changed(d.get("env") or {}, base, ds), "delta": dl,
            "score_rev": score_rev_change(d, base),
            "comparable": comparability(d, base),
            "value_changed": (dl is not None and dl > 0.01) or pv in (None, 0)
            or any((x.get("delta") or 0) > 0.01 for x in vc.values()),
            "by_vol": vc}


# ------------------------------------------------------------------ 护栏五类（CV0 规范第四节）
OK, REGRESSED, UNTRUSTED, CRASHED, NOGOLD = "ok", "regressed", "failed·不可信", "failed·跑崩", "no_gold／金标变化"
INCOMPARABLE = "不可比"      # 12-22 CV2 提、CV0 定：册集合不同或 n 相差超 10%，不记 ok 也不记退步（#30540 脉经只跑册 1，n 680 对 1131）
CLASSES = (OK, REGRESSED, UNTRUSTED, CRASHED, NOGOLD, INCOMPARABLE)
_CRASH = re.compile(r"^\s*([A-Za-z_][\w.]*(Error|Exception|Interrupt)|Traceback|管线.*退出|exit(ed)? \d)")


def classify(d: dict | None, cmp: dict | None = None) -> tuple[str, str]:
    """(五类之一, 一句原因)。`d` 为 None＝单没交回 bench 结果（跑崩）。"""
    if d is None:
        return CRASHED, "单没有 bench 结果"
    st, why = effective_status(d), str(d.get("reason") or "")
    vb = vol_regressed(d)
    if vb is not None and st != d.get("status"):
        why = ("按册判：" + "；".join(vb)) if vb else f"按册判各册都过（总的 {d.get('status')}）"
    elif vb:
        why = "按册判：" + "；".join(vb)
    if st in ("ok", "regressed") and cmp and cmp.get("gold_changed"):
        return NOGOLD, "金标变化，待重标（与基线金标分片不同）"
    if st in ("ok", "regressed") and cmp and cmp.get("score_rev"):
        # 计分口径换代：数值不可与基线直比，不判 ok／regressed（CV0 12-06：护栏只比同书、同 bench、同 score_rev、同金标版本）
        return NOGOLD, f"计分口径变化（score_rev {cmp['score_rev'][0]}→{cmp['score_rev'][1]}），待重标"
    c = d.get("comparable")
    if not isinstance(c, dict) and cmp and isinstance(cmp.get("comparable"), dict):
        c = cmp["comparable"]                                      # 护栏单还没发布，结果里没有；现算的（compare）
    if st in ("ok", "regressed") and isinstance(c, dict) and c.get("state") == "不可比":
        return INCOMPARABLE, str(c.get("reason") or "不可比")      # 无基线的首发结果仍按 ok／regressed 走（没有对照可比，也是首个基线候选）
    if st == "ok":
        return OK, (why if vb is not None and d.get("status") != "ok" else "")
    if st == "regressed":
        return REGRESSED, why
    if st == "failed":
        trust = d.get("trust") or {}
        if trust and not trust.get("ok", True):
            return UNTRUSTED, str(trust.get("reason") or why)
        return (CRASHED if _CRASH.match(why) else UNTRUSTED), why
    return NOGOLD, why or str(st)

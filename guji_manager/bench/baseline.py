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


def rows(bench: str, book: str, conn=None) -> list[dict]:
    """同 bench＋书所有未作废的基线行（新的在前）。"""
    from .publish import TABLE
    if conn is None:
        from ..datastore import d1conn
        conn = d1conn.connect()
    cur = conn.cursor()
    keys = ("run_id", "status", "primary_name", "primary_value", "n", "cv", "cv_git", "dataset", "by", "ran_at", "result")
    cur.execute(f'SELECT {", ".join(chr(34) + k + chr(34) for k in keys)} FROM {TABLE} '
                f"WHERE bench = %s AND book = %s AND baseline = 1 AND status <> 'void' ORDER BY ran_at DESC", (bench, book))
    got = cur.fetchall()
    from .publish import incomplete_versions
    partial = incomplete_versions(conn)                  # 整批升基线写到一半的版本：半批不当基线（CV0 12-01）
    out = []
    for t in got:
        d = dict(zip(keys, t))
        if d.get("cv") in partial:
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
    formal = [r for r in cands if is_formal(r.get("cv")) and (top is None or ver_key(r["cv"]) < top)]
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


def compare(d: dict, base: dict | None, ds: Path | None = None) -> dict:
    """一份结果（result.json 的 dict）对基线：{baseline: 简要, gold_changed, delta, value_changed}。"""
    if base is None:
        return {"baseline": None, "gold_changed": None, "delta": None, "value_changed": False}
    pv = (d.get("primary") or {}).get("value")
    dl = delta(pv, base.get("primary_value"))
    return {"baseline": {k: base.get(k) for k in ("run_id", "cv", "kind", "dataset", "primary_value", "n", "ran_at")},
            "gold_changed": gold_changed(d.get("env") or {}, base, ds), "delta": dl,
            "value_changed": (dl is not None and dl > 0.01) or pv in (None, 0)}


# ------------------------------------------------------------------ 护栏五类（CV0 规范第四节）
OK, REGRESSED, UNTRUSTED, CRASHED, NOGOLD = "ok", "regressed", "failed·不可信", "failed·跑崩", "no_gold／金标变化"
CLASSES = (OK, REGRESSED, UNTRUSTED, CRASHED, NOGOLD)
_CRASH = re.compile(r"^\s*([A-Za-z_][\w.]*(Error|Exception|Interrupt)|Traceback|管线.*退出|exit(ed)? \d)")


def classify(d: dict | None, cmp: dict | None = None) -> tuple[str, str]:
    """(五类之一, 一句原因)。`d` 为 None＝单没交回 bench 结果（跑崩）。"""
    if d is None:
        return CRASHED, "单没有 bench 结果"
    st, why = d.get("status"), str(d.get("reason") or "")
    if st in ("ok", "regressed") and cmp and cmp.get("gold_changed"):
        return NOGOLD, "金标变化，待重标（与基线金标分片不同）"
    if st == "ok":
        return OK, ""
    if st == "regressed":
        return REGRESSED, why
    if st == "failed":
        trust = d.get("trust") or {}
        if trust and not trust.get("ok", True):
            return UNTRUSTED, str(trust.get("reason") or why)
        return (CRASHED if _CRASH.match(why) else UNTRUSTED), why
    return NOGOLD, why or str(st)

"""评测护栏：按书、按集写死的「不许变差」门（CV3，2026-11-23；Sheldon 定护栏放 dataset、manager 发版时读）。

护栏表在数据集仓 `guards/*.yaml`（见那里的文件头）：每条＝评测器 id＋指标名＋方向（max 不许超过／min 不许低于）
＋基线＋放宽后的门 limit，要字形库的再写 `lib: <书id>`。

- `guji eval run` 跑完一个评测器，若护栏表里有它，就逐条比；任一条越过 limit → 状态 regressed（回归门失败）。
- `guji eval guard` 把护栏表里的评测器全跑一遍出总表；缺库（没给 `--lib`）的记「未验证」，不算过。
  发版（cv、manager 的 rc）必须全过，见两仓 `doc/版本号规矩.md`。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Guard:
    eval: str
    metric: str
    dir: str            # max | min
    limit: float
    baseline: float | None = None
    book: str = ""
    set: str = ""
    lib: str = ""
    since: str = ""
    src: str = ""       # 来自哪个文件
    bench: str = ""     # 护栏表里写了 bench＋ws＝这条护栏的口径是 `guji bench run <bench> --book <ws>`（按书配置，带书的 sim_model／fuse）
    ws: str = ""

    def check(self, value) -> str:
        """pass | fail | missing（报告里没有这个指标）。"""
        if value is None or isinstance(value, str):
            return "missing"
        if self.dir == "max":
            return "pass" if value <= self.limit else "fail"
        return "pass" if value >= self.limit else "fail"

    def label(self) -> str:
        op = "≤" if self.dir == "max" else "≥"
        b = f"（基线 {self.baseline}）" if self.baseline is not None else ""
        return f"{self.book} {self.metric} {op} {self.limit}{b}"


@dataclass
class GuardResult:
    guard: Guard
    value: object = None
    verdict: str = "missing"    # pass | fail | missing | unverified
    why: str = ""               # unverified 的原因：missing_script | timeout | missing_lib | missing_asset | precondition | error

    def to_dict(self) -> dict:
        g = self.guard
        return dict(eval=g.eval, book=g.book, metric=g.metric, dir=g.dir, limit=g.limit,
                    baseline=g.baseline, value=self.value, verdict=self.verdict, why=self.why)


# 未验证按原因分开报（GM4 11-27：史記补跑 17 条只过 2，15 条未验证混在一起看不出是缺脚本、超时还是缺库）
WHY_LABEL = {"missing_script": "缺脚本", "timeout": "超时", "missing_lib": "缺库", "missing_asset": "缺权重或索引",
             "precondition": "前提不齐", "error": "报错", "caliber": "口径不符"}
WHY_HINT = {
    "caliber": ("口径不符：这条护栏按书配置量（书的 sim_model／fuse 等），旧评测器 `guji eval run` 不读书配置，数不能对护栏；"
                 "用 `guji bench run <bench> --book <书id>`（护栏表里每条写了 bench 与 ws），`guji bench guard` 看总表"),
    "missing_script": "缺脚本：cv 太旧，没有这些评测脚本，用 cv ≥0.9.2 检出再跑（见各条报错里的建议版本）",
    "timeout": "超时：加 --timeout-for <评测器id或前缀_>=秒 放宽（如 --timeout-for rare_=3600）",
    "missing_lib": ("缺库：给 --lib <书id>=<glyph.db>；顺手先 `guji pipeline model fetch`（权重，如 glyph_cnn_r5）和 "
                    "`guji cache pull-rare-index --charset unicode-cjk-ab`（稀见字索引），免得补了库又卡在这"),
    "missing_asset": ("缺权重或索引：缺权重（如 glyph_cnn_r5）先 `guji pipeline model fetch`，缺稀见字索引先 "
                      "`guji cache pull-rare-index --charset unicode-cjk-ab`，再重跑"),
}


def load_guards(dataset_root: Path) -> list[Guard]:
    """读 `<dataset>/guards/*.yaml`；没有目录就空表。格式错直接抛，别静默当没护栏。"""
    d = Path(dataset_root) / "guards"
    if not d.is_dir():
        return []
    import yaml
    out: list[Guard] = []
    for f in sorted(d.glob("*.yaml")):
        doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        for i, r in enumerate(doc.get("guards") or []):
            miss = [k for k in ("eval", "metric", "dir", "limit") if k not in r]
            if miss or r["dir"] not in ("max", "min"):
                raise ValueError(f"{f.name} 第 {i + 1} 条护栏缺 {miss} 或 dir 不是 max/min：{r}")
            out.append(Guard(eval=str(r["eval"]), metric=str(r["metric"]), dir=r["dir"], limit=float(r["limit"]),
                             baseline=r.get("baseline"), book=str(r.get("book", "")), set=str(r.get("set", "")),
                             lib=str(r.get("lib", "") or ""), since=str(r.get("since", "") or ""), src=f.name,
                             bench=str(r.get("bench", "") or ""), ws=str(r.get("ws", "") or "")))
    return out


def guards_for(guards: list[Guard], eval_id: str) -> list[Guard]:
    return [g for g in guards if g.eval == eval_id]


def check_report(rep, guards: list[Guard]) -> list[GuardResult]:
    """拿一个 EvalReport 比它的护栏。报告没跑成（failed／skipped）一律记 unverified。"""
    vals = {m.name: m.value for m in (rep.metrics or [])}
    out = []
    for g in guards:
        if rep.status in ("failed", "skipped"):
            out.append(GuardResult(g, None, "unverified", why=getattr(rep, "fail_kind", "") or "error"))
            continue
        v = vals.get(g.metric)
        out.append(GuardResult(g, v, g.check(v)))
    return out


@dataclass
class GuardSummary:
    results: list[GuardResult] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.results) and all(r.verdict == "pass" for r in self.results)

    def counts(self) -> dict[str, int]:
        c: dict[str, int] = {}
        for r in self.results:
            c[r.verdict] = c.get(r.verdict, 0) + 1
        return c

    def unverified_by_why(self) -> dict[str, int]:
        c: dict[str, int] = {}
        for r in self.results:
            if r.verdict == "unverified":
                k = r.why or "error"
                c[k] = c.get(k, 0) + 1
        return c

    def table(self) -> str:
        mark = {"pass": "✓", "fail": "✗", "missing": "?", "unverified": "–"}
        lines = [f"{'':2}{'评测器':20s} {'护栏':36s} {'实测':>10s}"]
        for r in self.results:
            v = "" if r.value is None else str(r.value)
            if r.verdict == "unverified" and r.why:
                v = WHY_LABEL.get(r.why, r.why)
            lines.append(f"{mark[r.verdict]} {r.guard.eval:20s} {r.guard.label():36s} {v:>10s}")
        c = self.counts()
        by = self.unverified_by_why()
        why_s = ("（" + "／".join(f"{WHY_LABEL.get(k, k)} {n}" for k, n in sorted(by.items())) + "）") if by else ""
        lines.append(f"\n护栏 {len(self.results)} 条：过 {c.get('pass', 0)}／越线 {c.get('fail', 0)}／"
                     f"缺指标 {c.get('missing', 0)}／未验证 {c.get('unverified', 0)}{why_s}"
                     + ("　→ 全过" if self.ok else "　→ **不能发版**"))
        for k in sorted(by):
            if k in WHY_HINT:
                lines.append(f"  · {WHY_HINT[k]}")
        return "\n".join(lines)

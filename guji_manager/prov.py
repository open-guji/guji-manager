"""裁定事件的「溯源」字段 prov/1（GM3 12-27 定，文档：doc/3-文意与知识/裁定事件溯源字段.md）。

为什么：近期十几类放行问题多数是人对账查出来的，不是数据先发现的；共同缺三样记录——①依据从哪来（通道、独立不独立）
②复核状态（谁看、盲没盲、看文还是看图）③当时的候选字。有这三样，就能按「通道」「是否盲看」「放行字在不在候选里」出指标，
而不用事后翻会话。

只加不改（加性键）：写进事件 payload 的 ``prov``，经收单落到决定行 ``extra.prov``。旧事件不补。缺 prov 的新事件由
``gm3_metrics`` 的 ``PROV_MISSING_RATE`` 报出来。

形状::

    {"v": 1,
     "src": [{"k": "wenyi", "char": "已", "conf": "high", "indep": true}, {"k": "ref_same", "char": "已", "indep": false}],
     "review": {"by": "model", "blind": true, "view": "text", "paths": 2},
     "cands": ["己", "已", "巳"],
     "policy": {"rules": {"coord.relaxed": ["R-coord-relax"]}, "traits": {"ref.align": "可靠"}, "table_v": 1}}   # 可选：policy_of(书id)

``src[].k``（依据通道，封闭枚举，见 ``CHANNELS``）；``indep``＝是否算独立依据（match_ref 顺着整理本定、AI 看图猜的都不独立）；
``review.blind``＝复核时看没看见 AI 字／参校字／机器首选（True 盲看，False 看过，None＝写入方不知道，**不许猜成 True**）；
``review.view``＝``text``／``image``／``both``／``none``。
"""
from __future__ import annotations

SCHEMA_V = 1
#: 依据通道（封闭枚举；新增要先改这里和文档）
CHANNELS = frozenset({
    "wenyi",         # AI 按上下文文意判（盲判）
    "vision",        # AI 看图（本身不算放行依据，只记录）
    "ref_same",      # 整理本／参校本同字
    "machine_top",   # 机器首选（字形库首位）同字
    "glyph_lib",     # 字形库刻例（只用于「剔掉本格刻例后库首选仍同字且领先」这一种；来源不明的测量不许记这个）
    "measure",       # 机器测量（basis_class「机器测量」：相似度、几何等度量，没确认来自字形库就记这个）
    "fixed_form",    # 全书固定写法
    "carve_form",    # 刻形照录（库首位＝该刻形＋一次独立看图一致）
    "majority",      # 多路多数票
    "human",         # 人点选／人裁
    "nochar",        # 判无字
    "unknown",       # 旧写入方说不清（只许迁移或补记用）
})
VIEWS = frozenset({"text", "image", "both", "none"})
BY = frozenset({"model", "human"})


def cands_of(*xs) -> list[str]:
    """候选字去重保序：入参可以是字符串（一串字）、列表、None。"""
    out: list[str] = []
    for x in xs:
        if not x:
            continue
        for c in (x if isinstance(x, (list, tuple, set, frozenset)) else str(x)):
            if isinstance(c, str) and c and c not in out:
                out.append(c)
    return out


def src(k: str, char: str | None = None, *, indep: bool, conf: str | None = None, **more) -> dict:
    d = {"k": k, "indep": bool(indep)}
    if char:
        d["char"] = char
    if conf:
        d["conf"] = conf
    d.update({a: b for a, b in more.items() if b not in (None, "", [], {})})
    return d


def build_prov(srcs: list[dict], *, by: str, blind: bool | None, view: str, paths: int | None = None,
               cands=None, reviewer: str | None = None, policy: dict | None = None) -> dict:
    """组一个 prov；``blind=None`` 表示不知道，原样记 None。"""
    p = {"v": SCHEMA_V, "src": list(srcs), "review": {"by": by, "blind": blind, "view": view}}
    if paths is not None:
        p["review"]["paths"] = paths
    if reviewer:
        p["review"]["reviewer"] = reviewer
    cs = cands_of(*cands) if isinstance(cands, (list, tuple)) else cands_of(cands)
    if cs:
        p["cands"] = cs
    if policy:
        p["policy"] = policy
    return p


def policy_of(book_id: str) -> dict | None:
    """书性质表与规则表对这本书的解释（性质驱动，GM3 12-27 与「建书的性质表」线对齐）：
    ``{"rules": {行为键: [规则 id…]}, "traits": {性质键: 值}, "table_v": 性质表版本}``。读不到表（书没登记、表缺）返回 None，不报错。
    字段名 ``policy`` 即 policy_trace；放进 prov 里，事后能回答「这个行为是哪条规则、依据哪个性质得出的」。"""
    try:
        from . import book_policy as BP
        import json
        e = BP.explain(book_id)
        ver = json.loads(BP.TRAITS_F.read_text(encoding="utf-8")).get("version")
        return {"rules": e.get("why") or {}, "traits": {k: (v.get("value") if isinstance(v, dict) else v) for k, v in (e.get("traits") or {}).items()},
                "table_v": ver if ver is not None else 1}
    except Exception:  # noqa: BLE001
        return None


def check_prov(p) -> list[str]:
    """→ 问题清单（空＝合格）。写入前预检与指标共用。"""
    if not isinstance(p, dict):
        return ["prov 不是对象"]
    bad: list[str] = []
    if p.get("v") != SCHEMA_V:
        bad.append(f"prov.v={p.get('v')!r}，现行 {SCHEMA_V}")
    ss = p.get("src")
    if not isinstance(ss, list) or not ss:
        bad.append("prov.src 缺或为空（依据来源必填）")
    else:
        for s in ss:
            if not isinstance(s, dict) or s.get("k") not in CHANNELS:
                bad.append(f"prov.src 通道 {s.get('k') if isinstance(s, dict) else s!r} 不在枚举")
            elif not isinstance(s.get("indep"), bool):
                bad.append(f"prov.src[{s.get('k')}] 缺 indep（布尔）")
    rv = p.get("review")
    if not isinstance(rv, dict):
        bad.append("prov.review 缺（复核状态必填）")
    else:
        if rv.get("by") not in BY:
            bad.append(f"prov.review.by={rv.get('by')!r} 不在 {sorted(BY)}")
        if rv.get("view") not in VIEWS:
            bad.append(f"prov.review.view={rv.get('view')!r} 不在 {sorted(VIEWS)}")
        if "blind" not in rv or rv["blind"] not in (True, False, None):
            bad.append("prov.review.blind 必须显式写 true／false／null（不知道写 null）")
    c = p.get("cands")
    if c is not None and not (isinstance(c, list) and all(isinstance(x, str) for x in c)):
        bad.append("prov.cands 要是字符串列表")
    return bad

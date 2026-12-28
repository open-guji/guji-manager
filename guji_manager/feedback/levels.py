"""事件级别：人裁（human）、已放行的 AI 钉（ai）、不算钉（None）。2026-11-26 统一口径（GM4 批量规则，CV0）。

**「算落定」的口径只在本模块定义一处**（2026-11-27 清理计划 1.8）：`event_level`／`counts_as_pin`／`settles_cell`。
cv `open_guji_cv.feedback.events.event_level`、中心库 `events.level` 虚拟列（guji-workspace-data#37，Worker 读时现算的落定条件读它）
与 Worker `pendinglive.ts` 的 `HUMAN_VS` 都是对本模块的**镜像**，改口径先改这里、再同改另三处；
`tests/test_event_levels.py` 用同一张用例矩阵逐条比对四处，已知的分歧登记在 `KNOWN_DIVERGENCES`，多一条少一条都会红。
本模块不经 `_cv` 取 cv 的函数：钉 0.7.x patch 线的执行机也要按同一口径数。

裁定事件的**来源三字段**（`payload.level／by／channel`）见 cv `doc/formats/裁定事件规范.md` §4.1；本模块的 `provenance()` 是
manager 写入点统一取这三个键的入口（`review/event_write.fill_provenance`、`ops/lib_backfill` 已在用；各书线脚本直写的事件未盘点）。

**口径（用户 2026-11-30 定）**：`payload.level` 回答「这个字是谁判的」，以 `by` 为准——`by` 是真人账号＝human，**含「AI 判字、真人点按钮确认」**
（`by` 记点按钮的人）；`by` 是 AI 名（`is_ai_by`）＝ai（AI 自己写入、没有真人点）；规则自动补＝machine。`reviewer`／`actor` 只记谁点的、经哪个入口写入。

- `counts_as_pin`（human 或 ai）：**会改产物、会把格藏出待审队列的读者都用它**（字形库入库、已裁、对勘状态、
  近似字、插图、冻结计数、人裁冲突）。与 11-26 前 cv 的 `counts_as_human` 同一集合，行为不变。
- `counts_as_human`（只认 human）：统计、评测（在线准确率真值、rough_bench 标签）用，AI 钉不混进「人裁」。
"""

from __future__ import annotations

from pathlib import Path

#: 「模型的判断」类来源（同 cv `events.MODEL_JUDGMENT_SOURCES`）：不算钉。
MODEL_JUDGMENT_SOURCES = frozenset({"vision", "llm", "knn_infer", "auto"})

#: `actor="model"` 而没写 `payload.level` 的老事件里，人授意的重写／重绑（字是人定的）：按批次名 `~` 前的部分认。
#: 用户 11-25 定「尽量批量处理不问我」，GM4 归类见 ai-team domain/GM/GM4/待审与裁定-数据表与工作流整理方案-2026-11-25.md §七。
#: **冻结（2026-11-30，用户定）**：不再增项；新批次一律在事件里声明 `payload.level`。表里与同类批次口径不一致的存量
#: （如 r80/r75/r79/r77-刻形 判 ai，而 r79-v01／r77-重绑 判 human）保持原样。
HUMAN_MODEL_BATCHES = frozenset({
    "H-mojibake-fix-20260927", "r74-v01", "r77-重绑", "r79-v01", "SJ-ry-rebind-1120", "SJ-sheldon-1123",
    "SJ-L1取消归一-human24", "SJ-v02-rebind-1124", "SJ-歲暫歸一-1125",
})
EVENT_LEVELS = ("human", "ai")

#: 2026-11-30（用户定，C1 来源三字段清理）：批次名（`~` 之前的部分）以这些前缀开头的事件，`event_level` 一律判 `ai`。
#: 来由：这四族共 402 条（`SJ-settle-1127-*` 含 `-ai2` 366、`SJ-circle-1127-*` 23、`SJ-lac-1129-*` 9、`SJ-pua-1129-*` 4）的
#: reviewer／by／voter 全是 AI 名、没有任何真人账号，却被 `cellvotes write` 标成 human，用户 11-30 定改判 ai。
#: **冻结，只收历史**，新批次一律靠写入点声明 `payload.level`，不往这里加。位置：在「`payload.source` 属模型判断来源」之后、
#: 读 `payload.level` 之前（lac／pua 显式写了 level=human，不先于它改不了）。与 cv `events.LEVEL_BATCH_OVERRIDES`、
#: 中心库 `events.level` 虚拟列（guji-workspace-data `d1/migrations/2026-11-30-events-level-batch-override.sql`）三处同表。
#: **12-01 例外加一族（用户 12-01 在 GM2 卡片上选「降为 AI（按 T1 做法）」）**：`ZM-cmpqc-*` 88 条（殿本 01／02 册 ZM 会话对校质检写的，
#: actor=user、没写 level，被推成 human，5 格盖掉了用户更早人裁）。中心库迁移 `d1/migrations/2026-12-01-events-level-zm-cmpqc.sql`。
#: 12-02（待用户点头）：`SJ-cmp-1201-*` 史記 26 条（agent 走 cellvotes 投票路径、投票人名不带 -AI，被记成 human）。迁移 `2026-12-02-events-level-sj-cmp-1201.sql`。
#: 同迁移再加 `SJ-歸一-1127*`（含 b／c）2,138 条：史記按用户「异体暂归一」码位改字，actor=model 却写了 level=human（CV0 12-02 定改 ai，待用户点头）。
LEVEL_BATCH_OVERRIDES = ("SJ-settle-1127-", "SJ-circle-1127-", "SJ-lac-1129-", "SJ-pua-1129-", "ZM-cmpqc-", "SJ-cmp-1201-", "SJ-歸一-1127",
                         "SJ-tail-1201-")



def is_ai_by(by) -> bool:
    """`payload.by` 是不是 AI 名。**这是命名约定，不是白名单**：AI 的 `by` 一律用 `claude-…` 或 `*-AI`（`anon:…-AI` 同理），
    人的账号（email、`member:…`、控制台登录名）不得带这些特征，否则会被当成 AI。

    判据（小写后）：含 `claude`；或以 `-ai` 结尾；或恰等于 `model`。空／None 返回 False。
    纯函数，cv `feedback/events.py` 有同名同逻辑镜像，改要两处一起改。"""
    if not by:
        return False
    s = str(by).strip().lower()
    if not s:
        return False
    return "claude" in s or s.endswith("-ai") or s == "model"

#: 来源三字段的合法取值（同 cv `events.PROVENANCE_LEVELS／PROVENANCE_CHANNELS`、`guji_feedback_event_v1.schema.json`）。
#: `machine`（规则自动补的）合法但**不算钉**，`event_level` 给 None。
PROVENANCE_LEVELS = ("human", "ai", "machine")
PROVENANCE_CHANNELS = ("console", "web_vote", "opinion", "script", "llm", "vision")

#: 人裁里算「定了这一格」的 `payload.v`（`kind=confirm`、`target.unit=cell`）。`feedback/web_votes.HUMAN_VS` 引用它；
#: Worker `pendinglive.ts` 的 `HUMAN_VS` 是镜像。
SETTLED_VS = ("confirm", "seg_defect", "not_a_char", "damaged", "figure", "unrec", "nochar_ack")

#: 无法识别字（认不出的字）：2026-12-06 用户定从 `v=figure`＋`unk` 拆成独立 `v=unrec`。第一期只改读口：
#: 两种写法都认，`unrec` 当作带 `unk` 的图片格处理（对 cv 同图片格，导出写 `unk`）。
FIGURE_VS = ("figure", "unrec")
UNK_DEFAULT_DESC = "无法识别"


def unk_of(p: dict) -> str:
    """无法识别字的描述：`v=unrec` 取 `unk`（没写取「无法识别」）；旧写法 `v=figure`＋`unk` 取 `unk`；其余空串。"""
    p = p or {}
    if p.get("v") == "unrec":
        return str(p.get("unk") or UNK_DEFAULT_DESC)
    if p.get("v") == "figure" and p.get("unk"):
        return str(p["unk"])
    return ""


def is_unrec_web_vote(p: dict) -> bool:
    """网页票「认不出」（channel=web_vote、v=unrec 或 figure＋空／默认描述「无法识别」）。用户 12-28：认不出不改字（CV0 12-24：看不清的票不算人裁无字），
    收单（crop_exclude）不为它写排除名单、导出不把现字换成 □；留现字挂网站待审。人写的带具体部件描述的 unk、真的非字票（figure 无 unk）不在此列。"""
    p = p or {}
    return (p.get("channel") == "web_vote" and p.get("v") in FIGURE_VS and bool(unk_of(p))
            and unk_of(p) == UNK_DEFAULT_DESC)


def event_level(e) -> str | None:
    """先认 `payload.level`；没有的：只有 `HUMAN_MODEL_BATCHES` 的批次算 human，其余 None（2026-12-11 去兜底）。看图结论、文意裁定、模型判断来源的给 None。`e` 可以是 Event，也可以是事件 dict。"""
    g = e.get if isinstance(e, dict) else (lambda k, d=None: getattr(e, k, d))
    if g("kind") in ("vision_check", "ctx_ruling", "vis_glyph", "wenyi_glyph"):   # vis_glyph：cv 第三步看图缓存（CV3 11-28），不算钉
        return None
    p = g("payload") or {}
    if p.get("source") in MODEL_JUDGMENT_SOURCES:
        return None
    if str(g("batch") or "").split("~", 1)[0].startswith(LEVEL_BATCH_OVERRIDES):     # 批次覆盖表（冻结，见上）
        return "ai"
    lv = p.get("level")
    if lv in EVENT_LEVELS:
        return lv
    if lv == "machine":      # 规则自动补的：不算钉（中心库 events.level 同样给 machine，Worker 只认 human／ai）
        return None
    if g("kind") in ("needs_review", "cell_review") or (
            g("kind") == "admit_candidate" and p.get("v") not in ("admit", "reject", "unclear")):
        return None          # 非裁定类（与 D1 events.level 一致）
    if str(g("batch") or "").split("~", 1)[0] in HUMAN_MODEL_BATCHES:   # 人授意批（236 条，冻结，见上）
        return "human"
    return None              # 没写 level：2026-12-11 起不再按 actor 推（推库闸已拒缺 level，库内已全回填）


def legacy_event_level(e) -> str | None:
    """2026-12-11 去兜底前的 event_level（缺 level 按 actor 推）。只给推库闸（判「旧口径会给级别」）和
    level_backfill（revert／对账）用；读口一律用 event_level。"""
    g = e.get if isinstance(e, dict) else (lambda k, d=None: getattr(e, k, d))
    if g("kind") in ("vision_check", "ctx_ruling", "vis_glyph", "wenyi_glyph"):
        return None
    p = g("payload") or {}
    if p.get("source") in MODEL_JUDGMENT_SOURCES:
        return None
    b = str(g("batch") or "").split("~", 1)[0]
    if b.startswith(LEVEL_BATCH_OVERRIDES):
        return "ai"
    lv = p.get("level")
    if lv in EVENT_LEVELS:
        return lv
    if lv == "machine":
        return None
    if g("actor") != "model":
        return "human"
    return "human" if b in HUMAN_MODEL_BATCHES else "ai"


#: 字形库冷启动种子（字形卡页人点，source=cold_start_char_card，GM4 12-06 口径、用户 12-10 定）：对字形库仍算人，
#: 但**不算对该格上下文的人裁**——AI 放行（文意判字、majority）不让它压住；待审扣除、统计里单列「种子」。
SEED_SOURCES = frozenset({"cold_start_char_card"})


def is_seed_event(e) -> bool:
    """事件是不是冷启动种子（`payload.source` 属 `SEED_SOURCES`）。`e` 可以是 Event 或事件 dict。"""
    g = e.get if isinstance(e, dict) else (lambda k, d=None: getattr(e, k, d))
    return (g("payload") or {}).get("source") in SEED_SOURCES


def counts_as_pin(e) -> bool:
    return event_level(e) is not None


def counts_as_human(e) -> bool:
    return event_level(e) == "human"


def is_human_truth(e) -> bool:
    """这条事件能不能当**人裁真值**（金标 label_origin、round_check／rate_history 的 truth、exp 人标）：按 level 认，
    **来源不明的当人裁**（项目规矩，12-22）。

    - `event_level` 是 human → 是；是 ai → 不是（AI 写成 actor=user 的不再当人裁：字貫 5.7 万、康熙 1,228 等，CV0 12-22）；
    - `event_level` 给 None（看图结论、模型判断来源、machine、非裁定类）→ 不是；
    - 没写 level 的老事件（`event_level` 对它给 None，但 `legacy_event_level` 按 actor 推得出）→ 按旧口径：
      非 model 的当人裁，免得把真人裁漏掉。
    `e` 可以是 Event 或事件 dict。"""
    g = e.get if isinstance(e, dict) else (lambda k, d=None: getattr(e, k, d))
    lv = event_level(e)
    if lv is not None:
        return lv == "human"
    if ((g("payload") or {}).get("level")) in ("machine",) or g("kind") in ("needs_review", "cell_review"):
        return False
    return legacy_event_level(e) == "human"


CLUSTER_BATCH_PREFIXES = ("cluster2-1223-", "sanshi-bigpair-1223-", "R-hs-cluster-1222", "R-kx-cluster-1223", "R-kx-cluster-1224",
                          "cf-variant-clicks-1224", "H-sheldon-sj-yinv-cluster-20261207", "H-sheldon-sj-guanm-cluster-20261207", "H-yao-cluster-1127", "H-variant-cluster-1124")


def is_cluster_click(e) -> bool:
    """整簇点选事件（用户点一簇、没逐格看图；不当逐格真值／金标）。认几种写法（GM2 12-24，CV0 定：level=human 加 not_gold）：
    payload.not_gold 或 payload.extra.not_gold 为真；payload.source／channel 是 cluster_judge；
    payload.evidence／extra 的 selection 是「整簇点选」；label_level 是 cluster_click_silver。`e` 可以是 Event 或事件 dict。"""
    g = e.get if isinstance(e, dict) else (lambda k, d=None: getattr(e, k, d))
    for k in ("batch", "id"):           # 老整簇批没写 not_gold（12-23 的 cluster2-1223-*、sanshi-bigpair-1223-*）：按批名／事件号前缀认
        v = str(g(k) or "")
        if v.startswith(CLUSTER_BATCH_PREFIXES) or v.startswith(tuple("evt_" + x for x in CLUSTER_BATCH_PREFIXES)):
            return True
    p = g("payload") or {}
    if not isinstance(p, dict):
        return False
    subs = [p] + [x for x in (p.get("extra"), p.get("evidence")) if isinstance(x, dict)]
    for d in subs:
        if d.get("not_gold") is True or d.get("selection") == "整簇点选" or d.get("label_level") == "cluster_click_silver":
            return True
        if d.get("source") == "cluster_judge" or d.get("channel") == "cluster_judge":
            return True
    return False


def settles_cell(e) -> bool:
    """这条事件算不算**把这一格落定**（网站待审读时现算、后台对账 resolved 都按它）：
    `kind=confirm`、单位是格、`payload.v ∈ SETTLED_VS`、且 `counts_as_pin`。`e` 可以是 Event 或事件 dict。

    注意「落定」不等于「配上了这格」：按身份配格要 `(书, 册, u)` 三元组，u 是册内唯一的，只按 u 配会跨册误配
    （见清理计划 v2 第一节）。本函数只回答**这条事件本身**够不够格，不管它配给哪一格。"""
    g = e.get if isinstance(e, dict) else (lambda k, d=None: getattr(e, k, d))
    if g("kind") != "confirm":
        return False
    t = g("target") or {}
    unit = t.get("unit") if isinstance(t, dict) else getattr(t, "unit", None)
    if unit != "cell":
        return False
    if (g("payload") or {}).get("v") not in SETTLED_VS:
        return False
    return counts_as_pin(e)


def provenance(level: str, by: str, channel: str) -> dict:
    """裁定事件的来源三字段（并进 `payload`）。取值不合法直接 ValueError——写入点用它，不要自己拼。"""
    if level not in PROVENANCE_LEVELS:
        raise ValueError(f"payload.level 须是 {PROVENANCE_LEVELS} 之一，拿到 {level!r}")
    if channel not in PROVENANCE_CHANNELS:
        raise ValueError(f"payload.channel 须是 {PROVENANCE_CHANNELS} 之一，拿到 {channel!r}")
    if not by or not str(by).strip():
        raise ValueError("payload.by 不能为空：写人的账号、模型名或脚本名")
    if level == "human" and is_ai_by(by):
        raise ValueError(f"level=human 时 by 必须是点按钮的人的账号，不能是 AI 名：{by!r}（AI 自己写入的用 level=ai）")
    return {"level": level, "by": str(by), "channel": channel}


#: 字形库 admissions.provenance 里「已退出样本」的前缀：人裁被撤后刻例退样本，来路改 human_revoked_<日期>（方案 C，12-22）。
#: 它以 "human" 开头，但**不是人裁**——凡「以 human 开头就当人裁」的判断都改走 is_human_prov／HUMAN_PROV_SQL。
#: human_stale_* 沿用旧口径（并回 human），要改先问 GM2。
REVOKED_PROV_PREFIX = "human_revoked_"


def is_human_prov(p) -> bool:
    """字形库来路是不是人裁：human、human_stale_* 算；human_revoked_*（已退样本）不算。"""
    s = str(p or "")
    return s.startswith("human") and not s.startswith(REVOKED_PROV_PREFIX)


#: 同上的 SQL 片段（列名按需 .format(col=...)）：provenance 是人裁。
HUMAN_PROV_SQL = "{col} LIKE 'human%' AND {col} NOT LIKE 'human\\_revoked\\_%' ESCAPE '\\'"


_NOLIB_F = Path(__file__).resolve().parent.parent.parent / "tools" / "dianjiao" / "ai_hold" / "不进字形库批名.txt"


from .. import ai_hold_dir as _ahd


def _nolib_prefixes() -> tuple:
    try:
        return tuple(x.strip() for x in _ahd.read_text(_NOLIB_F).splitlines() if x.strip() and not x.startswith("#"))
    except OSError:
        return ()


def is_no_lib_batch(e) -> bool:
    """批名（或事件号 evt_<批名>_…）命中「不进字形库批名.txt」→ True。

    **不带 ``*`` 的条目＝整批名全等**（2026-12-24 起，CV0／KX：旧规矩是前缀，``R-kx-cluster-1224`` 会连有效的 ``1224rb`` 一起挡）；
    要按前缀挡，条目里明写 ``*``（fnmatch 通配，如 ``zm-ai-confirm-20261223*``、``R-*-zuzi-ai-*``）。
    事件号 ``evt_<批名>_<序号>`` 先还原批名再比：有 ``batch`` 字段就用它；只有事件号时，不带 ``*`` 的条目认 ``<批名>_`` 开头（序号接在批名后的下划线之后），
    所以 ``evt_R-kx-cluster-1224_000251`` 命中 ``R-kx-cluster-1224``，``evt_R-kx-cluster-1224r_000251`` 不命中。
    **裸 ``*``（整本通配）一律忽略**：不许一条名单把所有批都挡了（方案 A，12-24）。已写入的行改不了标记，走这份名单。"""
    import fnmatch
    g = e.get if isinstance(e, dict) else (lambda k, d=None: getattr(e, k, d))
    pre = [x for x in _nolib_prefixes() if x.strip("*") and x != "*"]
    if not pre:
        return False
    batch = str(g("batch") or "")
    i = str(g("id") or "")
    eid = i[4:] if i.startswith("evt_") else ""      # 事件号去掉 evt_，剩 <批名>_<序号…>
    for x in pre:
        if "*" in x:
            if any(nm and fnmatch.fnmatchcase(nm, x) for nm in (batch, eid)):
                return True
        else:
            if batch == x or (eid and (eid == x or eid.startswith(x + "_"))):
                return True
    return False
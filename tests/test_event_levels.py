"""事件级别口径（2026-11-26，GM4 批量规则）：与 cv `events.event_level` 同表。"""
from types import SimpleNamespace

from guji_manager.feedback.levels import HUMAN_MODEL_BATCHES, counts_as_human, counts_as_pin, event_level


def _ev(batch, actor="model", kind="confirm", **p):
    return SimpleNamespace(kind=kind, actor=actor, batch=batch, payload={"v": "confirm", "shape": "公", **p})


def test_levels():
    assert len(HUMAN_MODEL_BATCHES) == 9
    assert event_level(_ev("r52-ctx2-2rounds")) is None            # 12-11 去兜底：没写 level 不再按 actor 推
    assert event_level(_ev("x", actor="user")) is None
    assert event_level(_ev("r52-ctx2-2rounds", level="ai")) == "ai"
    assert event_level(_ev("r77-重绑")) == event_level(_ev("SJ-歲暫歸一-1125~u")) == "human"   # 人授意批表
    assert event_level(_ev("r52-ctx2-2rounds", level="human")) == "human"
    assert event_level(_ev("r77-重绑", level="ai")) == "ai"
    assert event_level(_ev("x", actor="user", level="human")) == "human"
    assert event_level(_ev("x", source="vision")) is None and event_level(_ev("x", source="auto")) is None
    assert event_level(_ev("x", kind="vision_check", actor="user")) is None
    a = _ev("r59-ctx2", level="ai")
    assert counts_as_pin(a) and not counts_as_human(a)


def test_dict_events():
    d = {"kind": "confirm", "actor": "model", "batch": "r79-v01~u", "payload": {"v": "confirm"}}
    assert event_level(d) == "human"
    assert event_level({**d, "batch": "qtw-backfill-audit-d2"}) is None
    assert event_level({**d, "batch": "qtw-backfill-audit-d2", "payload": {"v": "confirm", "level": "ai"}}) == "ai"
    # 非裁定类：认 level 在先；没 level 的 note 三类给 None；带 level 的 admit_candidate 仍是人裁
    for k in ("needs_review", "cell_review"):
        assert event_level({"kind": k, "actor": "user", "batch": "x", "payload": {}}) is None
    ac = {"kind": "admit_candidate", "actor": "user", "batch": "x", "payload": {"v": "admit"}}
    assert event_level(ac) is None and event_level({**ac, "payload": {"v": "admit", "level": "human"}}) == "human"


def test_same_table_as_cv():
    """cv 有同一张表时必须一致（cv dev 2026-11-26 起有；patch 线 cv 没有就跳过）。"""
    import pytest
    ev = pytest.importorskip("open_guji_cv.feedback.events")
    if not hasattr(ev, "HUMAN_MODEL_BATCHES"):
        pytest.skip("cv 版本还没有 event_level")
    assert ev.HUMAN_MODEL_BATCHES == HUMAN_MODEL_BATCHES
    assert ev.MODEL_JUDGMENT_SOURCES == __import__("guji_manager.feedback.levels", fromlist=["x"]).MODEL_JUDGMENT_SOURCES


# ───────────────────────── 「算落定」四处一致（2026-11-27，清理计划 1.8）─────────────────────────
# 口径只在 guji_manager/feedback/levels.py 定义一处；cv `events.event_level`、中心库 `events.level` 虚拟列
# （Worker 读时现算的落定条件）、Worker `HUMAN_VS` 是镜像。下面用同一张用例矩阵逐条比对，分歧登记在 KNOWN_DIVERGENCES。
import itertools
import json
import re
import sqlite3
from pathlib import Path

import pytest

from guji_manager.feedback.levels import SETTLED_VS, provenance, settles_cell

#: 中心库 `events.level` 虚拟列表达式（拷自 guji-workspace-data `d1/migrations/2026-12-02-events-level-sj-cmp-1201.sql`（11-27 收窄、11-30 加批次覆盖表、12-01 加 ZM-cmpqc、12-02 加 SJ-cmp-1201；12-11 去 actor 兜底、ELSE NULL，见 `2026-12-11-events-level-drop-fallback.sql`）；
#: 同级目录有那个仓时 `test_sql_copy_matches_workspace_data` 核对这份拷贝没过期）。
LEVEL_SQL = """CASE
       WHEN stream = 'uid' THEN 'ledger'
       WHEN stream IN ('rulings', 'vision') THEN 'ai'
       WHEN json_extract(raw, '$.payload.source') IN ('auto', 'knn_infer') THEN 'machine'
       WHEN json_extract(raw, '$.payload.source') IN ('llm', 'vision') THEN 'model'
       WHEN (CASE WHEN instr(batch, '~') > 0 THEN substr(batch, 1, instr(batch, '~') - 1) ELSE batch END) LIKE 'SJ-settle-1127-%' OR (CASE WHEN instr(batch, '~') > 0 THEN substr(batch, 1, instr(batch, '~') - 1) ELSE batch END) LIKE 'SJ-circle-1127-%'
         OR (CASE WHEN instr(batch, '~') > 0 THEN substr(batch, 1, instr(batch, '~') - 1) ELSE batch END) LIKE 'SJ-lac-1129-%' OR (CASE WHEN instr(batch, '~') > 0 THEN substr(batch, 1, instr(batch, '~') - 1) ELSE batch END) LIKE 'SJ-pua-1129-%'
         OR (CASE WHEN instr(batch, '~') > 0 THEN substr(batch, 1, instr(batch, '~') - 1) ELSE batch END) LIKE 'ZM-cmpqc-%'
         OR (CASE WHEN instr(batch, '~') > 0 THEN substr(batch, 1, instr(batch, '~') - 1) ELSE batch END) LIKE 'SJ-cmp-1201-%'
         OR (CASE WHEN instr(batch, '~') > 0 THEN substr(batch, 1, instr(batch, '~') - 1) ELSE batch END) LIKE 'SJ-歸一-1127%'
         OR (CASE WHEN instr(batch, '~') > 0 THEN substr(batch, 1, instr(batch, '~') - 1) ELSE batch END) LIKE 'SJ-tail-1201-%' THEN 'ai'
       WHEN json_extract(raw, '$.payload.level') IN ('human', 'ai', 'machine') THEN json_extract(raw, '$.payload.level')
       WHEN kind IN ('needs_review', 'cell_review', 'admit_candidate') THEN 'note'
       WHEN (CASE WHEN instr(batch, '~') > 0 THEN substr(batch, 1, instr(batch, '~') - 1) ELSE batch END) IN (
            'H-mojibake-fix-20260927', 'r74-v01', 'r77-重绑', 'r79-v01', 'SJ-ry-rebind-1120', 'SJ-sheldon-1123',
            'SJ-L1取消归一-human24', 'SJ-v02-rebind-1124', 'SJ-歲暫歸一-1125') THEN 'human'
       ELSE NULL END"""


def _matrix():
    """格上 confirm（v=confirm）的各种来源组合：actor × 批次 × payload.source × payload.level。"""
    for actor, batch, source, level in itertools.product(
            ("user", "model", None), ("x-batch", "r77-重绑~u", "SJ-settle-1127-ai2", "SJ-lac-1129-03~u", "SJ-settle-1128-01"),
            (None, "auto", "knn_infer", "llm", "vision", "网站精校意见"), (None, "human", "ai", "machine", "bogus")):
        p = {"v": "confirm", "shape": "公"}
        if source:
            p["source"] = source
        if level:
            p["level"] = level
        yield {"kind": "confirm", "actor": actor, "batch": batch, "stream": "events",
               "target": {"unit": "cell", "key": "v1:1:1:1"}, "payload": p}


def _sql_settled(rows):
    """Worker 落定条件在中心库里的等价式：stream=events、kind=confirm、level∈(human,ai)、v∈HUMAN_VS、unit=cell。"""
    db = sqlite3.connect(":memory:")
    db.execute(f"CREATE TABLE events (id INTEGER, stream TEXT, kind TEXT, actor TEXT, batch TEXT, raw TEXT, "
               f"level TEXT GENERATED ALWAYS AS ({LEVEL_SQL}) VIRTUAL)")
    for i, r in enumerate(rows):
        raw = {"payload": r["payload"], "target": r["target"]}
        db.execute("INSERT INTO events (id, stream, kind, actor, batch, raw) VALUES (?,?,?,?,?,?)",
                   (i, r["stream"], r["kind"], r["actor"], r["batch"], json.dumps(raw, ensure_ascii=False)))
    out = {}
    for i, lv, v, unit in db.execute(
            "SELECT id, level, json_extract(raw,'$.payload.v'), json_extract(raw,'$.target.unit') FROM events"):
        out[i] = (lv, lv in ("human", "ai") and v in SETTLED_VS and unit == "cell")
    return out


def _category(r, py, sql_lv):
    p = r["payload"]
    src, lv = p.get("source"), p.get("level")
    if lv in ("human", "ai"):
        return "explicit-level-beats-source-in-db"      # 写了 level：库里以 level 为准，Python 先看 source
    if r["actor"] == "model":
        return "model-llm-vision-source-is-ai-in-db"    # actor=model＋source llm／vision：库里算 ai，Python 不算钉
    return "user-with-model-source-is-human-in-db"      # actor≠model＋source 是模型判断来源：库里算 human，Python 不算钉


#: 已知分歧（manager Python 算「不落定」、中心库／Worker 算「落定」；反过来的一条没有）。**这是 11-27 摸底，不是设计**：
#: 要不要拉齐、往哪边拉，等协调者／用户定；拉齐后把对应项删掉，这个测试会因「少了一类」提醒你。
KNOWN_DIVERGENCES: set[str] = set()   # 11-27 用户定收窄，库表达式已改成与本模块一致（guji-workspace-data #47）


def test_manager_vs_central_db_level():
    probe = {"stream": "events", "kind": "confirm", "actor": "user", "batch": "x", "payload": {"v": "confirm"},
             "target": {"unit": "cell"}}
    if _sql_settled([probe])[0][0] == "human":
        pytest.skip("库表达式（LEVEL_SQL）还没去兜底：等 CV0 的 D1 迁移（12-11）同步进来后本测试生效")
    rows = list(_matrix())
    sql = _sql_settled(rows)
    cats, reverse = set(), []
    for i, r in enumerate(rows):
        py = settles_cell(r)
        lv, db_settled = sql[i]
        if py == db_settled:
            continue
        if py and not db_settled:
            reverse.append((r, lv))
        else:
            cats.add(_category(r, py, lv))
    assert not reverse, f"manager 算落定而库里不算（不该有）：{reverse[:3]}"
    assert cats == KNOWN_DIVERGENCES, f"分歧类别变了：多了 {cats - KNOWN_DIVERGENCES}，少了 {KNOWN_DIVERGENCES - cats}"


def test_manager_vs_cv_event_level():
    ev = pytest.importorskip("open_guji_cv.feedback.events")
    if not hasattr(ev, "PROVENANCE_LEVELS"):
        pytest.skip("cv 版本还没有来源三字段（11-27）")
    if ev.event_level(SimpleNamespace(kind="confirm", actor="user", batch="x", payload={"v": "confirm"})) == "human":
        pytest.skip("cv 的 event_level 还没去兜底：等 CV0 的 cv 改动（12-11）发出后本测试生效")
    for r in _matrix():
        cv_e = SimpleNamespace(kind=r["kind"], actor=r["actor"] or "user", batch=r["batch"], payload=r["payload"])
        mine = SimpleNamespace(**{**cv_e.__dict__, "actor": r["actor"] or "user"})
        assert ev.event_level(cv_e) == event_level(mine) == event_level({**r, "actor": r["actor"] or "user"}), r
    assert tuple(ev.PROVENANCE_LEVELS) == ("human", "ai", "machine")
    assert tuple(ev.PROVENANCE_CHANNELS) == ("console", "web_vote", "opinion", "script", "llm", "vision")
    from guji_manager.feedback.levels import PROVENANCE_CHANNELS, PROVENANCE_LEVELS
    assert (tuple(ev.PROVENANCE_LEVELS), tuple(ev.PROVENANCE_CHANNELS)) == (PROVENANCE_LEVELS, PROVENANCE_CHANNELS)


def test_machine_level_does_not_settle():
    r = next(x for x in _matrix() if x["payload"].get("level") == "machine" and x["actor"] == "user"
             and "source" not in x["payload"])
    assert event_level(r) is None and not settles_cell(r)


def test_settles_cell_conditions():
    base = {"kind": "confirm", "actor": "user", "batch": "b", "target": {"unit": "cell"},
            "payload": {"v": "confirm", "level": "human"}}
    assert settles_cell(base)
    assert not settles_cell({**base, "kind": "cell_review"})
    assert not settles_cell({**base, "target": {"unit": "page"}})
    assert not settles_cell({**base, "payload": {"v": "skip"}})
    assert not settles_cell({**base, "payload": {"v": "confirm", "level": "machine"}})
    assert settles_cell({**base, "actor": "model", "payload": {"v": "damaged", "level": "ai"}})


def test_provenance_helper():
    assert provenance("human", "a@b.c", "console") == {"level": "human", "by": "a@b.c", "channel": "console"}
    for bad in (("robot", "x", "console"), ("ai", "x", "fax"), ("ai", "", "llm")):
        with pytest.raises(ValueError):
            provenance(*bad)


def _workspace_data_dir():
    import os
    for c in (os.environ.get("GUJI_WORKSPACE_DATA_DIR"), Path(__file__).resolve().parents[2] / "guji-workspace-data"):
        if c and (Path(c) / "d1").is_dir():
            return Path(c)
    return None


@pytest.mark.local_state
def test_sql_copy_matches_workspace_data():
    """上面拷的表达式、Worker 的 HUMAN_VS 与 guji-workspace-data 里的现行版一致（同级目录没有那个仓就跳过）。"""
    d = _workspace_data_dir()
    if d is None:
        pytest.skip("找不到 guji-workspace-data（可设 GUJI_WORKSPACE_DATA_DIR）")
    mig = (d / "d1/migrations/2026-12-02-events-level-sj-cmp-1201.sql").read_text(encoding="utf-8")
    m = re.search(r"ADD COLUMN level TEXT GENERATED ALWAYS AS \((.*?)\) VIRTUAL", mig, re.S)
    assert m and m.group(1).strip() == LEVEL_SQL.strip(), "中心库 events.level 表达式变了：同步本文件 LEVEL_SQL，并重看 KNOWN_DIVERGENCES"
    ts = (d / "worker/src/pendinglive.ts").read_text(encoding="utf-8")
    m = re.search(r"export const HUMAN_VS = \[(.*?)\]", ts, re.S)
    assert m and tuple(re.findall(r'"([^"]+)"', m.group(1))) == SETTLED_VS, "Worker HUMAN_VS 与 levels.SETTLED_VS 不一致"


def test_batch_override_table_makes_four_families_ai():
    """11-30 批次覆盖表：四族（含 ~ 后缀、-ai2）一律 ai，且先于 payload.level（lac／pua 显式写了 human）；前缀不含的不改判。"""
    base = {"kind": "confirm", "actor": "user", "target": {"unit": "cell"}, "payload": {"v": "confirm", "level": "human"}}
    for b in ("SJ-settle-1127-07", "SJ-settle-1127-ai2", "SJ-circle-1127-14~u", "SJ-lac-1129-02", "SJ-pua-1129-01"):
        assert event_level({**base, "batch": b}) == "ai", b
    for b in ("SJ-settle-1128-01", "SJ-settle-1127", "SJ-lac-1130-01", "x", "ZM-cmpqcx", "ZM-cmp"):
        assert event_level({**base, "batch": b}) == "human", b
    # 12-01：ZM-cmpqc-*（ZM 会话对校质检，用户定改判 ai）
    for b in ("ZM-cmpqc-vol01-2026-11-12", "ZM-cmpqc-vol01-73-2026-11-12~u", "ZM-cmpqc-vol02-2026-11-12", "SJ-cmp-1201-01", "SJ-cmp-1201-42~u", "SJ-歸一-1127", "SJ-歸一-1127b", "SJ-歸一-1127c~u",
              "SJ-tail-1201-41"):
        assert event_level({**base, "batch": b}) == "ai", b
    # 12-02：SJ-unrec-1130、SJ-3a-1130 不在表里；wiki／ref2／ref2b 第二步再定
    for b in ("SJ-unrec-1130-21", "SJ-3a-1130-01", "SJ-wiki-1130-21", "SJ-ref2-1130-04", "SJ-ref2b-1130-02"):
        assert event_level({**base, "batch": b}) == "human", b
    # 模型判断来源仍先于覆盖表
    assert event_level({**base, "batch": "SJ-lac-1129-02", "payload": {"v": "confirm", "level": "human", "source": "llm"}}) is None


def test_is_ai_by_naming_convention():
    from guji_manager.feedback.levels import is_ai_by
    for ai in ("claude-sj-settle", "Claude", "SJ-settle-1127-AI", "anon:SJ-lac-1129-AI", "model", "  MODEL "):
        assert is_ai_by(ai), ai
    for human in (None, "", "  ", "a@b.c", "member:AB12CD34", "anon:3f2a9c", "sheldon", "console-user"):
        assert not is_ai_by(human), human


def test_provenance_human_by_must_not_be_ai_name():
    for ai_by in ("claude-x", "SJ-lac-1129-AI", "model"):
        with pytest.raises(ValueError, match="AI 名"):
            provenance("human", ai_by, "console")
    assert provenance("ai", "SJ-lac-1129-AI", "llm")["level"] == "ai"            # AI 自己写入 → ai 可以
    assert provenance("human", "a@b.c", "console")["level"] == "human"           # 真人点（含 AI 判字、人点确认）→ human


def test_fill_provenance_level_follows_by():
    from guji_manager.review.event_write import fill_provenance
    from guji_manager.review.event_write import BadRequest
    mk = lambda **kw: fill_provenance({"v": "confirm", "shape": "公", **kw}, reviewer=kw.pop("reviewer", None), kind="confirm", unit="cell")
    assert mk(reviewer="a@b.c")["level"] == "human"                              # 控制台真人点
    assert fill_provenance({"v": "confirm"}, reviewer="claude-sj", kind="confirm", unit="cell")["level"] == "ai"   # by 是 AI 名：缺省判 ai
    with pytest.raises(BadRequest):                                              # 显式 human 而 by 是 AI 名：拒写
        fill_provenance({"v": "confirm", "level": "human"}, reviewer="claude-sj", kind="confirm", unit="cell")
    assert fill_provenance({"v": "confirm", "level": "ai", "by": "claude-x", "channel": "llm"}, reviewer=None, kind="confirm", unit="cell")["level"] == "ai"


def test_web_vote_draft_level_by_voter_identity():
    from guji_manager.feedback.web_votes import Draft
    human_vote = {"voter": "0123456789abcdef", "choice": "char"}                   # 匿名读者（16 位十六进制）→ by=anon:…（非 AI 名）
    ai_vote = {"voter": "SJ-lac-1129-AI", "choice": "char"}                      # AI 道的「投票人」
    row = lambda votes: Draft(key="v1:1:1:1", a="1:1:1", payload={"v": "confirm", "shape": "公"}, votes=votes).row("测试")
    assert row([human_vote])["level"] == "reader"                                # 非本人匿名号只记读者级（CV0 12-25）
    assert row([ai_vote])["level"] == "ai"
    assert row([ai_vote, human_vote])["level"] == "reader"
    assert row([ai_vote, {"voter": "ABCDEF23", "choice": "char"}])["level"] == "human"  # 会员票算人裁

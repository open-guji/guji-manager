"""推库前按事件模型校验（2026-12-01，CV0 要；有意收紧）。

起因：MJ 写了 6 条 ``actor="MJ"``、``payload.level="ai"`` 的事件进了中心库，cv ``Event`` 模型的 ``actor`` 只收
``user／model／align``，GM4 定时 collect 读到就整轮停。写库入口（``importer.import_scans``：``db push``／``db sync``／
``--only``／git 导入都过）以后在写之前逐行过一遍：

- 事件形状的流（``feedback/{events,vision,rulings,vis_glyph,wenyi}/*.jsonl``，与 ``feedback.lint`` 同一批目录）里
  **这次要新写或改写的行**按 cv ``Event`` 模型校验（``actor``、``kind`` 按枚举，``target`` 必填等）；
- ``payload.level``／``payload.channel`` 写了就必须在枚举里（``feedback.levels.PROVENANCE_LEVELS／CHANNELS``）；
- 组合（12-02，CV4 要）：``actor=model`` 不许配 ``payload.level=human``；
- 必填（12-09，CV0 定，为去读口「缺 level 按 actor 推」兜底）：``payload.level`` 没写、而现行读口要靠兜底推出级别的
  （``event_level`` 不是 None）一律拒推。不要求的：看图结论／文意裁定／模型判断来源／``level=machine`` 这类本来就没有级别的，
  批次覆盖表里的，人授意批（``HUMAN_MODEL_BATCHES``，actor=model 配不了 level=human，仍由批次表认），以及非裁定类
  （needs_review／cell_review／admit_candidate）。

不合规整次拒推（``InvalidEventRefused``），报清每条的文件:行、事件 id、批次和原因。库里已有、这次没动的行不查
（存量坏行另行处理，不在推库时顺手改）。应急放行 ``GUJI_ALLOW_INVALID_EVENTS=1``（只给知道自己在干什么的人）。
"""
from __future__ import annotations

import json
from dataclasses import dataclass

#: 事件形状的流（``scope._events`` 的 stream 列：feedback 下第二段目录名）
EVENT_STREAMS = frozenset({"events", "vision", "rulings", "vis_glyph", "wenyi"})
ALLOW_INVALID_ENV = "GUJI_ALLOW_INVALID_EVENTS"


class InvalidEventRefused(RuntimeError):
    """这次推库里有不合事件模型的行（2026-12-01，CV0 要、GM2 做）。"""


@dataclass
class BadEvent:
    path: str
    line: int
    id: str | None
    batch: str | None
    reason: str

    def show(self) -> str:
        return f"{self.path}:{self.line} {self.id or '（无 id）'}（批 {self.batch or '?'}）：{self.reason}"


def _enums():
    from ..feedback.levels import PROVENANCE_CHANNELS, PROVENANCE_LEVELS
    return PROVENANCE_LEVELS, PROVENANCE_CHANNELS


def check_event(rec) -> str | None:
    """一条事件（dict 或 JSON 串）不合规的原因；合规返回 None。"""
    if isinstance(rec, (str, bytes)):
        try:
            rec = json.loads(rec)
        except ValueError as e:
            return f"不是合法 JSON（{e}）"
    if not isinstance(rec, dict):
        return "不是 JSON 对象"
    from .._cv import Event
    from pydantic import ValidationError
    try:
        Event.model_validate(rec)
    except ValidationError as e:
        bits = []
        for err in e.errors()[:4]:
            loc = ".".join(str(x) for x in err.get("loc", ())) or "（整条）"
            got = err.get("input")
            bits.append(f"{loc}：{err.get('msg')}" + (f"（拿到 {got!r}）" if isinstance(got, (str, int, float)) else ""))
        return "不合 Event 模型：" + "；".join(bits)
    p = rec.get("payload") if isinstance(rec.get("payload"), dict) else {}
    levels, channels = _enums()
    if p.get("level") not in (None, "") and p["level"] not in levels:
        return f"payload.level={p['level']!r} 不在 {levels} 里"
    if p.get("channel") not in (None, "") and p["channel"] not in channels:
        return f"payload.channel={p['channel']!r} 不在 {channels} 里"
    if rec.get("actor") == "model" and p.get("level") == "human":
        # 来源三字段组合（12-02，CV4 要）：模型写的不能自称人裁。史記 SJ-歸一-1127 2,138 条就是这样进的库。
        # 人授意的重写／重绑照抄人裁时 actor 写 user、reviewer 写原 by（ruling_anchor／ruling_hits 的做法）。
        return "actor=model 却写 payload.level=human（模型写的不能记成人裁；照抄人裁请写 actor=user＋reviewer）"
    if p.get("level") in (None, "") and _needs_level(rec):
        return ("没写 payload.level（人写 level=human、AI 写 level=ai、规则写 level=machine；"
                "用 feedback.levels.provenance 生成三字段，别靠读口按 actor 推）")
    return None


#: 非裁定类事件：不要求写级别（同 level_backfill.NOTE_KINDS）
_NOTE_KINDS = frozenset({"needs_review", "cell_review", "admit_candidate"})


def is_note_kind(rec: dict) -> bool:
    """非裁定类：needs_review／cell_review，以及没给 admit/reject/unclear 裁决的 admit_candidate。
    有裁决的 admit_candidate 是人裁（replay.latest_candidate_verdicts 读），要写 level。"""
    k = rec.get("kind")
    if k == "admit_candidate":
        return (rec.get("payload") or {}).get("v") not in ("admit", "reject", "unclear")
    return k in _NOTE_KINDS


def _needs_level(rec: dict) -> bool:
    """没写 level、而去兜底前的读口（按 actor 推）会给出级别的事件：要补写 level 才放行。"""
    if is_note_kind(rec):
        return False
    from ..feedback.levels import HUMAN_MODEL_BATCHES, LEVEL_BATCH_OVERRIDES, legacy_event_level
    b = str(rec.get("batch") or "").split("~", 1)[0]
    if b.startswith(LEVEL_BATCH_OVERRIDES) or b in HUMAN_MODEL_BATCHES:
        return False
    return legacy_event_level(rec) is not None


def bad_rows(rows) -> list[BadEvent]:
    """``scope.Row`` 里事件形状的行逐条校验，返回不合规的。"""
    out: list[BadEvent] = []
    for r in rows:
        stream = "rulings" if r.tbl == "ctx_ruling" else (r.cols or {}).get("stream")   # ctx_ruling 表没有 stream 列（12-15 拆出）
        if r.tbl not in ("events", "ctx_ruling") or stream not in EVENT_STREAMS:
            continue
        why = check_event(r.doc if isinstance(r.doc, dict) else r.raw)
        if why:
            d = r.doc if isinstance(r.doc, dict) else {}
            if not d:
                try:
                    d = json.loads(r.raw)
                except ValueError:
                    d = {}
            out.append(BadEvent(r.src_path, (r.src_line or 0) + 1, d.get("id"), d.get("batch"), why))   # src_line 从 0 数
    return out


def refuse_message(bad: list[BadEvent]) -> str:
    shown = "\n".join("  " + b.show() for b in bad[:20])
    return (f"这次推库有 {len(bad)} 条事件不合事件模型（actor 只收 user／model／align，kind、level、channel 按枚举），"
            f"整次拒推：\n{shown}{chr(10) + '  …' if len(bad) > 20 else ''}\n"
            f"改正写法后再推（人还是 AI 写在 payload.level／by，actor 写 user／model；用 feedback.levels.provenance 生成三字段）。"
            f"应急放行 {ALLOW_INVALID_ENV}=1。")

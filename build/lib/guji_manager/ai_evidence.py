"""AI 级（level=ai）裁定入字形库前的「有没有看图以外的依据」判法（CV3 12-24；用户 12-24 13:44 PST 在 CV0 项目答
「AI 只看图认字不算放行依据」，CV0 21:51Z 转述；保守版定义，GM3／CV0 有别的意见再改）。

只看图＝事件没有下面任何一条看图以外的依据：
- `basis` 是文意类（`glyph_wenyi`、`wenyi…`）；
- AI 字＝整理本／参校本字（payload `ref`）；
- AI 字＝机器首选（payload `machine`），且与其他候选不是易混对（丸九、太大…，同 ai_hold.EASY_CONFUSED_PAIRS）。
读不到依据的按只看图算（先不收，以后补得回来，收错了难撤）。用户单独答过的批可以落书文，但纯看图的同样不进库当刻例（CV0 12-24 21:53Z）。basis 缺失按没有算。
叶子模块：只在 consumers 里调；返回依据类别（记进 evidence.ai_basis），None＝只看图。"""
from __future__ import annotations

import json
import os

#: 无论有没有 ref／machine 同字，都不进刻例的 basis（异体分类器通道）
NEVER_EXEMPLAR_BASIS = frozenset({"variant_classifier"})


def pool_on() -> bool:
    return os.environ.get("GUJI_AI_VISION_POOL", "1") != "0"


def ai_evidence(payload, shape: str, batch: str | None = None) -> str | None:
    """依据类别：「文意」「整理本同字」「机器首选同字」；没有＝None（只看图）。"""
    p = payload or {}
    if isinstance(p, str):
        try:
            p = json.loads(p)
        except ValueError:
            p = {}
    basis = str(p.get("basis") or "")
    if basis in NEVER_EXEMPLAR_BASIS:      # 分类器自己放的格不能当刻例：否则拿自己的判断训练和佐证自己（协调者 12-24 转 CV0；与登记的同义异体照旧全挡并行）
        return None
    if basis == "glyph_wenyi" or basis.startswith("wenyi") or p.get("basis_class") == "文意":     # 结构化字段 basis_class（GM3 12-24）；「全书固定写法」不在入库三项里，入库不收
        return "文意"
    # basis 是 ai_hold.vision_only_basis()（vision／carved_form／blind2／jiazhu_song，同一张表）或缺失：只能看整理本／机器首选同字
    ref, mach = str(p.get("ref") or ""), str(p.get("machine") or "")
    # 只看图的判法与 ai_hold.vision_only_unbacked／vision_only_basis（同一张表，land-web、collect 共用）一致：
    # 表里的 basis（vision／carved_form／blind2／jiazhu_song…）没有整理本／参校同字＝只看图。入库比落字严：
    # basis 不在表里（也不是文意类）同样要求三项依据之一，basis 缺失按没有算（CV0 12-24 21:53Z），所以不套「不在表里按非只看图」。
    if ref and ref == shape:
        return "整理本同字"
    if mach and mach == shape:
        try:
            from .ai_hold import EASY_CONFUSED_PAIRS
        except Exception:      # noqa: BLE001
            EASY_CONFUSED_PAIRS = frozenset()
        others = {x for x in (ref, *(p.get("cand") or "")) if x and x != shape}
        if not any(frozenset((shape, x)) in EASY_CONFUSED_PAIRS for x in others):
            return "机器首选同字"
    return None

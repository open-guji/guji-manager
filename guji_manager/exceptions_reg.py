# -*- coding: utf-8 -*-
"""例外登记：「某书/册/页/批暂时不落、暂时不放行」这类临时措施的唯一登记处（GM3 12-27，用户 12-27 同意：默认 30 天到期、到期自动按更严办）。

登记表就是 ``tools/dianjiao/main_audit_例外.tsv``（GM2 指定沿用，不另起文件）。每行一个例外，字段全部必填：
编号、机制、书、ws、册、范围、覆盖对象、原因、批准出处、负责人、创建、到期、到期后、退出条件、状态、位置。

* 「到期后」写明更严的方向：停落、跳过、不入字形库、暂停类＝**续停并报警，不是放开**；放行口、豁免到期＝关闭。**到期永不自动放宽**。
* 默认有效期 30 天，最长 90 天；到期前 3 天告警；``状态=待核`` ＝ 出处或条件没核实（不当作过期撤掉）。
* ``guji policy lint`` 一并检查本表；``guji policy exceptions`` 列出。
* 同一表还供 ``ops/main_vs_booktext`` 读「有意不标 main 的册」（机制=main_audit）。
"""
from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

REG = Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "main_audit_例外.tsv"
FIELDS = ["编号", "机制", "书", "ws", "册", "范围", "覆盖对象", "原因", "批准出处", "负责人", "创建", "到期", "到期后", "退出条件", "状态", "位置"]
MAX_DAYS = 90
STRICT_WORDS = ("续停", "继续", "关闭", "不放开", "不自动放")


def load(path: Path | None = None) -> list[dict]:
    try:
        with open(path or REG, encoding="utf-8", newline="") as f:
            return [r for r in csv.DictReader(f, delimiter="\t")]
    except OSError:
        return []


def lint(rows: list[dict] | None = None, today: str | None = None) -> dict:
    """→ {"error":[…], "warn":[…]}。过期是 error（须复核续期或按「到期后」处理）；3 天内到期、待核是 warn。"""
    rows = load() if rows is None else rows
    today = today or date.today().isoformat()
    err: list[str] = []
    warn: list[str] = []
    seen: dict = {}
    for r in rows:
        i = r.get("编号") or "?"
        if not r.get("编号"):
            # 旧格式行（书/ws/册/原因 四列）：只给 main_audit 读，提示迁移
            warn.append(f"例外行没有编号（旧四列格式）：{r.get('书')} {r.get('ws')} {r.get('册')}")
            continue
        for f in FIELDS:
            if not (r.get(f) or "").strip():
                err.append(f"{i} 缺字段 {f}")
        if i in seen:
            err.append(f"{i} 编号重复")
        seen[i] = 1
        key = (r.get("机制"), r.get("ws"), r.get("册"), r.get("范围"))
        if key in seen:
            err.append(f"{i} 与 {seen[key]} 重复（机制、ws、册、范围相同）")
        seen[key] = i
        c, x = r.get("创建") or "", r.get("到期") or ""
        try:
            dc, dx = date.fromisoformat(c), date.fromisoformat(x)
        except ValueError:
            err.append(f"{i} 日期格式不对（创建 {c}／到期 {x}）")
            continue
        if (dx - dc).days > MAX_DAYS:
            err.append(f"{i} 有效期 {(dx - dc).days} 天，超过上限 {MAX_DAYS}")
        if x < today:
            err.append(f"{i} 已过期（{x}）：到期后＝{r.get('到期后')}；须复核并续期（写明出处），不会自动放开")
        elif x < (date.fromisoformat(today) + timedelta(days=3)).isoformat():
            warn.append(f"{i} 3 天内到期（{x}）")
        if not any(w in (r.get("到期后") or "") for w in STRICT_WORDS):
            err.append(f"{i} 「到期后」没写更严的方向：{r.get('到期后')!r}")
        if r.get("状态") == "待核":
            warn.append(f"{i} 状态待核：{r.get('机制')} {r.get('书')}（{r.get('覆盖对象')[:30]}）")
    return {"error": err, "warn": warn}

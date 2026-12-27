# -*- coding: utf-8 -*-
"""例外登记的检查（GM3 12-27；GM2、GM4 定：例外登记只留一张＝账校准登记表）。

登记表＝``tools/dianjiao/ai_hold/账校准登记表.tsv``（``account_registry``）。每行一个例外：页／u 粒度（原停落名单、换图待核）
和「机制」粒度（书／册／通道级：换包暂停、收单 --no-ai、夹注 AI 暂停、跳过册、不入字形库…）共用一套扩列：
类型（停落／豁免）、机制、覆盖对象、批准出处、负责人、到期、到期后、核实。

* 「到期后」写明更严的方向：**停落类到期＝续停并报警，不是放开**；豁免类（放行口）到期＝关闭、回到更严。到期永不自动放宽。
* 默认有效期 30 天，最长 90 天；到期前 3 天告警；``核实=待核``＝出处或条件没核实（告警，不当作过期撤掉）。
* 一次性 ``--waive`` 只写工作区 ``reports/_waivers.tsv``（一次运行有效，不进本表，免得执行机弄脏仓）。
* ``guji policy lint`` 一并检查；``guji policy exceptions`` 列出机制行。``ops/main_vs_booktext`` 读 机制=main_audit 的行。
"""
from __future__ import annotations

from datetime import date, timedelta

from . import account_registry as R

MAX_DAYS = 90
STRICT_WORDS = ("续停", "继续", "关闭", "不放开", "不自动放")


def load(path=None) -> list[dict]:
    R.read(path or R.REGISTRY_F)          # 读不出就抛 RegistryUnreadable（lint 把它当错误，不当「没有例外」）
    return [dict(zip(R.HEADER, c)) for c in R._rows(path or R.REGISTRY_F, len(R.HEADER))]


def today() -> str:
    return date.today().isoformat()


def live(key: str, rows: list[dict] | None = None) -> bool:
    """放行类例外（类型＝豁免）现在还有效吗：登记里有这条且没到期才算。**读不到、没登记、已到期都当「无效」＝按更严办**，
    所以代码里的放行口要靠它才开（到期自动关闭，不靠人记得撤）。"""
    try:
        ms = mechanisms(rows)
    except Exception:  # noqa: BLE001 —— 登记表缺失／空／乱码＝放行口一律关闭（GM2 12-27）
        return False
    for r in ms:
        if r["键"] == key:
            return bool(r.get("到期")) and r["到期"] >= today()
    return False


def mechanisms(rows: list[dict] | None = None) -> list[dict]:
    return [r for r in (load() if rows is None else rows) if r["粒度"] == "机制"]


def lint(rows: list[dict] | None = None, today: str | None = None) -> dict:
    """→ {"error":[…], "warn":[…]}。过期是 error（须复核续期或按「到期后」处理）；3 天内到期、待核是 warn。"""
    rows = load() if rows is None else rows
    today = today or date.today().isoformat()
    soon = (date.fromisoformat(today) + timedelta(days=3)).isoformat()
    err: list[str] = []
    warn: list[str] = []
    seen: dict = {}
    expired_pages = 0
    for r in rows:
        mech = r["粒度"] == "机制"
        i = r["键"] if mech else f"{r['书']}/{r['册']}/{r['粒度']}{r['键']}"
        need = ["类型", "批准出处", "负责人", "到期", "到期后"] + (["机制", "覆盖对象", "原因", "解除条件", "登记时间"] if mech else [])
        miss = [f for f in need if not (r.get(f) or "").strip()]
        if miss:
            err.append(f"{i} 缺字段：{'、'.join(miss)}")
            continue
        if r["类型"] not in R.TYPES:
            err.append(f"{i} 类型 {r['类型']!r} 不在 {R.TYPES}")
        if mech:
            if r["状态"] not in R.EXC_STATES:
                err.append(f"{i} 机制行状态 {r['状态']!r} 不在 {R.EXC_STATES}")
            if r["键"] in seen:
                err.append(f"{i} 编号重复")
            seen[r["键"]] = 1
        try:
            dx = date.fromisoformat(r["到期"])
            dc = date.fromisoformat(r["登记时间"]) if r.get("登记时间") else None
        except ValueError:
            err.append(f"{i} 日期格式不对（登记时间 {r.get('登记时间')}／到期 {r['到期']}）")
            continue
        if dc and (dx - dc).days > MAX_DAYS:
            err.append(f"{i} 有效期 {(dx - dc).days} 天，超过上限 {MAX_DAYS}")
        if not any(w in r["到期后"] for w in STRICT_WORDS):
            err.append(f"{i} 「到期后」没写更严的方向：{r['到期后']!r}")
        if r["类型"] == "停落" and not any(w in r["到期后"] for w in ("续停", "继续")):
            err.append(f"{i} 停落类到期后必须是续停并报警，不能放开：{r['到期后']!r}")
        if r["到期"] < today:
            if mech:
                err.append(f"{i} 已过期（{r['到期']}）：到期后＝{r['到期后']}；须复核并续期（写明出处），不会自动放开")
            else:
                expired_pages += 1
        elif r["到期"] < soon and mech:
            warn.append(f"{i} 3 天内到期（{r['到期']}）")
        if mech and r.get("核实") == "待核":
            warn.append(f"{i} 核实待核：{r['机制']} {r['书']}（{r['覆盖对象'][:30]}）")
    if expired_pages:
        err.append(f"页／u 级停落有 {expired_pages} 行已过期：到期＝续停并报警；须批量复核续期")
    return {"error": err, "warn": warn}

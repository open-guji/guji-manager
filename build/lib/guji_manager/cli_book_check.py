# -*- coding: utf-8 -*-
"""guji start book-check：开书体检单写完当天，核对「三处一起补」有没有补（GM1 12-06）。

起因：二十四史 24 部里 7 部只有体检单，``经验/开书经验.md`` 还是空模板、``开书进度.yaml`` 的 ``vols`` 为 null。
模板见 doc/1-新书启动/体检单模板.md。只读，不改仓里任何文件。
退出码：0 无缺项（或还没有体检单）；1 有缺项。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

#: 体检单模板六节：(章名关键词, 提示)。第七节「补三处」不在体检单里，由下面的检查覆盖。
SECTIONS = (
    (("原图", "书与册", "先行册与页闸"), "一、原图与页表"),
    (("参校本", "整理本"), "二、参校本与页表对位（没有整理本要明写「无整理本」）"),
    ("页型", "三、页型与版式"),
    ("书影", "四、国内书影"),
    (("先行册试跑", "先行册抽页试跑", "先行册建议", "首跑"), "五、先行册建议与首跑"),
    (("待测", "目标人审率", "待用户定", "待你定"), "六、待测与目标"),
)


def find_checkups(ws: Path) -> list[Path]:
    out: list[Path] = []
    for pat in ("体检单*.md", "*体检单*.md", "经验/*体检单*.md", "体检/*.md", "doc/*体检单*.md", "经验/实验记录/*体检单*.md"):
        out += [p for p in ws.glob(pat) if p.is_file()]
    return sorted(set(out))


def experience_is_template(text: str) -> bool:
    """开书经验里只有标题、引言和各小步空标题＝没写。"""
    body = [ln.strip() for ln in text.splitlines()]
    body = [ln for ln in body if ln and not ln.startswith("#") and not ln.startswith(">")]
    return not body


def _split_sections(text: str) -> dict[str, str]:
    parts = re.split(r"(?m)^#{1,3}\s+(.+)$", text)
    return {parts[i].strip(): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def check_checkup(path: Path) -> list[str]:
    secs = _split_sections(path.read_text(encoding="utf-8"))
    miss: list[str] = []
    for key, label in SECTIONS:
        keys = (key,) if isinstance(key, str) else key
        hits = [h for h in secs if any(k in h for k in keys)]
        if not hits:
            miss.append(f"{path.name}：缺「{label}」一节")
        elif not any(secs[h] for h in hits):
            miss.append(f"{path.name}：「{label}」是空的（没数就写「待测（要先行册试跑）」，别留空）")
    miss += _no_reference_exit(path, secs)
    return miss


#: 无整理本册的机检出口（sheldon 12-06 定）：M3 偏离列逐列看图、未解释偏离＝0；M2 ≥0.9 全看图、真错＝0，超总格数 1% 先查模型漂移
_NOREF_NEEDS = (
    ("M3", "M3 偏离列占比（≤2%）与逐列看图结果（未解释偏离＝0）"),
    ("M2", "M2 ≥0.9 格全看图的结果（真错＝0；≥0.9 格超总格数 1% 要先查模型漂移）"),
)


def _no_reference_exit(path: Path, secs: dict[str, str]) -> list[str]:
    """第二节写了「无整理本」的册，体检单里要有 M2／M3 机检结论；没写就报缺项（只在写了「无整理本」时查，有整理本的册不受影响）。"""
    two = "\n".join(v for h, v in secs.items() if "参校本" in h or "整理本" in h)
    if "无整理本" not in two:
        return []
    allt = "\n".join(secs.values())
    return [f"{path.name}：无整理本册缺 {label}（见体检单模板「无整理本册的机检出口」）" for key, label in _NOREF_NEEDS if key not in allt]


def run_check(ws: Path) -> tuple[list[str], list[str]]:
    """返回 (缺项, 提示)。"""
    missing: list[str] = []
    notes: list[str] = []
    prog_p = ws / "开书进度.yaml"
    exp_p = ws / "经验" / "开书经验.md"
    checkups = find_checkups(ws)
    prog = {}
    if prog_p.exists():
        try:
            prog = yaml.safe_load(prog_p.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as e:
            prog = {}
            missing.append(f"开书进度.yaml 读不了：{e}")
        if not isinstance(prog, dict):
            missing.append("开书进度.yaml 顶层不是键值表")
            prog = {}
    else:
        missing.append("没有 开书进度.yaml（guji start new 生成）")
    if not checkups:
        notes.append("还没有体检单（1a–1e 做完要写；模板 doc/1-新书启动/体检单模板.md）；下面三处先按已有内容核")
    for c in checkups:
        missing += check_checkup(c)
    vols = prog.get("vols") or {}
    if not isinstance(vols, dict):
        missing.append("开书进度.yaml 的 vols 不是键值表")
        vols = {}
    # registered＝已登记册；只试跑未登记的书写 pilot（先行册），二者有一即可
    if prog and (not vols or vols.get("total") in (None, "") or not (vols.get("registered") or vols.get("pilot"))):
        (missing if checkups else notes).append("开书进度.yaml 的 vols 没填（total，以及 registered 或 pilot；另可填 pages）")
    if not exp_p.exists():
        missing.append("没有 经验/开书经验.md")
    elif experience_is_template(exp_p.read_text(encoding="utf-8")):
        (missing if checkups else notes).append("经验/开书经验.md 仍是空模板（只写本书差异的数字）")
    if prog:
        d1 = ((prog.get("steps") or {}).get("1d") or {})
        pins_done = ((d1.get("corpus_pins") or {}).get("status") == "done") if isinstance(d1, dict) else False
        pe = d1.get("page_edges") if isinstance(d1, dict) else None
        pe_st = (pe or {}).get("status") if isinstance(pe, dict) else None
        if pins_done and pe_st not in ("done", "skipped"):
            msg = ("1d 页钉位已完成但折口闸没过：跑 `guji start page-edges`（只读），有候选先修再扫，"
                   "0 候选或逐个看图判过后把 steps.1d.page_edges 记 done（没有整理本等写 skipped 并说明）")
            (missing if pe_st == "pending" else notes).append(msg)     # 老进度表没有这一项只提示，新表写着 pending 就拦
        if pe_st == "done":
            cov = (pe or {}).get("coverage")
            try:
                covf = float(cov) if cov not in (None, "") else None
            except (TypeError, ValueError):
                covf = None
            if covf is None:
                notes.append("steps.1d.page_edges 记 done 但没写 coverage（page-edges 报的「扫页÷钉过页」，0–1）：0 候选不等于全对，请补上")
            elif covf < 0.9:
                notes.append(f"page-edges 覆盖 {covf:.0%} <90%：覆盖不足，不能写「无错位」；小注页、无产物页要另想办法或写明跳过原因")
    if prog:
        wsrepo = str(prog.get("ws_repo") or "")
        if not wsrepo or "待填" in wsrepo:
            missing.append("开书进度.yaml 的 ws_repo 没填")
        else:
            try:
                from .jobs import spec as SP
                bid = str(prog.get("book_id") or "")
                if bid and not SP.ws_repo_of(bid):
                    notes.append(f"{bid} 不在 jobs/spec.py WS_REPOS：job submit／bench 会按书仓 origin 或 gh 自动找仓，无需手工登记；执行机拿不到 gh 时才补一行")
            except Exception:       # 只测本包或 spec 不可导入时不拦
                pass
    return missing, notes


def cmd_book_check(args) -> int:
    ws = Path(args.workspace or ".").expanduser().resolve()
    missing, notes = run_check(ws)
    print(f"书仓 {ws}")
    for n in notes:
        print(f"  · {n}")
    for m in missing:
        print(f"  ✗ {m}")
    if missing:
        print(f"缺 {len(missing)} 项。体检单写完当天，开书经验、vols、任务库登记三处一起补。")
        return 1
    print("体检单与三处记录无缺项。")
    return 0


def add_parser(sub) -> None:
    p = sub.add_parser("book-check", help="[v2] 开书体检单自检：体检单各节、开书经验、vols、ws_repo 有没有缺项（只读）")
    p.add_argument("-w", "--workspace", default=None, help="书仓目录（缺省当前目录）")


def _cmd(args) -> None:
    sys.exit(cmd_book_check(args))


COMMANDS = {"book-check": (add_parser, _cmd)}

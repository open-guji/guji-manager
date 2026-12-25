"""待审条目文件「少了卡」的推库闸（QTW 12-25 事故，协调者令）。

起因：待审条目文件（feedback/lists/pending/<书>/<册>.items.jsonl）在库里按「文件＋行号」逐行存，推库是差分：
本地文件被换成只含新卡的小文件（本地文件被挪走又重建、pull 没把它拉回来、磁盘满截断后重写……）推上去，
差分只看到「行号 1..n 内容变了、n+1.. 行被删」，没有任何一道闸拦——085／086／102／115 四册原有的待审卡
一次被覆盖掉（共 222 条，12-25 23:30 从本地备份合并还原）。

判法：这次推库涉及的条目文件里，库里原有的卡（按 id）**少一张**（本地该文件里找不到、且这次推库的别的条目文件里也没带）→ 拒推并列出少了哪些。
压缩（``compact_lines``）、追加新版本、撤回／关卡都保留每个 id，所以不会误拦；确要删卡走 ``--allow-delete``
（新版要带删单与批准）。
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import PurePosixPath


class PendingShrinkRefused(RuntimeError):
    """待审条目文件比库里少了卡。"""


def _ids(rows) -> dict[str, dict]:
    """{卡 id: 最后一版（行号最大的那一行）}。读不了的行跳过。"""
    last: dict[str, tuple[int, dict]] = {}
    for src_line, raw in rows:
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("id") and (d["id"] not in last or src_line >= last[d["id"]][0]):
            last[d["id"]] = (src_line, d)
    return {i: d for i, (_, d) in last.items()}


def lost_cards(existing: list[tuple[str, int, str]], incoming: list[tuple[str, int, str]],
               elsewhere: set[str] | frozenset = frozenset()) -> list[dict]:
    """``existing``／``incoming``：(文件相对路径, 行号, 原文) 列表，各是库里现有的行、本次要推的行（只含同一批文件）。
    ``elsewhere``：这次推库里在别的条目文件里出现的卡 id（册文件改名／并册：卡挪到了新文件，不算丢）。
    返回库里有、本地没有的卡：[{"file", "id", "cell", "state"}]——**少一张就算**，不是「全不在才拒」。"""
    old: dict[str, list] = defaultdict(list)
    new: dict[str, list] = defaultdict(list)
    for rel, line, raw in existing:
        old[rel].append((line, raw))
    for rel, line, raw in incoming:
        new[rel].append((line, raw))
    out: list[dict] = []
    for rel in sorted(old):
        have = _ids(new.get(rel, []))
        for iid, d in _ids(old[rel]).items():
            if iid not in have and iid not in elsewhere:
                out.append({"file": rel, "id": iid, "cell": d.get("cell"), "state": d.get("state")})
    return out


def check_push(cur, ws: str, paths: set[str], incoming_rows) -> list[dict]:
    """``paths``＝这次推库里有行被改／被删的条目文件；``incoming_rows``＝本次扫描里的条目 Row。"""
    paths = {p for p in paths if p.endswith(".items.jsonl")}
    if not paths:
        return []
    cur.execute("SELECT src_path, src_line, raw FROM pending_items WHERE ws = %s AND src_path = ANY(%s)",
                [ws, sorted(paths)])
    existing = [(r[0], r[1], r[2]) for r in cur.fetchall()]
    incoming = [(r.src_path, r.src_line, r.raw) for r in incoming_rows if r.src_path in paths]
    # 本次推库在别的条目文件里带着的卡（册文件改名、并册）不算丢
    elsewhere = set(_ids([(r.src_line, r.raw) for r in incoming_rows
                          if r.src_path.endswith(".items.jsonl") and r.src_path not in paths]))
    return lost_cards(existing, incoming, elsewhere)


def message(lost: list[dict]) -> str:
    by_file: dict[str, list[dict]] = defaultdict(list)
    for x in lost:
        by_file[x["file"]].append(x)
    parts = []
    for rel, xs in by_file.items():
        name = PurePosixPath(rel).name
        shown = "、".join(f"{x['cell']}（{x['id']}，{x['state']}）" for x in xs[:8])
        parts.append(f"{name} 少了 {len(xs)} 张卡：{shown}{' …' if len(xs) > 8 else ''}")
    return ("待审条目文件比库里少了卡，拒推（本地文件像是被换成了小文件；推上去库里这些卡就没了）：\n  "
            + "\n  ".join(parts)
            + "\n先别推：guji db pull --force 把这几册待审重新拉下来（或从备份合并回来），再重做你的改动；"
              "确要删卡才加 --allow-delete。")


#: 按行号当主键、没有卡 id 可核的逐行日志表（读者反馈、意见池、AI 分析摘要等）：一个文件一次被删掉一半以上、
#: 且至少删 LOG_SHRINK_MIN 行，视同被小文件覆盖（门槛取宽，压缩／整理不误拦；pending_items 另按卡 id 精确核）。
LOG_SHRINK_MIN = 20
LOG_SHRINK_TABLES = ("list_rows", "ai_notes")


def shrunk_log_files(existing_keys, deletes) -> list[dict]:
    """``existing_keys``＝库里这张表现有行的主键 (src_path, src_line)，``deletes``＝这次要删的主键。"""
    n_old: dict[str, int] = defaultdict(int)
    n_del: dict[str, int] = defaultdict(int)
    for k in existing_keys:
        n_old[k[0]] += 1
    for k in deletes:
        n_del[k[0]] += 1
    return [{"file": rel, "old": n_old[rel], "deleted": n}
            for rel, n in sorted(n_del.items()) if n >= LOG_SHRINK_MIN and n * 2 >= n_old[rel]]


def log_message(tbl: str, shrunk: list[dict]) -> str:
    shown = "；".join(f"{PurePosixPath(x['file']).name}：库里 {x['old']} 行、这次要删 {x['deleted']} 行" for x in shrunk[:8])
    return (f"{tbl} 有文件被删掉一半以上的行，拒推（本地文件像是被换成了小文件）：{shown}。"
            "先 guji db pull --force 重新拉下来或从备份合并回来再重做改动；确要删才加 --allow-delete。")

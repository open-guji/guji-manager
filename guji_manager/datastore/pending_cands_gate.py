"""新开的待审卡必须带候选字 cands/1 的推库闸（CV3 12-21，Sheldon「上网的格子都应该带 3c」）。

起因：12-21 查中心库，open 待审 15,746 格里 493 格没有 doc.cands（复审卡 256、12-18 以后新开的卡约 237），
各条开卡路径（land、pending add、reconcile、复审）各自“尽量补”，哪条漏了就悄悄上线。这里在**推库**这个所有路径的
共同出口统一卡一道，同 ``pending_u_gate`` 的位置与用法。

判法：这次推库**新开**的条目（该条目在本文件里的第一行就是这次新增的行；老条目追加新版本不算，不翻旧账）、
最后一版是 ``open``、``doc.cands.list`` 为空或没有 → 拒推。

补法：``guji pending cands <册> -w <工作区>``（要字块图、CNN 权重、全字表向量包：``guji cache pull-rare-index``），再推。
应急放行：``GUJI_ALLOW_PENDING_NO_CANDS=1``（放行后要补 ``guji pending cands``）。
"""
from __future__ import annotations

import json
import os
from pathlib import PurePosixPath

ALLOW_ENV = "GUJI_ALLOW_PENDING_NO_CANDS"
#: `doc.cands.why` 里算正常的空（CV3 12-22）。`none`＝算过却没候选，多半是权重／向量包／字体有问题，不放行。
OK_WHY = ("no_patch", "not_triggered")


class PendingCandsRefused(RuntimeError):
    """新开的待审卡没带候选字 cands/1。"""


FIX = ("先 guji cache pull-rare-index，再 guji pending cands <册> -w <工作区> 补候选字，然后重推；"
       "若卡上 cands.why=none（算过没候选），先查 r5 权重（guji model fetch）、全字表向量包（guji cache pull-rare-index）、字体（guji font fetch）")


def allowed() -> bool:
    return os.environ.get(ALLOW_ENV) == "1"


def check_push(ws: str, pending_rows: list, pending_new_keys: set) -> list[dict]:
    """``pending_rows``＝本次扫描里（范围内）条目 Row，``pending_new_keys``＝这次插入／改动的行主键 (src_path, src_line)。"""
    touched = {k[0] for k in pending_new_keys}
    bad: list[dict] = []
    for rel in sorted(touched):
        first: dict[str, int] = {}
        last: dict[str, tuple[int, dict]] = {}
        for r in sorted((r for r in pending_rows if r.src_path == rel), key=lambda r: r.src_line):
            try:
                d = json.loads(r.raw)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("id"):
                first.setdefault(d["id"], r.src_line)
                last[d["id"]] = (r.src_line, d)
        for iid, (line, d) in last.items():
            if (rel, first[iid]) not in pending_new_keys or d.get("state") != "open":
                continue
            if "." in str(d.get("cell") or "") and not ((d.get("doc") or {}).get("stack") or {}).get("ring_char"):
                continue      # 叠格卡（.1/.2）圈内没读出字：没有字块图也没有读数，出不了候选，不拦
            cands = (d.get("doc") or {}).get("cands")
            if isinstance(cands, dict) and cands.get("list"):
                continue
            if isinstance(cands, dict) and cands.get("why") in OK_WHY:
                continue      # 正常的空表：没有字块图（no_patch）、cv 按需 3c 没算（not_triggered）；none（算过没候选）不在内
            bad.append({"where": f"{ws}/{PurePosixPath(rel).parts[3] if len(PurePosixPath(rel).parts) > 3 else ''}/"
                                 f"{PurePosixPath(rel).name[: -len('.items.jsonl')]}",
                        "cell": d.get("cell"), "id": iid,
                        "reason": (d.get("doc") or {}).get("pending_reason")})
    return bad


def message(bad: list[dict], n: int = 12) -> str:
    shown = "；".join(f"{b['where']}:{b['cell']}（{b['reason']}）" for b in bad[:n]) + (" …" if len(bad) > n else "")
    return f"{len(bad)} 条新开的待审卡没有候选字 cands/1，拒推：{shown}。{FIX}。确要照推设 {ALLOW_ENV}=1"

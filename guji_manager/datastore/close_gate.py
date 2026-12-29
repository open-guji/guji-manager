"""推库前的关单闸预检（CV0 12-29）：和中心库 Worker 的关单闸（guji-workspace-data ``worker/src/closegate.ts``）同一套规则。

起因：12-29 临时脚本署名 ``settle-sync``、理由自编，一次关掉史記 199 张待审卡。Worker 按写库的批核，enforce 时只能回滚命中的那一批，
之前的批已经写进去；所以推库的一方要在**写第一批之前**把整次推库核一遍，有一行不过就整次不写。Worker 只兜直接写库的脚本。

核什么（只看这次内容有变、且把卡从「开」变成「关」的条目行）：
① 署名（``by``）要在 ``tools/dianjiao/ai_hold/关单署名.txt``；
② 署名 ``settle-sync`` 的 resolve，理由开头要在 ``关单理由格式.txt``。
上一版状态用本次扫描里的本地行认，不另读库。整理文件时只是挪了行的旧行（内容库里已有）不核。

档位在 ``关单闸档位.txt``：``warn``（缺省，只提示）／``enforce``（整次拒推）。名单和档位平时用随版本带的那份；
只有核出问题时才去取 manager dev 最新的再核一次（新登记的署名、改过的档位不用等发版），取不到按随版本带的。
"""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

DIR = Path(__file__).resolve().parents[2] / "tools" / "dianjiao" / "ai_hold"
SIGNERS = "关单署名.txt"
PREFIXES = "关单理由格式.txt"
MODE = "关单闸档位.txt"
CLOSED = ("resolved", "closed", "withdrawn")
BY_CODE = "settle-sync"


class CloseGateRefused(RuntimeError):
    """这次推库里有过不了关单闸的行（档位 enforce）。"""


def _lines(text: str) -> list[str]:
    return [x.strip() for x in text.splitlines() if x.strip() and not x.lstrip().startswith("#")]


def bundled() -> dict[str, list[str]]:
    out = {}
    for name in (SIGNERS, PREFIXES, MODE):
        try:
            out[name] = _lines((DIR / name).read_text(encoding="utf-8"))
        except OSError:
            out[name] = []
    return out


def latest() -> dict[str, list[str]]:
    """manager dev 上最新的三份；任一取不到或为空就整套退回随版本带的。"""
    out = {}
    for name in (SIGNERS, PREFIXES, MODE):
        try:
            r = subprocess.run(["gh", "api", f"repos/open-guji/guji-manager/contents/tools/dianjiao/ai_hold/{name}?ref=dev",
                                "-H", "Accept: application/vnd.github.raw"], capture_output=True, timeout=30)
        except Exception:  # noqa: BLE001
            return bundled()
        got = _lines(r.stdout.decode("utf-8", "replace")) if not r.returncode else []
        if not got:
            return bundled()
        out[name] = got
    return out


def _keeps(op) -> bool:
    from ..review.pending_items import STATE_KEEP_OPS
    o = str(op or "")
    return o in STATE_KEEP_OPS or (o.startswith("machine:") and "reopen" not in o)


def _doc(row) -> dict:
    try:
        d = json.loads(row.raw)
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def closing_rows(pending_rows: list, changed: list, known_sha: set, *, now: datetime | None = None) -> list[dict]:
    """这次要写的行里，把卡从开变关的那些。``pending_rows``＝本次扫描到的全部条目行（认上一版用），
    ``changed``＝要插入／改动的行，``known_sha``＝库里现有行的指纹。"""
    from .scope import fingerprint
    cut = ((now or datetime.now(timezone.utc)) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    hist: dict[tuple, list] = {}
    for r in pending_rows:
        d = _doc(r)
        if d.get("id") and not _keeps(d.get("op")):
            hist.setdefault((r.src_path, d["id"]), []).append((r.src_line, d.get("state")))
    out = []
    for r in changed:
        d = _doc(r)
        if d.get("state") not in CLOSED or _keeps(d.get("op")) or str(d.get("at") or "") < cut or fingerprint(r) in known_sha:
            continue
        prev = max((x for x in hist.get((r.src_path, d.get("id")), ()) if x[0] < r.src_line), default=None)
        if prev is not None and prev[1] != "open":
            continue
        out.append({"src_path": r.src_path, "src_line": r.src_line, "id": d.get("id"), "cell": d.get("cell"),
                    "by": str(d.get("by") or ""), "op": str(d.get("op") or ""), "why": str(d.get("why") or "")})
    return out


def judge(rows: list[dict], lists: dict[str, list[str]]) -> list[dict]:
    signers, prefixes = set(lists[SIGNERS]), tuple(lists[PREFIXES])
    if not signers or not prefixes:
        return []          # 清单读不到：不核（同 Worker）
    out = []
    for r in rows:
        if r["by"] not in signers:
            out.append({**r, "rule": "署名没登记"})
        elif r["by"] == BY_CODE and r["op"] == "resolve" and not r["why"].startswith(prefixes):
            out.append({**r, "rule": "settle-sync 的理由不是代码写的格式"})
    return out


def check(rows: list[dict]) -> tuple[list[dict], str]:
    """→（过不了的行，档位）。没问题时不联网。"""
    base = bundled()
    bad = judge(rows, base)
    if not bad:
        return [], "warn"
    new = latest()
    bad = judge(rows, new)
    mode = (new[MODE] or base[MODE] or ["warn"])[0]
    return bad, ("enforce" if mode == "enforce" else "warn")


def message(bad: list[dict]) -> str:
    shown = "；".join(f"{b['src_path'].rsplit('/', 1)[-1]} {b['cell']}（{b['rule']}，署名「{b['by']}」，理由「{b['why'][:30]}」）" for b in bad[:8])
    return (f"这次推库有 {len(bad)} 条关单过不了关单闸：{shown}{' …' if len(bad) > 8 else ''}。\n"
            f"请用 guji pending resolve／settle 关卡；新开的线先在 tools/dianjiao/ai_hold/{SIGNERS} 登记署名。")

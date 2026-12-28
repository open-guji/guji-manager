"""现字冻结（协调者 12-28，GM2 1844/1846）：登记表机制 ``human_batch_hold`` 暂缓的批，查清前**书文现字不许被任何路改**
（收单、land-web、land_text、AI 改字、换包都在 ``do_book`` 落盘前过这道），也不新落这批。

和停落名单不同：停落连人裁也不填；这里只冻结「冻结清单」里的格，且**用户本人在暂缓批写入之后新点的票照常生效**
（改成的字＝这格最新的、不属于暂缓批的人裁，且时刻晚于批写入时刻）。事件不动，库里不改。

冻结清单：``tools/dianjiao/ai_hold/现字冻结-<ws 简称>-<批名>.tsv``（列 ws、册、u、冻结字、批写入时刻、事件id），一批一份，
批名取自登记表 human_batch_hold 行的键；清单缺失或读不出＝该批冻结不下来，**拒落**（不当没有）。
"""
from __future__ import annotations

import csv
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "ai_hold"


def _files(batch: str) -> list[Path]:
    return sorted(_DIR.glob(f"现字冻结-*-{batch}.tsv"))


def load(ws: str) -> dict[tuple[str, int], tuple[str, str]]:
    """{(册, u): (冻结字, 批写入时刻)}；ws 无暂缓批→空。清单读不出抛 OSError（调用方拒落）。"""
    from .account_registry import batch_holds
    out: dict[tuple[str, int], tuple[str, str]] = {}
    for b in sorted(batch_holds("human_batch_hold", ws)):
        fs = _files(b)
        if not fs:
            raise OSError(f"暂缓批 {b} 没有冻结清单（tools/dianjiao/ai_hold/现字冻结-*-{b}.tsv）")
        for f in fs:
            with open(f, encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh, delimiter="\t"):
                    if r["ws"] == ws:
                        out[(str(r["册"]).lstrip("0") or "0", int(r["u"]))] = (r["冻结字"], r["批写入时刻"])
    return out


def newer_user_char(ws: str, vol: str, u: int, since: str, client=None) -> str | None:
    """这格在 since 之后、不属于暂缓批的最新人裁字（读口已排除暂缓批）；没有→None。读库失败抛错（调用方拒落）。"""
    from .decisions_client import DecisionsClient
    from .review.cands_human import book_spellings
    from .review.latest_human import effective_value
    c = client or DecisionsClient()
    best = None
    for b in book_spellings(vol):
        rows, _ = c.list_page(ws, book=b, u=int(u))
        for r in rows:
            if r.get("level") != "human" or not r.get("value") or str(r.get("ts") or "") <= since:
                continue
            if best is None or str(r.get("ts")) > str(best.get("ts")):
                best = r
    return effective_value(best["value"], best.get("extra")) if best else None


def guard_write(ws: str, vol, old_char: dict, new_char: dict, newer=None) -> str | None:
    """落盘前：这次改字（或新增有字）的格里有冻结格，且新字≠冻结字、又不是暂缓批之后用户本人新点的字 → 返回原因（拒落）；否则 None。
    ``newer`` 供测试替换（默认 newer_user_char）。"""
    try:
        fz = load(ws)
    except Exception as e:  # noqa: BLE001
        from .account_registry import batch_holds
        try:
            if not batch_holds("human_batch_hold", ws):
                return None
        except Exception:  # noqa: BLE001
            pass
        return f"现字冻结：暂缓批的冻结清单读不出（{type(e).__name__}: {str(e)[:80]}），不落"
    if not fz:
        return None
    key_vol = str(vol).lstrip("0") or "0"
    oc = {c["a"]: c.get("c") for pg in old_char.get("pages") or [] for col in pg.get("columns") or [] for c in col.get("cells") or []}
    bad: list[str] = []
    fn = newer or newer_user_char
    for pg in new_char.get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                u = c.get("u")
                if u is None or oc.get(c["a"]) == c.get("c"):
                    continue
                hit = fz.get((key_vol, int(u)))
                if not hit:
                    continue
                ch, since = hit
                if c.get("c") == ch:
                    continue
                try:
                    ok = fn(ws, vol, int(u), since) == c.get("c")
                except Exception as e:  # noqa: BLE001
                    return f"现字冻结：查不到册{vol} u={u} 暂缓批之后有没有用户新点的票（{type(e).__name__}），不落"
                if not ok:
                    bad.append(f"{c['a']}(u{u}：冻结「{ch}」，要改成「{c.get('c')}」)")
    if not bad:
        return None
    return (f"现字冻结：册{vol} 有 {len(bad)} 格属于暂缓批（全唐文 647 格，用户答复前书文现字不动），不能改：{'；'.join(bad[:20])}"
            f"{'…' if len(bad) > 20 else ''}。去掉这几格再落其余的；用户在暂缓批之后新点的票不受限")

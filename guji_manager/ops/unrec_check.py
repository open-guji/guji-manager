"""每日核对：「认不出」票超过两天既没办完也没挂卡的数（GM2 12-23，用户 12-05 三张票查出的漏）。

办完＝书文该格已是 □／unk／fig；挂卡＝该格待审卡开着（认不出·待识字补候选）。两样都不是＝漏。
    python -m guji_manager.ops.unrec_check [-w 工作区 ...] [--days 2] [--book-text <book-text 根>] [--list]
只读。退出码 1＝有漏。"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


# 有「认不出」票的书（大表整扫会被拒，不 DISTINCT；新书加进来）：殿本、全唐文、史記、脉经、汉书、后汉书、康熙
DEFAULT_WS = ("96mid1ogzk", "995ejelvk0", "988g3f0wsu", "99k3i35yww", "988g89tszv", "988g25ri0x", "988mhdsvsz", "988g44mdch")


def _nv(s) -> int:
    m = re.match(r"^\D*0*(\d+)", str(s or ""))
    return int(m.group(1)) if m else -1


def _cell_in_text(root: Path, ws: str, vol: str, a: str):
    for cand in dict.fromkeys((str(vol), str(_nv(vol)).zfill(2), str(_nv(vol)), str(_nv(vol)).zfill(3))):
        f = root / "Book" / ws[-3] / ws[-2] / ws[-1] / ws / "default" / f"{cand}.char.json"
        if f.exists():
            for p in json.loads(f.read_text(encoding="utf-8")).get("pages", []):
                for col in p.get("columns", []):
                    for c in col.get("cells", []):
                        if c.get("a") == a:
                            return c
            return None
    return None


def find(ws_list, days: int, root: Path, query) -> list[dict]:
    cut = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for ws in ws_list:
        rows = query("SELECT cell_key, ts, confirmed FROM text_decision WHERE ws = ? AND kind = 'unrec' AND ts < ?", [ws, cut])
        for key, ts, conf in rows:
            vol, a = str(key).split(":", 1)
            cell = _cell_in_text(root, ws, vol, a)
            if cell is not None and (cell.get("unk") is not None or cell.get("c") == "□" or cell.get("fig")):
                continue                                           # 书文已落 □／unk／fig：办完
            cards = [r for r in query("SELECT state, vol, u FROM pending_live WHERE ws = ? AND cell = ?", [ws, a]) if _nv(r[1]) == _nv(vol)]
            if any(r[0] == "open" for r in cards):
                continue                                           # 挂着卡
            u = next((r[2] for r in cards if r[2] is not None), None)
            if u is not None and any(_nv(r[0]) == _nv(vol) for r in query(
                    "SELECT book FROM text_decision WHERE ws = ? AND u = ? AND level = 'human' AND ts >= ?", [ws, u, ts])):
                continue                                           # 之后已有人裁（定字／图片格／切坏）：已有定论，等重放，不算漏
            out.append({"ws": ws, "cell": key, "ts": ts, "confirmed": conf, "card": cards[0][0] if cards else "无卡"})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-w", "--ws", action="append", help="工作区 id（可多次；缺省查有认不出票的全部）")
    ap.add_argument("--days", type=int, default=2)
    ap.add_argument("--book-text", default=os.environ.get("GUJI_BOOK_TEXT_ROOT", ""))
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    if not a.book_text:
        sys.exit("要 --book-text <book-text 根>（或 GUJI_BOOK_TEXT_ROOT）")
    from ..char_track import _http_query as query
    ws_list = a.ws or list(DEFAULT_WS)
    miss = find(ws_list, a.days, Path(a.book_text), query)
    by: dict[str, int] = {}
    for m in miss:
        by[m["ws"]] = by.get(m["ws"], 0) + 1
    print(f"「认不出」票超过 {a.days} 天既没办完也没挂卡：{len(miss)} 格 " + "、".join(f"{k} {v}" for k, v in sorted(by.items())))
    if a.list:
        for m in miss:
            print(m["ws"], m["cell"], m["ts"][:10], "已确认" if m["confirmed"] else "未确认", m["card"])
    return 1 if miss else 0


if __name__ == "__main__":
    raise SystemExit(main())

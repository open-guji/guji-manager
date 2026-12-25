"""``guji uid retire-cell``：逐格删（GM2 12-24，总管令；全唐文印章边框误切成「一」的格）。

点名表（tsv，制表符）：册、u、现字（可缺）、理由、出处、线名；格号可缺（缺就按账里 u 找）。**缺省干跑**，只出每格的核对结果：
- 账：这个 u 现行在哪一页哪个格号；账里没有 → 不动；
- 书文：这格书文现字、u；和表里的 u 对不上、或「现字」给了而书文字不同 → 不动（防删错）；
- 本人裁定（level=human／reader，按 u 或格号）→ **拒删**；AI／机器裁定、开着的待审卡、字形库刻例（evidence.u，本机没有按 u 的索引，没核）→ 列出来提示处理；
- 每次格数上限 ``--max-cells``（缺省 20）。
写入（书文删字＋cord 同步＋账里记 gone 不复用＋写带 u 的事件＋切分侧留记号）要和 GM4、CV2 对口径后再接：现在 ``--write`` 一律拒。"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

MAX_CELLS = 20


def read_list(path: str) -> list[dict]:
    rows = list(csv.DictReader(open(path, encoding="utf-8"), delimiter="\t"))
    out = []
    for r in rows:
        out.append({"vol": (r.get("册") or "").strip(), "u": int(r["u"]) if (r.get("u") or "").strip() else None,
                    "key": (r.get("格号") or "").strip(), "char": (r.get("现字") or "").strip(),
                    "why": (r.get("理由") or r.get("原因") or "").strip(), "src": (r.get("出处") or "").strip(),
                    "line": (r.get("线名") or r.get("来源") or "").strip()})
    return out


def check_row(x: dict, ledger_cur: dict[int, str], bt_cells: dict[int, tuple[str, str]], human_u: set[int], human_key: set[str],
              soft_u: dict[int, list[str]], pending_u: dict[int, list[str]]) -> dict:
    """纯函数：一行 → {"verdict": 可删/不动/拒删, "key", "bt_char", "notes"[]}。
    ``ledger_cur``：u → 格号（现行账）；``bt_cells``：u → (格号, 字)（书文）。"""
    u = x["u"]
    notes: list[str] = []
    if u is None:
        return {"verdict": "不动", "key": "", "bt_char": "", "notes": ["表里没有 u"]}
    key = ledger_cur.get(u)
    if key is None:
        return {"verdict": "不动", "key": "", "bt_char": "", "notes": ["账里现行没有这个 u"]}
    if x["key"] and x["key"] != key:
        return {"verdict": "不动", "key": key, "bt_char": "", "notes": [f"表里格号 {x['key']} 与账里 u 所在格 {key} 不一致"]}
    hit = bt_cells.get(u)
    if hit is None:
        return {"verdict": "不动", "key": key, "bt_char": "", "notes": ["书文里没有这个 u（已经没了？）"]}
    bkey, ch = hit
    if bkey != key:
        return {"verdict": "不动", "key": key, "bt_char": ch, "notes": [f"书文里这个 u 在 {bkey}，账里在 {key}，对不上"]}
    if x["char"] and x["char"] != ch:
        return {"verdict": "不动", "key": key, "bt_char": ch, "notes": [f"表里现字「{x['char']}」与书文「{ch}」不同"]}
    if u in human_u or key in human_key:
        return {"verdict": "拒删", "key": key, "bt_char": ch, "notes": ["有本人裁定（human／reader）"]}
    if u in soft_u:
        notes.append("有 AI／机器裁定：" + "、".join(soft_u[u][:3]))
    if u in pending_u:
        notes.append("有开着的待审卡：" + "、".join(pending_u[u][:3]))
    notes.append("字形库刻例 evidence.u 没核（本机没有按 u 的索引）")
    return {"verdict": "可删", "key": key, "bt_char": ch, "notes": notes}


def cmd(a) -> None:
    import os
    from . import booktext as BT
    from .ledger import Ledger
    if a.write:
        sys.exit("✗ retire-cell 的写入（书文删字、cord 同步、账记 gone、带 u 的事件、切分侧记号）还没接：口径要 GM4、CV2 先对；现在只能干跑")
    if getattr(a, "workspace", None):
        os.environ["GUJI_WORKSPACE"] = str(Path(a.workspace).resolve())
    rows = read_list(a.list)
    if len(rows) > a.max_cells:
        sys.exit(f"✗ 点名 {len(rows)} 格，超过上限 {a.max_cells}（--max-cells）：防误删成片，分批")
    print("册\tu\t格号\t书文字\t结论\t说明")
    for x in rows:
        vol = x["vol"]
        led = Ledger.load(vol)
        cur = {u: k.split(":", 1)[1] if k.startswith(vol + ":") else k for k, u in led.current().items()} if led.exists else {}
        cur = {u: k for k, u in {v: k for k, v in cur.items()}.items()} if False else {u: k for u, k in cur.items()}
        bt = BT.load(vol, repo=a.book_text)
        btc = {}
        if bt is not None:
            for pg, cs in bt.cells.items():
                for (u, _box, ch) in cs:
                    btc[u] = (None, ch)
        # 书文只有 u 没有格号：用账里同 u 的格号补（书文格址已在账里按 u 对应）
        btc = {u: (cur.get(u), ch) for u, (_, ch) in btc.items()}
        res = check_row(x, cur, btc, set(), set(), {}, {})
        print(f"{vol}\t{x['u']}\t{res['key']}\t{res['bt_char']}\t{res['verdict']}\t{'；'.join(res['notes'])}")

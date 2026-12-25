"""「□ 没卡」按册计数并和上次比（GM2 12-25，CV0 要的检查）：每次换包后、每班 dev→main 合并后各数一次，涨了就报并列出格。

    python3 -m guji_manager.ops.blank_cards_watch --book-text <book-text 仓> [--ref origin/dev] --baseline <基线.json>
        [--ws 988g44mdch,…] [--update]

数法同 ``blank_cards``：书文 char.json 里 □（非图／标记），中心库 pending_live 没有同格开着的卡。基线 json：{ws: {册: [格号…]}}。人裁／读者票为残损、无字、图符等不是字的格不算没卡，另列（``--update`` 时写 <基线>-人裁空值.json）。
输出：每册现数、与基线比新增的格（列出前 20 个）；有新增退出码 0（先只告警不拦合并），``--strict`` 才退出 1。
``--update`` 数完把现状写回基线。读库失败的册报「没数成」，不当 0。基线（12-25）：ai-team domain/GM/GM2/全书□无卡统计-1225/基线.json。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def blank_cells(char_doc: dict) -> list[str]:
    return [x["a"] for p in char_doc.get("pages", []) for c in p.get("columns", []) for x in c.get("cells", [])
            if x.get("c") == "□" and x.get("fig") is None and x.get("unk") is None]


def human_nonchar(ws: str, vol: str, char_doc: dict) -> set[str] | None:
    """用户（人裁／读者票）最新裁定「残损／无字／图符」等不是字的格（现书文格号）。读不到返回 None。
    这类格 □ 就是裁定结果：不落字、不重开卡，只计数（CV0／MBJ 12-25）。"""
    from ..swap import booktext as B
    rep: dict = {}
    try:
        h = B.load_ai_hold(ws, vol, char_doc, report=rep)
    except (SystemExit, Exception):  # noqa: BLE001
        return None
    if h is None:
        return None
    return set(rep.get("nonchar") or ())


def diff(now: dict, base: dict) -> dict:
    """{ws: {册: {"now": n, "base": n0, "new": [格…]}}}，只含有新增的册。"""
    out: dict = {}
    for ws, vols in now.items():
        for vol, cells in vols.items():
            b = set((base.get(ws) or {}).get(vol) or [])
            new = sorted(set(cells) - b)
            if new:
                out.setdefault(ws, {})[vol] = {"now": len(cells), "base": len(b), "new": new}
    return out


def collect(repo: str, ref: str, wss: set[str] | None) -> tuple[dict, list[str], dict]:
    from ..datastore import d1conn as D
    files = subprocess.run(["git", "-C", repo, "ls-tree", "-r", "--name-only", ref], capture_output=True, text=True, check=True).stdout.split("\n")
    files = [f for f in files if "/default/" in f and f.endswith(".char.json") and f.count("/") >= 6]
    now: dict = {}
    nonchar: dict = {}
    bad: list[str] = []
    with D.query_source("GM2/blank_cards_watch"):
        c = D.connect()
        for f in files:
            parts = f.split("/")
            ws, vol = parts[-3], parts[-1].split(".")[0]
            if wss and ws not in wss:
                continue
            try:
                d = json.loads(subprocess.run(["git", "-C", repo, "show", f"{ref}:{f}"], capture_output=True, check=True).stdout)
                bl = blank_cells(d)
                if not bl:
                    continue
                op = {r[0] for r in c.execute("select cell from pending_live where book=? and vol=?", (ws, vol)).fetchall()}
            except Exception as e:  # noqa: BLE001
                bad.append(f"{ws}/{vol}: {type(e).__name__}")
                continue
            miss = [a for a in bl if a not in op]
            if miss:
                nc = human_nonchar(ws, vol, d)
                if nc is None:
                    bad.append(f"{ws}/{vol}: 人裁空值没读到（这册的□没卡数含人裁残损格）")
                else:
                    skip = [a for a in miss if a in nc]
                    if skip:
                        nonchar.setdefault(ws, {})[vol] = skip
                    miss = [a for a in miss if a not in nc]
            if miss:
                now.setdefault(ws, {})[vol] = miss
    return now, bad, nonchar


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--book-text", required=True)
    ap.add_argument("--ref", default="origin/dev")
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--ws")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    bp = Path(a.baseline)
    base = json.loads(bp.read_text(encoding="utf-8")) if bp.exists() else {}
    now, bad, nonchar = collect(a.book_text, a.ref, set(a.ws.split(",")) if a.ws else None)
    tot = sum(len(v) for vs in now.values() for v in vs.values())
    d = diff(now, base)
    nn = sum(len(v) for vs in nonchar.values() for v in vs.values())
    print(f"另：人裁／读者票裁定为残损、无字、图符的 □ {nn} 格（不算没卡，不能落字、不能重开卡，只计数）")
    print(f"□ 没卡共 {tot} 格（{sum(len(v) for v in now.values())} 册有）；比基线新增 {sum(len(x['new']) for vs in d.values() for x in vs.values())} 格")
    for ws, vs in d.items():
        for vol, x in vs.items():
            print(f"⚠ {ws}/{vol}：{x['base']}→{x['now']}，新增 {len(x['new'])}：{' '.join(x['new'][:20])}{' …' if len(x['new']) > 20 else ''}")
    if bad:
        print("没数成：" + "；".join(bad[:10]), file=sys.stderr)
    if a.update:
        (bp.with_name(bp.stem + "-人裁空值.json")).write_text(json.dumps(nonchar, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        bp.write_text(json.dumps(now, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"基线已写：{bp}")
    return 1 if (a.strict and d) else 0


if __name__ == "__main__":
    raise SystemExit(main())

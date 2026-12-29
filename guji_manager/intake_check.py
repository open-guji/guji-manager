"""新册／新入库批次的书文通用检查（GM2 12-28，书线自己跑；不替书线判个案，只查框架层面的硬伤）。

用法（只读；要读中心库令牌，设 GUJI_DATA_TOKEN=只读令牌）：
    python3 -m guji_manager.intake_check --ws 988g89tszv --book-text /path/to/book-text-checkout \\
        --rev origin/dev --base origin/main 06 43 36 ...
退出码 0＝没有硬伤；1＝有。逐项输出，不写任何东西。

查什么：
  1. 编号：同册 u 不重复、没有空 u、u 不超过文件里的 u_max；
  2. 不丢字（给了 --base 才查）：同一 u 在基线有字、现在变空或格没了；
  3. 空字有卡：书文里是 □／〓／▣ 的格，在中心库 pending_live 里要有一张开着的卡（按 书＋册＋u；每册一次查询）；
  4. 夹注格上的字有合格依据：夹注（格号末位 a／b）有字的格，用 launch.v01.is_unbacked_ai_char 判，无依据的报出来；
  5. 章目录：index.json 里每章的文件都在、章数与 chapters_total 一致。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter, defaultdict

BLANKS = ("□", "〓", "▣", "", None)


def git_show(bt: str, rev: str, path: str) -> str | None:
    r = subprocess.run(["git", "-C", bt, "show", f"{rev}:{path}"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def find_book_dir(bt: str, rev: str, ws: str) -> str:
    """Book/<c1>/<c2>/<c3>/<ws>：ws 末三位以前的字符分桶（c1/c2/c3 取 ws 倒数第 1～3 位的反序之类），不猜规则，直接在 git 树里找。"""
    r = subprocess.run(["git", "-C", bt, "ls-tree", "-r", "--name-only", rev, "--", "Book/"], capture_output=True, text=True)
    for line in r.stdout.splitlines():
        parts = line.split("/")
        if len(parts) >= 6 and parts[4] == ws:
            return "/".join(parts[:5])
    raise SystemExit(f"在 {rev} 里找不到 {ws} 的目录")


def cells_of(char_json: dict) -> list[tuple]:
    """[(格号 a, 字 c, u)]，不管页／列嵌套几层，凡带 a 和 u 的格都算。"""
    out = []

    def walk(o):
        if isinstance(o, dict):
            if "a" in o and "u" in o and "c" in o or ("a" in o and "u" in o):
                out.append((o.get("a"), o.get("c"), o.get("u")))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(char_json)
    return out


def check_numbering(cells: list[tuple], u_max) -> list[str]:
    bad = []
    us = [u for _a, _c, u in cells]
    if any(u is None for u in us):
        bad.append(f"有 {sum(u is None for u in us)} 个格没有 u")
    seen = Counter(u for u in us if u is not None)
    dup = [u for u, n in seen.items() if n > 1]
    if dup:
        bad.append(f"u 重复 {len(dup)} 个，例：{sorted(dup)[:5]}")
    mx = max((u for u in seen), default=None)
    if u_max is not None and mx is not None and mx > u_max:
        bad.append(f"最大 u={mx} 超过文件 u_max={u_max}")
    return bad


def check_lost(base: list[tuple], now: list[tuple]) -> list[str]:
    m0 = {u: (a, c) for a, c, u in base if u is not None}
    m1 = {u: (a, c) for a, c, u in now if u is not None}
    gone = [u for u in m0 if u not in m1]
    emptied = [u for u, (a, c) in m0.items() if u in m1 and c not in BLANKS and m1[u][1] in BLANKS]
    bad = []
    if gone:
        bad.append(f"基线有、现在没了的格 {len(gone)} 个，例：{sorted(gone)[:5]}")
    if emptied:
        bad.append(f"有字变空 {len(emptied)} 格，例：{[m0[u][0] for u in sorted(emptied)[:5]]}")
    return bad


def check_blank_cards(cells: list[tuple], open_us: set) -> list[str]:
    blanks = [(a, u) for a, c, u in cells if c in BLANKS and c is not None or (c in ("□", "〓", "▣"))]
    nocard = [(a, u) for a, u in blanks if u not in open_us]
    return [f"空字格 {len(blanks)} 个，其中没有开着的卡 {len(nocard)} 个，例：{nocard[:8]}"] if nocard else []


def open_card_us(read, ws: str, vol: str) -> set:
    """pending_live 里该册 state=open 的 u（每册一次查询；册写法 6／06／006 都取）。"""
    from .cell_decisions import norm_vol
    vs = sorted({str(vol), str(vol).lstrip("0") or "0", str(vol).zfill(2), str(vol).zfill(3)})
    cols, rows = read(f"select vol,u,state from pending_live where ws=? and vol in ({','.join('?' * len(vs))})", [ws, *vs])
    ix = {c: i for i, c in enumerate(cols)}
    return {r[ix["u"]] for r in rows if str(r[ix["state"]]) == "open" and norm_vol(r[ix["vol"]]) == norm_vol(vol) and r[ix["u"]] is not None}


def check_jiazhu(read, ws: str, vol: str, cells: list[tuple]) -> list[str]:
    from .cell_decisions import norm_vol
    from .launch.v01 import is_unbacked_ai_char
    jz = [x for x in cells if x[0] and str(x[0])[-1] in "ab" and x[1] not in BLANKS]
    us = sorted({u for _a, _c, u in jz if u is not None})
    rows = []
    for i in range(0, len(us), 40):
        ch = us[i:i + 40]
        vs = sorted({str(vol), str(vol).lstrip("0") or "0", str(vol).zfill(2), str(vol).zfill(3)})
        cols, rr = read(f"select id,book,u,cell_key,kind,value,level,confirmed,ts,extra from text_decision where ws=? and book in ({','.join('?' * len(vs))}) and u in ({','.join('?' * len(ch))})", [ws, *vs, *ch])
        rows += [dict(zip(cols, x)) for x in rr if norm_vol(x[1]) == norm_vol(vol)]
    by = defaultdict(list)
    for r in rows:
        by[r["u"]].append(r)
    bad = []
    for a, ch, u in jz:
        rs = by.get(u, [])
        hu = {r["u"] for r in rs if r["kind"] == "confirm" and r["value"] and (r["level"] == "human" or (r["level"] == "reader" and r["confirmed"]))}
        ais = sorted([r for r in rs if r["kind"] == "confirm" and r["level"] == "ai"], key=lambda r: r["ts"])
        if not ais and not hu:
            continue   # 没有任何事件的夹注字（整理本直接带入等）不归本项管
        if is_unbacked_ai_char({**ais[-1]} if ais else None, ch, u, hu):
            bad.append((a, ch, u))
    return [f"夹注有字且无合格依据 {len(bad)} 格，例：{bad[:8]}"] if bad else []


def basis_summary(read, ws: str, vol: str) -> dict:
    """该册 AI 定字事件按依据类的条数（一次聚合查询）。只作抽样提醒：整理本同字、机器首选同字这类依据不是看图读出来的，
    通过本检查不代表字认得对，放开前要抽样看图（12-28 汉书 06、43 全过、用户抽样却说异体字错得多）。"""
    from .cell_decisions import norm_vol
    vs = sorted({str(vol), str(vol).lstrip("0") or "0", str(vol).zfill(2), str(vol).zfill(3)})
    cols, rows = read("select book, COALESCE(json_extract(extra,'$._ev.p.basis_class'), json_extract(extra,'$.basis_class'), '(无)') bc, count(*) n "
                      f"from text_decision where ws=? and book in ({','.join('?' * len(vs))}) and kind='confirm' and level='ai' group by book, bc", [ws, *vs])
    out: dict = {}
    for b, bc, n in rows:
        if norm_vol(b) == norm_vol(vol):
            out[bc] = out.get(bc, 0) + int(n)
    return out


def check_index(bt: str, rev: str, bdir: str) -> list[str]:
    t = git_show(bt, rev, f"{bdir}/default/index.json")
    if not t:
        return ["读不到 default/index.json"]
    idx = json.loads(t)
    bad = []
    chs = idx.get("chapters") or []
    for c in chs:
        f = c.get("file")
        name = f if (f and "." in str(f)) else f"{f}.char.json"      # index 里 file 是章号干名（如 "06"），章文件是 06.char.json
        if f and git_show(bt, rev, f"{bdir}/default/{name}") is None:
            bad.append(f"章 {c.get('n')} 的文件 {name} 不在")
    tot = idx.get("chapters_total")
    if tot is not None and tot != len(chs):
        bad.append(f"chapters_total={tot} 与章数 {len(chs)} 不符")
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ws", required=True)
    ap.add_argument("--book-text", required=True, help="book-text 的 git 检出目录")
    ap.add_argument("--rev", default="origin/dev", help="要查的提交／分支")
    ap.add_argument("--base", default=None, help="基线（如 origin/main）；给了才查丢字")
    ap.add_argument("--skip-db", action="store_true", help="不连中心库（跳过空字有卡、夹注依据两项）")
    ap.add_argument("vols", nargs="+")
    a = ap.parse_args(argv)
    bdir = find_book_dir(a.book_text, a.rev, a.ws)
    read = None
    if not a.skip_db:
        from .datastore.d1conn import HttpBackend
        read = HttpBackend().read
    fails = 0
    soft: list[str] = []
    for vol in a.vols:
        t = git_show(a.book_text, a.rev, f"{bdir}/default/{vol}.char.json")
        if t is None:
            print(f"[{vol}] 读不到 {vol}.char.json")
            fails += 1
            continue
        d = json.loads(t)
        cells = cells_of(d)
        probs = check_numbering(cells, d.get("u_max"))
        if a.base:
            bt0 = git_show(a.book_text, a.base, f"{bdir}/default/{vol}.char.json")
            if bt0:
                probs += check_lost(cells_of(json.loads(bt0)), cells)
        if read:
            probs += check_blank_cards(cells, open_card_us(read, a.ws, vol))
            probs += check_jiazhu(read, a.ws, vol, cells)
            bs = basis_summary(read, a.ws, vol)
            if bs:
                soft.append(f"[{vol}] AI 定字事件按依据：" + "、".join(f"{k} {n}" for k, n in sorted(bs.items(), key=lambda x: -x[1])))
        print(f"[{vol}] 格 {len(cells)}：" + ("通过" if not probs else "有问题"))
        for p in probs:
            print("   -", p)
        fails += bool(probs)
    probs = check_index(a.book_text, a.rev, bdir)
    print("[章目录] " + ("通过" if not probs else "有问题"))
    for p in probs:
        print("   -", p)
    if soft:
        print("\n提醒（不算失败）：本检查通过只表示结构没问题，不代表字认得对。凭「整理本同字」「机器首选同字」等非看图依据放行的字，")
        print("放开前请抽样对图看（尤其异体字）；汉书 06、43 全过而用户抽样说异体字错得多就是例子。")
        for t in soft:
            print("  " + t)
    return 1 if (fails or probs) else 0


if __name__ == "__main__":
    sys.exit(main())

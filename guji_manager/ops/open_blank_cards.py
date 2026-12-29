# -*- coding: utf-8 -*-
"""书文是 □ 又没有开着的卡的格 → 补开待审卡（GM2 12-28，总管令：凡留 □ 的格都要有开着的卡）。

输入清单 TSV（表头）：书、册、u、书文格号（页:列:格，无册前缀）、AI字（可空）、备注（可空）。
缺省干跑只出计划；``--apply`` 才开卡并 ``db sync``，开完读回中心库 pending_live（开着的卡 u 对不对得上）。
每格开卡前再查一遍（书＋册＋u）：已有开着的卡不开；有用户／人裁作答的不开；书文现字已不是 □ 不开；
同一 AI 字的旧卡已关的照开（那是关卡造成的 □）。每书每轮最多 ``--cap`` 张。殿本有人工写库锁，只出计划。
``--only-vols`` 限册；一次一本书。
开卡按册分批（每批一条 ``pending add``，逐格的说明与 AI 字走 ``--per-cell``），在同一个常驻子进程里跑（逐张单起 guji 每张启动就 1.5 秒）；
``add`` 整批原子（有一格被拒整批没写），被拒的批对半分开重试，只有被拒的格失败、逐格列出。读回一条 SQL 查一批 u。
"""
from __future__ import annotations

import argparse
import csv
import functools
import json
import os
import subprocess
import sys
from pathlib import Path

SRC = "script:blank-open"
#: 补开的卡没有管线给的原因，照实记 unknown（原来写 stage_missing「管线缺件」是错的，GM 12-29）。同格旧条目带着原因时 pending add 会沿用。
UNKNOWN_WHY = "书文□没有开着的卡、补开时没有原因记录"


BOOK_TEXT = "/root/land-web/book-text"
GROUP_MAX = 200
READBACK_BATCH = 500

#: 常驻子进程：一行一条 argv，回一行 {code, out, err}。协议走另开的 fd，命令里乱打到 fd1 的东西转去 stderr
_WORKER = r"""
import contextlib, io, json, os, sys
proto = os.fdopen(os.dup(1), "w")
os.dup2(2, 1)
from guji_manager._cv import cli_v2
main = cli_v2.main
for line in sys.stdin:
    o, e, code = io.StringIO(), io.StringIO(), 0
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        try:
            code = main(json.loads(line)) or 0
        except SystemExit as x:
            if x.code is None or isinstance(x.code, int):
                code = x.code or 0
            else:
                print(x.code, file=sys.stderr)
                code = 1
        except BaseException as x:
            print(type(x).__name__ + ": " + str(x), file=sys.stderr)
            code = 1
    proto.write(json.dumps({"code": code, "out": o.getvalue()[-2000:], "err": e.getvalue()[-2000:]}) + "\n")
    proto.flush()
"""


class _Guji:
    """常驻 guji 进程（环境在起进程时给定）。"""

    def __init__(self, env: dict):
        self._env, self._p = env, None

    def __call__(self, argv: list[str]) -> tuple[int, str]:
        if self._p is None or self._p.poll() is not None:
            self._p = subprocess.Popen([sys.executable, "-c", _WORKER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=self._env)
        self._p.stdin.write(json.dumps(argv) + "\n")
        self._p.stdin.flush()
        line = self._p.stdout.readline()
        if not line:                       # 子进程死了：这一组算失败，下一组重起
            code = self._p.wait()
            self._p = None
            return code or 1, "guji 子进程意外退出"
        r = json.loads(line)
        return r["code"], r["err"] or r["out"]

    def close(self):
        if self._p is not None and self._p.poll() is None:
            self._p.stdin.close()
            self._p.wait()
        self._p = None


@functools.lru_cache(maxsize=8)
def _vol_chars(bt: str, ws: str, vol: str) -> dict | None:
    """dev 书文里这册 {u: 现字}；读不到返回 None。"""
    d = f"Book/{ws[-3]}/{ws[-2]}/{ws[-1]}/{ws}/default"
    for nm in dict.fromkeys([vol.zfill(2), vol.zfill(3), vol]):
        r = subprocess.run(["git", "-C", bt, "show", f"origin/dev:{d}/{nm}.char.json"], capture_output=True)
        if r.returncode:
            continue
        doc = json.loads(r.stdout)
        out: dict = {}
        for pg in doc["pages"]:
            for col in pg["columns"]:
                for c in (col.get("cells") if isinstance(col, dict) else col):
                    out.setdefault(c.get("u"), c.get("c"))
        return out
    return None


def _cur_char(ws: str, vol: str, u: int, bt: str = BOOK_TEXT) -> str | None:
    """dev 书文里这个（册,u）现在的字；读不到返回 None（不开）。"""
    return (_vol_chars(bt, ws, vol) or {}).get(u)


def plan(rows: list[dict], items: dict[str, list[dict]], answered: set, cur_of, *, cap: int = 300) -> dict:
    """纯函数。rows 每项 {vol,u,a,ai,note}；items {vol: 条目}；answered {(vol,u)}；cur_of(vol,u)→书文现字。"""
    out = {"open": [], "skip": {}, "over_cap": 0}

    def skip(w):
        out["skip"][w] = out["skip"].get(w, 0) + 1
    seen = set()
    for r in rows:
        vol = str(int(r["vol"]))
        u = int(r["u"])
        if (vol, u) in seen:
            skip("清单里重复")
            continue
        seen.add((vol, u))
        if (vol, u) in answered:
            skip("已有用户／人裁作答")
            continue
        by_u = [x for x in (items.get(vol) or []) if x.get("u") == u]
        by_cell = [x for x in (items.get(vol) or []) if x.get("cell") == r["a"] and x.get("u") != u]
        if any(x.get("state") == "open" for x in by_u):
            skip("已有开着的卡")
            continue
        if any(x.get("state") == "open" for x in by_cell):          # 同地址有开着的卡但卡上 u 与书文 u 不同：u 挂错，交补登线修，不另开（会重复）
            skip("同地址有开着的卡但 u 不同（交补登线）")
            out.setdefault("u_mismatch", []).append((vol, u, r["a"]))
            continue
        cur = cur_of(vol, u)
        if cur is None:
            skip("书文读不到这格（不开）")
            continue
        if cur != "□":
            skip("书文现字已不是 □")
            continue
        out["open"].append({**r, "vol": vol, "u": u})
    if len(out["open"]) > cap:
        out["over_cap"] = len(out["open"]) - cap
        out["open"] = out["open"][:cap]
    return out


def _note(r: dict) -> str:
    ai = r.get("ai") or ""
    base = "书文现为 □、这格没有开着的卡" + (f"；AI 曾判「{ai}」但没有合格依据、没写进书文" if ai else "；AI 也没有字")
    return base + ("；" + r["note"] if r.get("note") else "") + "。请对图定字（认不出就标缺字／残损）"


def _add_argv(vol: str, ws: str, wsd: Path, part: list[dict]) -> list[str]:
    """一批格的 ``pending add`` 参数；逐格的说明与 AI 字写进 ``--per-cell`` 文件。"""
    per = {r["a"]: {"note": _note(r), "needs_human": False, "recheck_origin": "first_blank", **({"cand": r["ai"], "cand_by": "AI 曾判字（无合格依据，未写入）"} if r.get("ai") else {})} for r in part}
    f = wsd / f"per-cell-{vol}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(per, ensure_ascii=False), encoding="utf-8")
    cmd = ["pending", "add", vol, *[r["a"] for r in part], "-w", str(wsd), "--text-id", ws, "--chapter", vol.zfill(3), "--allow-unknown", "--unknown-why", UNKNOWN_WHY,
           "--per-cell", str(f), "--src", SRC, "--why", "书文□无卡补开（GM2 12-28）"]
    for r in part:
        cmd += ["--expect-u", f"{r['a']}={r['u']}"]
    return cmd


def add_cards(guji, vol: str, ws: str, wsd: Path, rows: list[dict]) -> list[dict]:
    """开本册的卡；返回逐格结果 [{vol, cell, u, ok, why}]。``add`` 整批原子：被拒就对半分开重试，直到剩下被拒的那一格。"""
    out: list[dict] = []

    def go(part: list[dict]) -> None:
        code, text = guji(_add_argv(vol, ws, wsd, part))
        if code and len(part) > 1:
            go(part[:len(part) // 2])
            go(part[len(part) // 2:])
            return
        for r in part:
            out.append({"vol": vol, "cell": r["a"], "u": r["u"], "ok": code == 0, "why": text.strip()[-200:] if code else ""})
    for i in range(0, len(rows), GROUP_MAX):
        go(rows[i:i + GROUP_MAX])
    return out


def run(ws: str, rows: list[dict], root: Path, *, apply: bool = False, cap: int = 300, only_vols: set | None = None,
        book_text: str = BOOK_TEXT) -> dict:
    from .. import ai_ow_cards as W
    from ..char_track import _http_query
    from ..pending_doc import vol_candidates
    from ..review.answers import answers_by_u, answered as _answered
    if only_vols:
        rows = [r for r in rows if str(int(r["vol"])) in only_vols]
    home = Path(root) / "pend-home"
    wsd = Path(root) / "pend-ws" / ws
    items: dict[str, list[dict]] = {}
    nms: dict[str, str] = {}              # 册（去零）→ 拉待审清单时实际用的册名（books/<名>.yaml、清单文件、pending 命令都用这一个，不再各认各的写法）
    answered: set = set()
    problems: list[str] = []
    for vol in sorted({str(int(r["vol"])) for r in rows}, key=int):
        us = [int(r["u"]) for r in rows if str(int(r["vol"])) == vol]
        try:
            got = answers_by_u(ws, vol, us, lambda sql: _http_query(sql, []))
            answered |= {(vol, u) for u, d in got.items() if _answered(d)}
        except Exception as e:  # noqa: BLE001 —— 读不到作答＝不开
            problems.append(f"册{vol} 读作答失败：{type(e).__name__}: {str(e)[:80]}")
            answered |= {(vol, u) for u in us}
        try:
            nms[vol], items[vol] = W._pull_items(ws, wsd, home, vol, vol_candidates(ws, int(vol)))
        except Exception as e:  # noqa: BLE001
            problems.append(f"册{vol} 拉待审清单失败：{type(e).__name__}: {str(e)[:80]}")
            items[vol] = None
    ok = [r for r in rows if items.get(str(int(r["vol"]))) is not None]
    pl = plan(ok, {k: v for k, v in items.items() if v is not None}, answered, lambda v, u: _cur_char(ws, v, u, book_text), cap=cap)
    res = {"rows": len(rows), "plan_open": len(pl["open"]), "skip": pl["skip"], "u_mismatch": pl.get("u_mismatch", []), "over_cap": pl["over_cap"], "problems": problems, "applied": []}
    if not apply:
        return res
    if W.manual_lock(ws):
        res["manual_lock"] = True
        return res
    env = {**os.environ, "GUJI_DATA_HOME": str(home), "GUJI_WORKSPACE": str(wsd), "GUJI_DATA_SNAPSHOT": "0", "GUJI_ACTOR": "GM2-blank-open"}

    def sh(*a):
        return subprocess.run(["guji", *a], capture_output=True, text=True, env=env)
    n0: dict[str, int] = {}

    def _items_file(vol):
        for nm in dict.fromkeys([vol, vol.zfill(2), vol.zfill(3)]):
            f = home / "main" / ws / f"feedback/lists/pending/{ws}/{nm}.items.jsonl"
            if f.exists():
                return f, f"feedback/lists/pending/{ws}/{nm}.items.jsonl"
        return None, None
    def _sync_vol(vol):
        f, rel = _items_file(vol)
        lines = [x for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
        mine = {json.loads(x)["id"] for x in lines[n0[vol]:]}
        # 新卡要有候选字才许推（pending_cands_gate）：取包、现算候选；现算会顺手给别人的卡补候选，那些不是这次要动的，推前剔掉
        sh("products", "pack", "fetch", vol, "-w", str(wsd))
        c = sh("pending", "cands", vol, "-w", str(wsd), "--text-id", ws, "--chapter", vol.zfill(3))
        if c.returncode:
            res["applied"].append({"vol": vol, "cell": "*", "act": "cands", "ok": False, "why": (c.stderr or c.stdout)[-160:]})
        lines2 = [x for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
        keep = lines2[:n0[vol]] + [x for x in lines2[n0[vol]:] if json.loads(x)["id"] in mine]
        f.write_text("".join(x + "\n" for x in keep), encoding="utf-8")
        p = sh("db", "sync", "-w", str(wsd), "--only", rel)
        if p.returncode:
            res["applied"].append({"vol": vol, "cell": "*", "act": "sync", "ok": False, "why": (p.stderr or p.stdout)[-160:]})
        print(f"册{vol}：开 {len(mine)} 张，推库{'失败' if p.returncode else '完成'}", file=sys.stderr, flush=True)

    # 一册一册做：本册加卡→取包算候选→推库→下一册（中途停掉，已推的册不白做）
    by_vol: dict[str, list] = {}
    for r in pl["open"]:
        by_vol.setdefault(nms.get(str(int(r["vol"])), r["vol"]), []).append(r)
    guji = _Guji(env)
    try:
        for vol in sorted(by_vol, key=int):
            f, _rel = _items_file(vol)
            n0[vol] = len([x for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]) if f else 0
            got = add_cards(guji, vol, ws, wsd, by_vol[vol])
            res["applied"] += got
            if any(x["ok"] for x in got):
                _sync_vol(vol)
    finally:
        guji.close()
    bad = [x for x in res["applied"] if not x["ok"]]
    if bad:
        lines = "".join(f"\n  册{x['vol']} {x['cell']} u{x.get('u', '')}：{x.get('why') or x.get('act', '')}" for x in bad[:50])
        raise SystemExit(f"✗ 开卡有 {len(bad)} 处失败（共 {len(res['applied'])}），其余的已开、已推库；"
                         f"修好后重跑（已开着的卡会自动跳过）：{lines}" + (f"\n  …共 {len(bad)} 处" if len(bad) > 50 else ""))
    res["readback_missing"] = readback(ws, pl["open"])
    return res


def readback(ws: str, rows: list[dict]) -> list[tuple]:
    """中心库里没有开着卡的 [(册, u)]；一条 SQL 查一批 u。"""
    from ..char_track import _http_query
    us = sorted({int(r["u"]) for r in rows})
    got: set = set()
    for i in range(0, len(us), READBACK_BATCH):
        part = ",".join(map(str, us[i:i + READBACK_BATCH]))
        for x in _http_query(f"SELECT u, vol FROM pending_live WHERE ws='{ws}' AND state='open' AND u IN ({part})", []):
            u, vol = (x["u"], x["vol"]) if isinstance(x, dict) else (x[0], x[1])
            if str(vol).isdigit():
                got.add((str(int(vol)), int(u)))
    return [(r["vol"], r["u"]) for r in rows if (str(int(r["vol"])), int(r["u"])) not in got]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("list", help="清单 TSV：书、册、u、书文格号、AI字、备注")
    ap.add_argument("--ws", required=True)
    ap.add_argument("--root", default="/tmp/blank-open")
    ap.add_argument("--cap", type=int, default=300)
    ap.add_argument("--only-vols", default="", help="只做这些册，逗号分隔")
    ap.add_argument("--book-text", default=BOOK_TEXT, help="读书文现字的 book-text 仓（读 origin/dev）")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    rows = []
    for r in csv.DictReader(open(a.list, encoding="utf-8"), delimiter="\t"):
        rows.append({"vol": r["册"], "u": r["u"], "a": r["书文格号"], "ai": (r.get("AI字") or "").strip(), "note": (r.get("备注") or "").strip()})
    ov = {str(int(x)) for x in a.only_vols.split(",") if x.strip()} or None
    res = run(a.ws, rows, Path(a.root), apply=a.apply, cap=a.cap, only_vols=ov, book_text=a.book_text)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    bad = [x for x in res.get("applied", []) if not x["ok"]]
    return 1 if (bad or res.get("problems") or res.get("readback_missing")) else 0


if __name__ == "__main__":
    sys.exit(main())

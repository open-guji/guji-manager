"""书文里的 □ 格有没有待审卡（GM2 12-25，「页型」线报：页单换包后新增的 □ 不会自动开卡，三国志 14 全册 □ 423 个、317 个没卡）。

只读检查：``python3 -m guji_manager.ops.blank_cards --char <14.char.json> --ws <工作区> --text-id <书id> --vol 14
[--products <包根>] [--pages 页,页…] [--tsv 输出] [--cmds]``。

每个 □ 格分类（先到先得）：
  标记     fig／unk（图、缺字标记）——不要卡；
  有卡     同格有开着的卡；
  卡格号错 同 u 有开着的卡，但卡上格号≠书文格号（待 ``guji pending remap``）；
  已落定   同格有人审落定（resolved）的卡或人撤的卡，不重开；
  无卡     其余（含「机器关卡」：卡被管线按新单关了、书文仍 □——三国志 14 的 241 格多是这种；「从无卡」）——再按新包 char_decide 分：包有字未放行（带包的待审原因）、包已放行书文仍 □、包无此格（空位／没切出）。
``--cmds`` 按待审原因分组打出 ``guji pending add`` 命令（只给「包有字未放行」且包带原因的格；其余要人看）。
需要用户页单：``--pages`` 只看这些页（缺省全册）。读不到卡文件（没拉库）报错退出，不当 0。
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path


def pack_info(products: str | Path | None, vol: str) -> dict[str, dict]:
    """{格号(不带册号): {char, admit, reason}}；没有包返回 {}。"""
    out: dict[str, dict] = {}
    if not products:
        return out
    from ..products_io import decide_pages
    for f in decide_pages(products, vol):      # 新旧目录名都认（GUJI-903）
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for c in (__import__("guji_manager.products_io", fromlist=["layer"]).layer(raw) or {}).get("columns") or []:
            for ch in c.get("chars") or []:
                i = str(ch.get("id") or "")
                if i.count(":") >= 3:
                    out[i.split(":", 1)[1]] = {"char": ch.get("char"), "admit": bool(ch.get("admit")),
                                               "reason": ch.get("pending_reason")}
    return out


def classify(char_doc: dict, items: dict, pack: dict[str, dict], pages: set[int] | None = None) -> list[dict]:
    """items：``ItemStore.items``（id→条目，含 state／cell／u）。返回 [{cell,u,cls,sub,reason}]。"""
    by_cell: dict[str, list] = collections.defaultdict(list)
    by_u: dict[int, list] = collections.defaultdict(list)
    for r in items.values():
        by_cell[r["cell"]].append(r)
        if r.get("u") is not None:
            by_u[int(r["u"])].append(r)
    rows = []
    for p in char_doc.get("pages", []):
        if pages and p["page"] not in pages:
            continue
        for c in p.get("columns", []):
            for x in c.get("cells", []):
                if x.get("c") != "□":
                    continue
                a, u = x["a"], x.get("u")
                row = {"cell": a, "u": u, "page": p["page"], "cls": "", "sub": "", "reason": ""}
                rs = list(by_cell.get(a, [])) + [r for r in by_u.get(int(u), []) if r["cell"] != a] if u is not None else list(by_cell.get(a, []))
                same = [r for r in rs if r["cell"] == a]
                if x.get("fig") is not None or x.get("unk") is not None:
                    row["cls"] = "标记"
                elif any(r["state"] == "open" for r in same):
                    row["cls"] = "有卡"
                elif any(r["state"] == "open" for r in rs):
                    row["cls"] = "卡格号错"
                elif any(r["state"] == "resolved" or (r["state"] == "withdrawn" and r["cell"] == a) for r in rs):
                    row["cls"] = "已落定"           # 人审落定／人撤的卡：不重开
                else:
                    row["cls"] = "无卡"
                    row["hist"] = "机器关卡" if any(r["state"] == "closed" for r in rs) else "从无卡"   # close／pipeline＝机器按新单关的，书文仍 □ 就该有卡
                    pk = pack.get(a)
                    if not pack:
                        row["sub"] = "没有包产物（判不出）"
                    elif pk is None:
                        row["sub"] = "包无此格（空位／没切出）"
                    elif pk["admit"]:
                        row["sub"] = f"包已放行「{pk['char']}」书文仍□"
                    else:
                        row["sub"] = f"包有字未放行「{pk['char']}」"
                        row["reason"] = pk.get("reason") or ""
                rows.append(row)
    return rows


def commands(rows: list[dict], book: str, ws: str = "<工作区>") -> list[str]:
    g: dict[str, list[str]] = collections.defaultdict(list)
    for r in rows:
        if r["cls"] == "无卡" and r["sub"].startswith("包有字未放行") and r["reason"]:
            g[r["reason"]].append(r["cell"])
    return [f'guji pending add {book} {" ".join(cs)} --reason {rs} --src script:blank-cards --why "换包后新增□补开待审卡" -w {ws}'
            for rs, cs in sorted(g.items())]


def summary(rows: list[dict]) -> str:
    c = collections.Counter(r["cls"] for r in rows)
    s = "、".join(f"{k}{v}" for k, v in sorted(c.items()))
    sub = collections.Counter(r["sub"].split("「")[0] for r in rows if r["cls"] == "无卡")
    hist = collections.Counter(r.get("hist", "") for r in rows if r["cls"] == "无卡")
    return (f"□ {len(rows)} 格：{s or '无'}" + ("；无卡分（包）：" + "、".join(f"{k}{v}" for k, v in sorted(sub.items())) if sub else "")
            + ("；无卡分（卡史）：" + "、".join(f"{k}{v}" for k, v in sorted(hist.items())) if hist else ""))


def launch_uncovered(char_doc: dict, gate_cells) -> list[dict]:
    """首发收尾必做：导出的 char.json 里每个 □（非 fig／unk 标记）都要在待审名单（gate 的 rows）里，名单里的格后面 ``guji land`` 才会开卡；
    不在名单里的 □ 首发后就是「□ 又没卡」。gate_cells：gate 行的 cell（``<书>:<页>:<栏>:<格>``）或不带书的格号。返回 [{cell,u,page}]。"""
    cov = {str(c).split(":", 1)[1] if str(c).count(":") >= 3 else str(c) for c in gate_cells}
    out = []
    for p in char_doc.get("pages", []):
        for c in p.get("columns", []):
            for x in c.get("cells", []):
                if x.get("c") != "□" or x.get("fig") is not None or x.get("unk") is not None:
                    continue
                if x["a"] not in cov:
                    out.append({"cell": x["a"], "u": x.get("u"), "page": p["page"]})
    return out


def tail_check(ws, text_id: str, vol: str, char_path: str | Path, products_dir=None) -> dict:
    """换包收尾必做：读本机待审条目（含卡史）与落好的书文，返回 {n_blank, n_missing, summary, cmds, done}。
    n_missing＝无卡的 □（不含「包无此格」＝空位）；>0 则 done=False（这次换包标「未收尾」，书线跑完 cmds 再复查到 0）。
    读不到条目／书文时 done=False、summary 写原因（不当 0）。products_dir：本册包目录（含 char_decide）。"""
    from ..review import pending_items as P
    from ..datastore.workcopy import data_dir
    try:
        items = P.ItemStore.open(data_dir(Path(ws)), text_id, vol).items
        doc = json.loads(Path(char_path).read_text(encoding="utf-8"))
    except (OSError, ValueError, SystemExit) as e:
        return {"n_blank": None, "n_missing": None, "summary": f"□ 卡检查没做成：{e}", "cmds": [], "done": False}
    if not items:
        return {"n_blank": None, "n_missing": None, "summary": "□ 卡检查没做成：本机待审条目 0 条（先 guji db pull），不当 0", "cmds": [], "done": False}
    pack = pack_info(Path(products_dir).parent, Path(products_dir).name) if products_dir else {}
    rows = classify(doc, items, pack)
    miss = [r for r in rows if r["cls"] in ("无卡", "卡格号错") and not r["sub"].startswith("包无此格")]
    return {"n_blank": len(rows), "n_missing": len(miss), "summary": summary(rows), "cmds": commands(rows, vol, str(ws)),
            "done": not miss}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--char", required=True)
    ap.add_argument("--ws", help="工作区（读本机待审条目文件，含关闭的卡史）；不给就读中心库 pending_live（只有开着的卡，没有卡史）")
    ap.add_argument("--text-id", required=True)
    ap.add_argument("--vol", required=True, help="册号，如 14／05（读中心库时与 pending_live.vol 同写法）")
    ap.add_argument("--products")
    ap.add_argument("--pages")
    ap.add_argument("--tsv")
    ap.add_argument("--cmds", action="store_true")
    a = ap.parse_args(argv)
    if a.ws:
        from ..review import pending_items as P
        from ..datastore.workcopy import data_dir
        try:
            store_items = P.ItemStore.open(data_dir(Path(a.ws)), a.text_id, a.vol).items
        except (OSError, ValueError) as e:
            sys.exit(f"✗ 读不到待审条目文件（先 guji db pull）：{e}")
    else:
        from ..datastore import d1conn as D
        with D.query_source("GM2/blank_cards"):
            cur = D.connect().execute("select item_id,cell,state,u from pending_live where book=? and vol=?", (a.text_id, a.vol))
            store_items = {r[0]: {"id": r[0], "cell": r[1], "state": r[2], "u": r[3]} for r in cur.fetchall()}
    if not store_items:
        sys.exit("✗ 待审条目 0 条：多半没拉库，不当 0 报")
    store = type("S", (), {"items": store_items})
    doc = json.loads(Path(a.char).read_text(encoding="utf-8"))
    pages = {int(x) for x in a.pages.split(",") if x} if a.pages else None
    rows = classify(doc, store.items, pack_info(a.products, a.vol), pages)
    print(summary(rows))
    if a.tsv:
        Path(a.tsv).write_text("页\t格\tu\t类\t卡史\t包细分\t包待审原因\n" + "\n".join(
            f"{r['page']}\t{r['cell']}\t{r['u']}\t{r['cls']}\t{r.get('hist','')}\t{r['sub']}\t{r['reason']}" for r in rows) + "\n", encoding="utf-8")
    if a.cmds:
        print("\n".join(commands(rows, a.vol, a.ws)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

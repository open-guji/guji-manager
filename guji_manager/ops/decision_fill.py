"""中心库：给已写的决定事件补空字段（目前只补 u；GM2 12-25，KX 康熙 03 册 30 条 AI 看图事件缺 u）。

为什么不直接改行：Worker 没有改已有行的接口（只有 submit／void／restore），原行是有效的决定，抄一份会变成同格两条。
所以沿用 11-25 u-migrate 的抄写法：**原行一字不动**；追加一条同内容、id 加 ``~u``、batch 加 ``~u``、ts 不变、level／confirmed／by／confirmedBy 不变的新行，
只多两样：``u``（以及 ``extra._ev.target.anchor.u``）和 ``extra.u_fill``（谁、何时、凭哪张表、原事件 id）。读口按 ``~`` 前的根批次、``~u`` 同源件合并（和 u-migrate 同口径）。

白名单：只补 ``u``；原行 u 非空且不同→拒；原行字／kind 与表里事件字不同→拒；书文该格的 u 或字与表不符→拒；
已有 ``~u`` 抄件：u 相同算已补（跳过），不同→拒。缺省干跑；``--apply`` 前备份原行到 ``--backup``；写后逐条读回比字段。
「能落」闸：补 u 会让这些事件在有账的册里开始作数，所以写前核书文该格现字＝事件字（落字是空操作），有不等的整次拒（``--allow-landable`` 才放，先用 land-web 干跑）。

表（tsv）：默认列 事件／格键／事件字／书文现字／书文u／三样对得上；只取「三样对得上」＝是 的行。

    python -m guji_manager.ops.decision_fill u --ws 988mhdsvsz --table 补u表.tsv --by GM2 --backup /mnt/project-files/GM2备份/x.json            # 干跑
    python -m guji_manager.ops.decision_fill u --ws 988mhdsvsz --table 补u表.tsv --by GM2 --backup … --apply
"""
from __future__ import annotations

import hashlib
import json
import os
import time

from .. import human_legacy

SUFFIX = "~u"
COLS = ("ws", "id", "book", "unit", "u", "u2", "cell_key", "sub", "kind", "value", "item", "item_ver", "level", "submitted_by", "source",
        "batch", "ts", "note", "extra", "confirmed", "confirmed_by")
_SQL = "SELECT " + ", ".join(COLS) + " FROM text_decision WHERE ws = ? AND id IN ({})"


def read_table(path: str, ev_col="事件", u_col="书文u", ok_col="三样对得上", ok_val="是", ch_col="事件字", key_col="格键") -> list[dict]:
    lines = open(path, encoding="utf-8").read().splitlines()
    head = lines[0].split("\t")
    ix = {h: i for i, h in enumerate(head)}
    out = []
    for ln in lines[1:]:
        f = ln.split("\t")
        if len(f) <= max(ix[ev_col], ix[u_col], ix[ok_col]):
            continue
        if f[ix[ok_col]].strip() != ok_val:
            continue
        out.append({"id": f[ix[ev_col]].strip(), "u": int(f[ix[u_col]]), "char": f[ix[ch_col]], "key": f[ix[key_col]], "text_char": f[ix["书文现字"]] if "书文现字" in ix else None, "iou": float(f[ix["框IoU"]]) if "框IoU" in ix and f[ix["框IoU"]] else None})
    return out


def fetch(q, ws: str, ids: list[str]) -> dict[str, dict]:
    out = {}
    for i in range(0, len(ids), 40):
        part = ids[i:i + 40]
        for r in q(_SQL.format(",".join("?" * len(part))), [ws, *part]):
            d = dict(zip(COLS, r))
            out[d["id"]] = d
    return out


def build(row: dict, u: int, *, by: str, at: str, table_name: str, table_sha: str, approval: dict | None = None) -> dict:
    """原行 → 抄件（Worker submit-many 入参形状）。只改 u、id、batch，并在 extra 记 u_fill。"""
    extra = row.get("extra")
    extra = json.loads(extra) if isinstance(extra, str) else dict(extra or {})
    ev = extra.get("_ev")
    if isinstance(ev, dict):
        ev = json.loads(json.dumps(ev))
        t = ev.setdefault("target", {})
        t["anchor"] = {**(t.get("anchor") or {}), "u": int(u)}
        extra["_ev"] = ev
    human_legacy.carry(extra, row["id"])                        # 原行是登记过的历史裁定：抄件标明，出处核认得
    extra["u_fill"] = {"from": row["id"], "u": int(u), "by": by, "at": at, "table": table_name, "table_sha256": table_sha, **({"page_stamp_waived": approval} if approval else {})}
    item = None
    if row.get("item"):
        item = {"id": row["item"], "ver": row.get("item_ver")}
    d = {"ws": row["ws"], "book": row["book"], "unit": row["unit"], "u": int(u), "u2": row.get("u2"), "sub": row.get("sub"),
         "cellKey": row.get("cell_key"), "kind": row["kind"], "value": row.get("value") or "", "item": item, "note": row.get("note") or "",
         "source": row.get("source") or "", "batch": str(row.get("batch") or "") + SUFFIX, "extra": extra, "id": row["id"] + SUFFIX,
         "ts": row["ts"], "level": row["level"], "confirmed": bool(row.get("confirmed")), "by": row.get("submitted_by"),
         "confirmedBy": row.get("confirmed_by")}
    return {k: v for k, v in d.items() if v is not None}


def plan(rows: list[dict], orig: dict[str, dict], copies: dict[str, dict], text_of=None, *, allow_landable=False, swap_ok=None, approved: dict | None = None, **meta) -> dict:
    """纯函数：返回 {todo:[抄件入参], skip:[…], reject:[…]}。reject 非空就整次不写。"""
    todo, skip, reject = [], [], []
    for r in rows:
        o = orig.get(r["id"])
        if o is None:
            reject.append((r["id"], "库里没有这条事件"))
            continue
        if o["kind"] != "confirm":
            reject.append((r["id"], f"kind={o['kind']}，不是 confirm"))
            continue
        if (o.get("value") or "") != r["char"]:
            reject.append((r["id"], f"事件字 {o.get('value')!r} ≠ 表里 {r['char']!r}"))
            continue
        if o.get("u") is not None and int(o["u"]) != r["u"]:
            reject.append((r["id"], f"原行已有 u={o['u']}，和要补的 {r['u']} 不同"))
            continue
        if o.get("u") is not None:
            skip.append((r["id"], "原行已有同值 u"))
            continue
        c = copies.get(r["id"] + SUFFIX)
        if c is not None:
            (skip if c.get("u") is not None and int(c["u"]) == r["u"] else reject).append((r["id"], "已有 ~u 抄件" + ("" if c.get("u") is not None and int(c["u"]) == r["u"] else f"但 u={c.get('u')}≠{r['u']}")))
            continue
        if text_of is not None:
            cell = text_of(o)
            if not cell or cell.get("u") is None or int(cell["u"]) != r["u"]:
                reject.append((r["id"], f"书文该格 u={None if not cell else cell.get('u')}，不是 {r['u']}"))
                continue
            if cell.get("c") != r["char"] and not allow_landable:
                reject.append((r["id"], f"书文现字 {cell.get('c')!r}≠事件字 {r['char']!r}：补 u 后可能落字，先用 land-web 干跑"))
                continue
        if swap_ok is not None and not swap_ok(o, r["u"]):
            reject.append((r["id"], "页图可能换过："+getattr(swap_ok, "why", {}).get(r["id"], "未通过页状态核对")))
            continue
        todo.append(build(o, r["u"], approval=(approved or {}).get(r["id"]), **meta))
    return {"todo": todo, "skip": skip, "reject": reject}


def verify(orig: dict[str, dict], after: dict[str, dict], todo: list[dict]) -> list[str]:
    """写后读回：原行不变；抄件除 u／id／batch／extra 外与原行一致。"""
    bad = []
    for d in todo:
        oid = d["id"][:-len(SUFFIX)]
        o, c = orig[oid], after.get(d["id"])
        if c is None:
            bad.append(f"{d['id']} 读不回")
            continue
        for k in ("ws", "book", "unit", "cell_key", "kind", "value", "level", "submitted_by", "source", "ts", "confirmed", "confirmed_by", "note"):
            if (o.get(k) or None) != (c.get(k) or None):
                bad.append(f"{d['id']} {k} 不同：{o.get(k)!r} → {c.get(k)!r}")
        if c.get("u") != d["u"]:
            bad.append(f"{d['id']} u={c.get('u')}≠{d['u']}")
        if str(c.get("batch")) != str(o.get("batch")) + SUFFIX:
            bad.append(f"{d['id']} batch 不对")
    return bad


def read_approved(path: str) -> dict[str, dict]:
    """点头清单 tsv：事件／点头人／依据（链接或原话出处），三列都必填，缺一行整次拒。"""
    lines = open(path, encoding="utf-8").read().splitlines()
    ix = {h: i for i, h in enumerate(lines[0].split("\t"))}
    out = {}
    for n, ln in enumerate(lines[1:], 2):
        f = ln.split("\t")
        if not ln.strip():
            continue
        ev, who, why = (f[ix[c]].strip() if len(f) > ix[c] else "" for c in ("事件", "点头人", "依据"))
        if not (ev and who and why):
            raise SystemExit(f"点头清单第 {n} 行缺 事件／点头人／依据")
        out[ev] = {"by": who, "basis": why}
    return out


def page_checker(q, ws: str, rows: list[dict], min_iou: float = 0.98, approved: dict | None = None):
    """按页判「页图换没换」（CV0 04:30Z，总管 04:32Z 改窄）。三样都满足才许补，否则拒并写原因：
    ①页状态戳：事件锚的 cells_sha 与身份账里该页**现行行**的 cells_sha 完全相同（页图／切分从事件到现在没变；账从中心库 uid_ledger 现取）；
    ②账里该页现行行 map[格键] == 要补的 u；③表里的框 IoU ≥ min_iou（事件框对现行 u 的框，由书线核，这里只认记录，没有记录＝拒）。
    返回 ``swap_ok(原行, u) -> bool``；原因存在 ``swap_ok.why[事件id]``。字相同由 plan 另核。"""
    import tempfile
    from pathlib import Path
    iou = {r["id"]: r.get("iou") for r in rows}
    books = sorted({str(r["key"]).split(":")[0] for r in rows})
    root = Path(tempfile.mkdtemp(prefix="dfill-uid-"))
    from ..uid.ledger import Ledger
    leds = {}
    for b in books:
        vals = [x[0] for x in q("SELECT raw FROM uid_ledger WHERE ws = ? AND src_path = ? ORDER BY src_line", [ws, f"feedback/uid/{b}.jsonl"])]
        if vals:
            (root / f"{b}.jsonl").write_text("\n".join(vals) + "\n", encoding="utf-8")
            leds[b] = Ledger.load(b, root)
    why: dict[str, str] = {}

    def ok(o, u):
        i = o["id"]
        ex = o.get("extra")
        ex = json.loads(ex) if isinstance(ex, str) else (ex or {})
        anc = ((ex.get("_ev") or {}).get("target") or {}).get("anchor") or {}
        sha = anc.get("page_sha") or anc.get("cells_sha")
        key = str(o.get("cell_key") or "")
        parts = key.split(":")
        if len(parts) != 4 or not isinstance(sha, str):
            why[i] = "事件没带页状态戳（cells_sha）或格键不全：查不到页图记录"
            return False
        led = leds.get(parts[0])
        if led is None:
            why[i] = f"中心库没有 {parts[0]} 册身份账：查不到页图记录"
            return False
        line = led.page(int(parts[1]))
        if not line:
            why[i] = "账里没有该页现行行"
            return False
        if line.get("cells_sha") != sha and i not in (approved or {}):
            why[i] = "页状态戳与账里该页现行行不同：页图／切分变过（不在点头清单里）"
            return False
        if (line.get("map") or {}).get(key) != int(u):
            why[i] = f"账里该页现行行该格 u={(line.get('map') or {}).get(key)}，不是 {u}"
            return False
        if iou.get(i) is None or iou[i] < min_iou:
            why[i] = f"框 IoU={iou.get(i)}，不足 {min_iou}（或表里没记录）"
            return False
        return True
    ok.why = why
    return ok


def main(argv=None) -> int:
    import argparse
    import sys
    from pathlib import Path
    ap = argparse.ArgumentParser(prog="python -m guji_manager.ops.decision_fill", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("u", help="补 u（抄写法，原行不动）")
    p.add_argument("--ws", required=True)
    p.add_argument("--table", required=True)
    p.add_argument("--by", required=True)
    p.add_argument("--backup", required=True, help="写前把原行存到这个 json（--apply 才写，干跑只检查路径可写）")
    p.add_argument("--book-text", default=os.environ.get("GUJI_BOOK_TEXT_ROOT"), help="book-text 的 git 克隆根（要有历史；核书文该格 u、字、事件当时的 u、事件后有无换包提交）")
    p.add_argument("--approved", help="点头清单 tsv（列：事件／点头人／依据）：清单内的事件可跳过「页状态戳不同」这一条，其余三条照旧；清单外一条不放")
    p.add_argument("--allow-landable", action="store_true")
    p.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    from ..char_track import _http_query as q
    from ..decisions_client import DecisionsClient
    rows = read_table(a.table)
    sha = hashlib.sha256(Path(a.table).read_bytes()).hexdigest()[:16]
    orig = fetch(q, a.ws, [r["id"] for r in rows])
    copies = fetch(q, a.ws, [r["id"] + SUFFIX for r in rows])
    text_of = None
    if a.book_text:
        from ..review.settle_sync import book_text_reader
        rd = book_text_reader(a.book_text)

        def text_of(o, _rd=rd, _ws=a.ws):
            ck = str(o.get("cell_key") or "")
            parts = ck.split(":")
            if len(parts) < 4:
                return None
            return _rd({"_text_id": _ws, "_vol": parts[0], "cell": ":".join(parts[1:])})
    approved = read_approved(a.approved) if a.approved else None
    swap_ok = page_checker(q, a.ws, rows, approved=approved)
    if a.book_text is None and a.apply:
        print("没给 --book-text（核书文该格 u 与字），--apply 被拒", file=sys.stderr)
        return 2
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    pl = plan(rows, orig, copies, text_of, allow_landable=a.allow_landable, swap_ok=swap_ok, approved=approved, by=a.by, at=at, table_name=Path(a.table).name, table_sha=sha)
    rep = {"ws": a.ws, "table": Path(a.table).name, "sha256": sha, "表里要补": len(rows), "待写抄件": len(pl["todo"]), "跳过": pl["skip"], "拒绝": pl["reject"], "apply": a.apply}
    if pl["reject"]:
        rep["结论"] = "有拒绝项，整次不写"
        json.dump(rep, sys.stdout, ensure_ascii=False, indent=1); print()
        return 2
    if a.apply and pl["todo"]:
        Path(a.backup).parent.mkdir(parents=True, exist_ok=True)
        Path(a.backup).write_text(json.dumps({"ws": a.ws, "at": at, "by": a.by, "rows": [orig[d["id"][:-len(SUFFIX)]] for d in pl["todo"]]}, ensure_ascii=False, indent=1), encoding="utf-8")
        res = DecisionsClient().submit_many(pl["todo"], by=a.by, caller_kind="script")
        rep["写入"] = res
        after = fetch(q, a.ws, [d["id"] for d in pl["todo"]])
        orig2 = fetch(q, a.ws, [d["id"][:-len(SUFFIX)] for d in pl["todo"]])
        bad = verify(orig, after, pl["todo"]) + [f"{k} 原行被改动" for k, v in orig.items() if k in orig2 and v != orig2[k]]
        rep["读回"] = {"不符": bad, "读回条数": len(after)}
        if bad:
            json.dump(rep, sys.stdout, ensure_ascii=False, indent=1); print()
            return 3
    json.dump(rep, sys.stdout, ensure_ascii=False, indent=1); print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

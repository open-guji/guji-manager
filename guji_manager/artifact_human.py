"""用户在 artifact 审阅页点选后，书线把结果写成人裁（level=human）的标准入口（GM2 12-24，ZM 殿本 2b 页 5 条被「anon:线名非人裁」挡掉的教训）。

表（tsv，制表符）：册、格号、u、字、点选时间、页面链接、点选记录、线名、批名（可空）、备注（可空）
- 页面链接（https）和点选记录（集合名:记录 id，或导出文件路径＋行）必填：这是「真是用户点过」的凭证，写进 extra.artifact；缺则整表拒收。
- 线名＝写这批的线（ASCII，如 ZM），只记 extra.artifact.writer，不当提交人；提交人 by 一律写 ``sheldon``（用户本人的标准写法，land-web 认）。
- ts 用点选时间（不是写入时间），次序才对得上之后的裁定。批名缺省 ``H-<线名>-artifact-<日期>``。
- 拦截规则不变：脚本线名（anon:ZM 之类）、没有凭证的行照旧不算人裁。整簇点选另在 extra 加 selection=整簇点选、gid、not_gold=true（CV0 规定）。
默认只演练；--apply 才写。
"""
from __future__ import annotations

import csv
import json
import re
import sys
from datetime import datetime, timezone

COLS = ("册", "格号", "u", "字", "点选时间", "页面链接", "点选记录", "线名")
SRC_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
URL_RE = re.compile(r"^https://\S+$")


def read_table(path: str) -> list[dict]:
    out = []
    with open(path, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        miss = [c for c in COLS if c not in (rd.fieldnames or [])]
        if miss:
            raise SystemExit(f"点选表缺列：{miss}（需要 {'、'.join(COLS)}；批名、备注、整簇gid 可选）")
        for n, r in enumerate(rd, 2):
            who = f"第 {n} 行"
            if not URL_RE.match((r["页面链接"] or "").strip()):
                raise SystemExit(f"{who}：「页面链接」要 https 链接（用户点的那张页），现为 {r['页面链接']!r}")
            if not (r["点选记录"] or "").strip():
                raise SystemExit(f"{who}：「点选记录」必填（ArtifactData 集合名:记录 id，或导出文件路径＋行号），这是真是用户点过的凭证")
            src = (r["线名"] or "").strip()
            if not SRC_RE.match(src) or src.lower().startswith(("member", "anon")):
                raise SystemExit(f"{who}：「线名」写写入线的 ASCII 名（如 ZM），不是会员号／匿名号，现为 {src!r}")
            ch = (r["字"] or "").strip()
            if len(ch) != 1:
                raise SystemExit(f"{who}：「字」要一个字，现为 {ch!r}")
            try:
                ts = datetime.strptime(r["点选时间"].strip(), "%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                raise SystemExit(f"{who}：「点选时间」写 UTC，形如 2026-12-24T06:16:37Z，现为 {r['点选时间']!r}")
            if not re.fullmatch(r"\d+:\d+:\d+:\d+[ab]?(\.\d+)?", (r["格号"] or "").strip().replace("-", "")) and not re.fullmatch(r"\d+:\d+:\d+:-?\d+[ab]?", (r["格号"] or "").strip()):
                raise SystemExit(f"{who}：「格号」写 册:页:列:格（如 50:195:2:20），现为 {r['格号']!r}")
            out.append({"book": r["册"].strip(), "cell_key": r["格号"].strip(), "u": int(r["u"]), "char": ch, "ts": r["点选时间"].strip(),
                        "url": r["页面链接"].strip(), "record": r["点选记录"].strip(), "writer": src,
                        "batch": (r.get("批名") or "").strip() or None, "note": (r.get("备注") or "").strip(),
                        "gid": (r.get("整簇gid") or "").strip() or None})
    return out


def book_source_revs(ws: str) -> dict[str, int]:
    """中心库 books 表里各册 yaml 的 source_rev（没写的册不在返回里＝cv 读口不设换图源闸）。读不到中心库就抛错，不静默当「没有」。"""
    import re
    from .land_web import _d1, q
    out = {}
    for r in q(_d1(), "SELECT book, raw FROM books WHERE ws = ?", [ws]):
        m = re.search(r"^source_rev:\s*(\d+)", r.get("raw") or "", re.M)
        if m:
            out[str(r["book"])] = int(m.group(1))
    return out


def book_names(ws: str) -> list[str]:
    """中心库 books 表里这个工作区的现行册名。读不到中心库就抛错。"""
    from .land_web import _d1, q
    return [str(r["book"]) for r in q(_d1(), "SELECT book FROM books WHERE ws = ?", [ws])]


def with_envelope(d: dict, revs: dict[str, int]) -> dict:
    """补事件信封 extra._ev（cv 读口按它还原事件；12-24 康熙整簇 295 格教训：锚缺 source_rev，有 source_rev 的册会被换图源闸静默丢掉）。
    这册 yaml 有 source_rev 就必写进锚；锚里一定带 u。"""
    anchor = {"u": d["u"]}
    if d["book"] in revs:
        anchor["source_rev"] = revs[d["book"]]
    d["extra"]["_ev"] = {"actor": "user", "reviewer": d["by"], "source_format": None,
                         "target": {"anchor": anchor, "book": d["book"], "col": None, "key": d["cellKey"], "page": None, "slot": None,
                                    "step": "char_decide", "unit": "cell"},
                         "p": {"v": "confirm", "shape": d["value"], "level": "human", "by": d["by"], "channel": d["source"], "note": d["note"]}}
    return d


def build(rows: list[dict], today: str | None = None) -> list[dict]:
    """点选行 → submit-many 的决定（level=human、confirmed、by=sheldon、source=artifact）。id 由 批名＋册＋u 定，重写同 id 幂等。"""
    today = today or datetime.now(timezone.utc).strftime("%Y%m%d")
    out = []
    for r in rows:
        batch = r["batch"] or f"H-{r['writer']}-artifact-{today}"
        ex = {"u": r["u"], "artifact": {"url": r["url"], "record": r["record"], "clicked_at": r["ts"], "writer": r["writer"]}}
        if r["gid"]:
            ex.update(selection="整簇点选", gid=r["gid"], not_gold=True)
        out.append({"book": r["book"], "unit": "cell", "u": r["u"], "kind": "confirm", "value": r["char"], "cellKey": r["cell_key"],
                    "batch": batch, "source": "artifact", "note": r["note"] or f"用户在 artifact 页点选（{r['writer']} 照页写）；页 {r['url']}",
                    "extra": ex, "id": f"evt_{batch}_{r['book']}_{r['u']}", "ts": r["ts"], "level": "human", "confirmed": True,
                    "confirmedBy": "auto", "by": "sheldon"})
    ids = [d["id"] for d in out]
    if len(set(ids)) != len(ids):
        raise SystemExit("同一批里同一格（册,u）写了不止一行，请先去重")
    return out


def readback_missing(decs: list[dict], fetch) -> list[tuple[str, str]]:
    """写完逐条读回（点选页漏写人裁的根治，康熙 03 点 54 只收 36、殿本 7 格点了没写）：返回「库里没有这条 id、或值不是点选字」的 (格键, 原因)。
    ``fetch(book, u)`` 返回该格现有决定行列表（DecisionsClient.list_page 的第一个返回值）。"""
    bad = []
    for d in decs:
        rows = fetch(d["book"], d["u"]) or []
        hit = [r for r in rows if r.get("id") == d["id"]]
        if not hit:
            bad.append((d["cellKey"], "库里没有这条"))
        elif (hit[0].get("value") or "") != d["value"]:
            bad.append((d["cellKey"], f"库里值「{hit[0].get('value')}」≠点选字「{d['value']}」"))
    return bad


def run(ws: str, path: str, apply: bool = False, today: str | None = None, expect: int | None = None) -> int:
    """``expect``＝点选页导出里的点选条数：表行数对不上就拒写（页上点了、表里漏了，等于漏写人裁）。"""
    from .decisions_client import DecisionsClient
    decs = build(read_table(path), today)
    if expect is not None and expect != len(decs):
        raise SystemExit(f"点选表 {len(decs)} 行，点选页导出是 {expect} 条，对不上：先补全再写（漏写的格不会有人裁）")
    revs = book_source_revs(ws)
    for d in decs:
        d["ws"] = ws
        with_envelope(d, revs)
        a = d["extra"]["_ev"]["target"]["anchor"]
        if d["book"] in revs and a.get("source_rev") != revs[d["book"]]:
            raise SystemExit(f"{d['cellKey']}：册 {d['book']} 有 source_rev，锚没带，拒收")
    print(f"点选行 {len(decs)}：" + "、".join(f"{d['cellKey']} {d['value']}" for d in decs[:12]) + ("…" if len(decs) > 12 else ""))
    if not apply:
        print("（演练，没写；加 --apply 才写）")
        return 0
    from . import old_key_guard                       # 旧格号重录闸（GM2 9b0f71b8）：点选写入也要过，不能绕过 decisions_sync
    old_key_guard.check(ws, decs)
    res = DecisionsClient().submit_many(decs, by="sheldon", caller_kind="script")
    print(json.dumps({k: res.get(k) for k in ("submitted", "inserted", "rejected")}, ensure_ascii=False))
    cli = DecisionsClient()
    bad = readback_missing(decs, lambda b, u: cli.list_page(ws, book=b, u=u, level="human")[0])
    if bad:
        print(f"读回失败：{len(bad)} 条没落库或值不对：{bad[:10]}", file=sys.stderr)
    else:
        print(f"读回：{len(decs)} 条全部在库、值相符")
    return 1 if res.get("rejected") or bad else 0


if __name__ == "__main__":
    _exp = next((int(a.split("=", 1)[1]) for a in sys.argv if a.startswith("--expect=")), None)
    sys.exit(run(sys.argv[1], sys.argv[2], "--apply" in sys.argv, expect=_exp))

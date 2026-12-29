"""新图页同批换（特例，不是平时「按页换包」的入口）。

出处：GUJI-895 评论 15491——用户 12-28 04:36Z 答「同批换」：换用新图的页，页表、平移表、账、书文、旧配置行跟新图同一批换，
范围只限页单（``tools/dianjiao/ai_hold/新图页同批换页单.tsv``）内的页，逐页逐格过闸，闸不放松。
平时换包仍然按册，不按页（用户 12-22 23:00Z）。本模块只认页单：页不在单里一律拒，**不得当作通用按页换包入口**。

做两件事（都只读，不写任何库）：
- ``plan``：页单校验＋每页要按序做的五样和现有命令（见 ai-team 通用/按页换通用步骤-GM2-1226.md），任何一样不成整页退回（书文和账同批退）。
- 用法（每页）：**换前先备份这页的五样**（页表、平移表、账行、书文 char.json、旧配置行）；换后**必须跑 verify**，一条不过就用备份**整页还原**（书文和账同批退，先问 GM2），不许留半换的页。
- ``verify``：换完（或换前基线）按 u 核这些页：账与书文同格同号、实字没丢、用户／读者裁定的 u 还在且字对得上、开着的待审卡 u 在书文里且在原格址。
"""
from __future__ import annotations

import csv
from pathlib import Path

ALLOW_F = Path(__file__).resolve().parents[2] / "tools" / "dianjiao" / "ai_hold" / "新图页同批换页单.tsv"

STEPS = ("页表（publish_pages.py）", "平移表（册 页 dx dy）", "账（guji uid advance --shift；推中心库前要点名放行这些页）",
         "书文（guji swap book-text --only-pages）", "旧配置行（page_pins／border_detect／cell_shrink／补锚）")


def allowlist(path: Path = ALLOW_F) -> set[tuple[str, int, int]]:
    out = set()
    with open(path, encoding="utf-8") as f:
        for r in list(csv.reader(f, delimiter="\t"))[1:]:
            if len(r) >= 4 and r[1]:
                out.add((r[1], int(r[2]), int(r[3])))
    return out


def check_pages(ws: str, vol, pages, allow=None) -> list[str]:
    """页不在页单里的返回拒绝原因（空表＝全在单里）。"""
    allow = allowlist() if allow is None else allow
    return [f"册{vol} 页{p} 不在新图页同批换页单里（本命令只认页单，不是通用按页换包入口）" for p in pages if (ws, int(vol), int(p)) not in allow]


def _real(c) -> bool:
    return bool(c) and c not in ("□", "■") 


def verify_page(page: int, ledger: dict[str, int], new_cells: dict[str, tuple], old_cells: dict[str, tuple] | None,
                rulings: list[dict], cards: list[dict]) -> list[tuple[str, str]]:
    """纯函数。ledger：{格址: u}（本页账现行）；new_cells／old_cells：{格址: (u, 字)}（本页书文换后／换前）；
    rulings：用户或读者裁定 [{u, value}]（value 空＝不是字的裁定，不比字）；cards：开着的待审卡 [{cell, u}]。
    返回 [(类, 说明)]，空＝全过。"""
    bad: list[tuple[str, str]] = []
    la, na = set(ledger), set(new_cells)
    for a in sorted(la - na):
        bad.append(("账有书文没有", f"{a} u{ledger[a]}"))
    for a in sorted(na - la):
        bad.append(("书文有账没有", f"{a} u{new_cells[a][0]}"))
    for a in sorted(la & na):
        if new_cells[a][0] != ledger[a]:
            bad.append(("号不同", f"{a} 账u{ledger[a]} 书文u{new_cells[a][0]}"))
    new_by_u = {v[0]: (a, v[1]) for a, v in new_cells.items() if v[0] is not None}
    if old_cells:
        for a, (u, c) in old_cells.items():
            if _real(c) and u in new_by_u and not _real(new_by_u[u][1]):
                if u not in {x["u"] for x in cards}:        # 有字→□ 且没开着的卡（blank_regress 同口径）：读者看到空字没处点
                    bad.append(("有字变□无卡", f"u{u} 旧「{c}」→新 □（{new_by_u[u][0]}）"))
            elif _real(c) and u not in new_by_u:
                bad.append(("丢实字", f"u{u} 旧「{c}」在新书文里没有这个号"))
    for r in rulings:
        u = r["u"]
        if u not in new_by_u:
            bad.append(("裁定挂空", f"u{u}「{r.get('value', '')}」新书文没有此号"))
        elif r.get("value") and _real(new_by_u[u][1]) and new_by_u[u][1] != r["value"]:
            bad.append(("裁定字不符", f"u{u} 裁定「{r['value']}」书文「{new_by_u[u][1]}」（{new_by_u[u][0]}）"))
    for c in cards:
        u = c["u"]
        if u not in new_by_u:
            bad.append(("卡 u 不在书文", f"{c['cell']} u{u}"))
        elif new_by_u[u][0] != c["cell"]:
            bad.append(("卡址错位", f"卡{c['cell']} u{u} 书文在 {new_by_u[u][0]}"))
    return bad


def plan_text(ws: str, vol, pages) -> str:
    why = check_pages(ws, vol, pages)
    if why:
        return "✗ 拒绝：\n" + "\n".join(why)
    lines = [f"册{vol} 页{','.join(map(str, pages))}：每页按序做五样，一样不成整页退回（书文和账同批退，先问 GM2）："]
    lines += [f"  {i}. {s}" for i, s in enumerate(STEPS, 1)]
    lines.append("  换前：先备份这页的五样。不过就用备份整页还原，不许留半换的页。")
    lines.append("  换完：python -m guji_manager.swap.page_batch verify … 全过才算成；有一条不过就停并报。")
    return "\n".join(lines)


def _cells_of(char_json: dict, pages) -> dict[int, dict[str, tuple]]:
    out: dict[int, dict[str, tuple]] = {int(p): {} for p in pages}
    for pg in char_json.get("pages") or []:
        if pg["page"] in out:
            for col in pg["columns"]:
                for x in col["cells"]:
                    out[pg["page"]][x["a"]] = (x.get("u"), x.get("c"))
    return out


def main(argv=None) -> int:
    import argparse
    import json
    ap = argparse.ArgumentParser(description="新图页同批换：plan／verify（只读；只认页单）")
    ap.add_argument("action", choices=["plan", "verify"])
    ap.add_argument("--ws", required=True)
    ap.add_argument("--vol", required=True)
    ap.add_argument("--pages", required=True, help="页，逗号分隔")
    ap.add_argument("--new-char", help="verify：换后（或现行）book-text 的 册.char.json")
    ap.add_argument("--old-char", help="verify：换前备份的 char.json（核丢实字；不给就不核）")
    a = ap.parse_args(argv)
    pages = [int(x) for x in a.pages.split(",")]
    vol = str(int(a.vol))
    if a.action == "plan":
        print(plan_text(a.ws, vol, pages))
        return 0 if not check_pages(a.ws, vol, pages) else 2
    why = check_pages(a.ws, vol, pages)
    if why:
        print("✗ 拒绝：\n" + "\n".join(why))
        return 2
    from ..datastore.d1conn import connect
    from ..datastore.sqlsource import SqlSource
    from ..pending_doc import fetch_pending_doc
    from ..uid.ledger import Ledger
    src = SqlSource(connect())
    ls = sorted((json.loads(x["raw"]) for x in src.rows("uid_ledger", ws=a.ws) if str(x["book"]).lstrip("0") == vol), key=lambda d: str(d.get("ts")))
    cur = Ledger(vol, None, ls).current()
    new = _cells_of(json.load(open(a.new_char)), pages)
    old = _cells_of(json.load(open(a.old_char)), pages) if a.old_char else {}
    dec = [r for b in dict.fromkeys((vol, vol.zfill(2), vol.zfill(3))) for r in src.rows("text_decision", ws=a.ws, book=b)    # 册号写法不一（1／01／001），都读
           if r["level"] in ("human", "reader") and r["kind"] == "confirm"]
    doc = fetch_pending_doc(a.ws, vol, script="guji-page-batch", timeout=120)
    rc = 0
    for p in pages:
        led = {k.split(":", 1)[1]: u for k, u in cur.items() if k.split(":")[1] == str(p)}
        us = {v[0] for v in new[p].values() if v[0] is not None} | set(led.values())
        rul = [{"u": r["u"], "value": r["value"]} for r in dec if r["u"] in us]
        cards = [{"cell": c["cell"], "u": c["u"]} for c in (doc.get("cells") or []) if str(c["cell"]).split(":")[0] == str(p) and isinstance(c.get("u"), int)]
        bad = verify_page(p, led, new[p], old.get(p) if a.old_char else None, rul, cards)
        print(f"册{vol} 页{p}：账{len(led)}格 书文{len(new[p])}格 裁定{len(rul)}条 开卡{len(cards)}张 → " + ("全过" if not bad else f"{len(bad)} 项不过"))
        for k, m in bad[:20]:
            print(f"   ✗ {k}：{m}")
        rc |= bool(bad)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())

"""现行 ★main 包「整页 0 格、书文却有真字」只读扫描（GM2 12-28，换包干跑暴露：12-23 前存的 main 包没有 page_check，换包才发现）。

做法：每册取 main 指针 → manifest；有 ``page_check`` 的直接用记录里的 0 字页（zero_text＋zero_known），不下载；
没有记录的取包（只解 char_decide／seed_admit／border_detect_gate 三步）现算 ``pack_pages.zero_text_pages``，用后即删。
再和现行书文（book-text 检出）逐页比：0 字页上书文有真字 → 列出（要查漏切、重出包，或确是空白页就登记 blank_pages.json）。
结果按包标签缓存（``--cache``，标签不变不重扫），每日监控只会重扫指针变了的册；只读，不动任何库／包／书文。
``python3 -m guji_manager.ops.main_zero_scan --ws 988g25ri0x --book-text <检出> [--out 结果.tsv] [--cache c.json]``
不扣册配置登记的非正文页（题署等）：它们书文有字、包无字层也会出现在表里，由书线判是否登记。"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

STEPS = "char_decide,seed_admit,border_detect_gate"


def real_text_pages(book_text: str, ws: str, vol: str, pages: set[int]) -> set[int]:
    """book-text 里这册 ``pages`` 中有真字（非 □、非图／标记）的页。读不到 → 空集。"""
    for nm in dict.fromkeys([vol, vol.zfill(2), vol.zfill(3), str(int(vol)) if vol.isdigit() else vol]):
        f = Path(book_text) / "Book" / ws[-3] / ws[-2] / ws[-1] / ws / "default" / f"{nm}.char.json"
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out = set()
        for pg in d.get("pages", []):
            n = pg.get("page") if isinstance(pg, dict) else None
            if n is None or int(n) not in pages:
                continue
            if any(x.get("c") not in (None, "", "□") and x.get("fig") is None and x.get("unk") is None
                   for c in pg.get("columns", []) if int(c.get("col") or 0) < 100000 for x in c.get("cells", [])):
                out.add(int(n))      # 表格列（col≥100000，史記 09–14、汉书 05–11 等表册）不在定字层里，不算「书文有字」
        return out
    return set()


def main_vols(ws: str, src) -> list[str]:
    """R2 里这个 ws 有 main 指针的册。"""
    from ..datastore import packs as P
    pre = f"products/{P.R2_WS.get(ws, ws)}/"
    rows = src._call("GET", "/v1/packs", query={"bucket": P._bucket(src), "prefix": pre})["packs"]
    vols = set()
    for r in rows:
        parts = r["key"].split("/")
        if len(parts) >= 5 and parts[3] == P.MAIN_DIR:
            vols.add(parts[2])
    return sorted(vols)


def zero_pages_of(ws: str, vol: str, label: str, man: dict, wsdir: str) -> tuple[list[int], str]:
    """(0 字页, 来源)。来源＝记录／现算／读不到。"""
    pc = man.get("page_check")
    if isinstance(pc, dict) and pc.get("zero_computed"):
        return sorted({int(p) for p in (pc.get("zero_text") or []) + (pc.get("zero_known") or [])}), "记录"
    from . import pack_pages as PG
    root = Path(tempfile.mkdtemp(prefix="mzs_"))
    try:
        from ..datastore import packs as P
        P.fetch_products(vol, root, label=label, steps=STEPS.split(","))
        computed, pages = PG.zero_text_pages(root, vol, None, ws, {})
        return (pages, "现算") if computed else ([], "读不到定字层")
    finally:
        shutil.rmtree(root, ignore_errors=True)


KNOWN_FILE = Path(__file__).resolve().parent.parent.parent / "tools" / "dianjiao" / "main_zero_scan_已知.tsv"
STALE_DAYS = 14


def load_known(path: Path | str | None = None) -> dict[tuple[str, str, int], dict]:
    """已知登记：书id／册／页／说明（书线写）／登记日（YYYY-MM-DD）／负责人。读不到 → 空（全当新增，宁可多报）。"""
    out: dict[tuple[str, str, int], dict] = {}
    try:
        lines = Path(path or KNOWN_FILE).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for ln in lines[1:]:
        c = ln.split("\t")
        if len(c) >= 5 and c[2].strip().isdigit():
            out[(c[0].strip(), c[1].strip().lstrip("0") or "0", int(c[2]))] = {"说明": c[3], "日期": c[4].strip(), "负责人": c[5] if len(c) > 5 else ""}
    return out


def classify(rows: list[tuple], known: dict, today=None) -> tuple[list, list, list]:
    """(新增, 已知, 已知超期)：已知页只报数；新增才告警；已知超过 STALE_DAYS 天没动再提醒一次（登记日起算，书线更新日期即重新计时）。"""
    from datetime import date
    today = today or date.today()
    new, ok, stale = [], [], []
    for r in rows:
        k = (r[0], r[1].lstrip("0") or "0", int(r[2]))
        kn = known.get(k)
        if kn is None:
            new.append(r)
            continue
        try:
            age = (today - date.fromisoformat(kn["日期"])).days
        except ValueError:
            age = STALE_DAYS + 1          # 日期不对按超期报
        (stale if age > STALE_DAYS else ok).append((*r, kn["说明"], kn["负责人"], kn["日期"]))
    return new, ok, stale


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ws", required=True, help="书 id（可逗号分隔多本）")
    ap.add_argument("--book-text", required=True)
    ap.add_argument("--vols", default=None, help="只扫这几册（缺省该书全部有 main 的册）")
    ap.add_argument("--out", default=None)
    ap.add_argument("--cache", default=None, help="标签→0 字页缓存（json）；标签没变不重扫")
    ap.add_argument("--known", default=None, help="已知登记 tsv（缺省 tools/dianjiao/main_zero_scan_已知.tsv）")
    ap.add_argument("--wsdir", default=None, help="含 .central.json 的工作区目录（缺省 /tmp/ws-scan/<ws>）")
    a = ap.parse_args(argv)
    import os
    from ..datastore import packs as P
    cache = {}
    if a.cache and Path(a.cache).is_file():
        cache = json.loads(Path(a.cache).read_text(encoding="utf-8"))
    rows = []
    for ws in a.ws.split(","):
        wsdir = a.wsdir or f"/tmp/ws-scan/{ws}"
        os.environ["GUJI_WORKSPACE"] = wsdir
        src = P._client()
        vols = [v.strip() for v in a.vols.split(",")] if a.vols else main_vols(ws, src)
        for vol in vols:
            try:
                label = P.main_label(vol, src, ws=ws)
                if not label:
                    continue
                key = f"{ws}:{vol}:{label}"
                if key not in cache:
                    man = P.pack_manifest(vol, label, src, ws=ws)
                    pages, how = zero_pages_of(ws, vol, label, man, wsdir)
                    cache[key] = {"pages": pages, "how": how}
                z = cache[key]
                hit = sorted(real_text_pages(a.book_text, ws, vol, set(z["pages"])))
                for p in hit:
                    rows.append((ws, vol, str(p), label, z["how"]))
                print(f"{ws} {vol} 0字页{len(z['pages'])} 书文有字{len(hit)} ({z['how']})", file=sys.stderr, flush=True)
            except Exception as e:  # noqa: BLE001 —— 一册读不到不拖住整扫
                print(f"⚠ {ws} {vol}：{type(e).__name__}: {str(e)[:120]}", file=sys.stderr)
        if a.cache:
            Path(a.cache).write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    new, ok, stale = classify(rows, load_known(a.known))
    print(f"main 包 0 格而书文有字：新增 {len(new)} 页（告警）；已知 {len(ok)} 页（只报数）；已知超 {STALE_DAYS} 天没动 {len(stale)} 页（提醒）", file=sys.stderr)
    for r in new:
        print("  新增：" + ":".join(r[:3]), file=sys.stderr)
    for r in stale:
        print(f"  超期：{':'.join(r[:3])} {r[5]}（{r[6]}，{r[7]}）", file=sys.stderr)
    text = "书id\t册\t页\tmain包标签\t来源\n" + "".join("\t".join(r) + "\n" for r in rows)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 1 if (new or stale) else 0      # 退出码 1＝有新增或超期，每日监控据此告警


if __name__ == "__main__":
    raise SystemExit(main())

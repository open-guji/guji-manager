"""存包／标 main 前查「失败页」和「0 字页」（CV0 12-23：史記影子 24 册 p2/91/97/160/176 丢正文，pipeline 部分页失败仍退出码 0，
手动 `pack push` 照存）。任务库那条路（jobs/runner）已拦页级失败；这里补手动存包与标 main。

- 失败页：各步 `_manifest.jsonl` 里每个页键的最新记录 status＝failed。
- 0 字页：定字层（char_decide／seed_admit）整页没有一个字。登记的非正文页（册配置 page_kinds）和闸判空白页除外；
  包里没有定字层（只跑到定字前）→ 「没算 0 字页」，既不当 0 字拦、也不当通过，失败页照查。
- 放行：``--allow-pages`` 写明页、``--allow-why`` 写理由，记进 manifest 的 page_check；标 main 用同一个 ``blocks`` 再核一遍。
"""
from __future__ import annotations

import json
import re
from pathlib import Path


def _pno(key: str) -> int | None:
    m = re.search(r"(\d+)", str(key))
    return int(m.group(1)) if m else None


BLANK_FILE = Path(__file__).parent.parent / "config" / "blank_pages.json"


def load_blank(path: Path | str | None = None) -> dict:
    try:
        return (json.loads(Path(path or BLANK_FILE).read_text(encoding="utf-8")).get("blank")) or {}
    except (OSError, ValueError):
        return {}


KNOWN_FILE = Path(__file__).parent.parent / "config" / "zero_text_known.json"


def load_known(path: Path | str | None = None) -> set[str]:
    try:
        return set(json.loads(Path(path or KNOWN_FILE).read_text(encoding="utf-8")).get("known") or [])
    except (OSError, ValueError):
        return set()


def known_pages_with_text(known: set[str], book_text: str | None = None) -> set[str]:
    """基线（只告警）页里现行书文（book-text 检出里的 ``<册>.char.json``）已经有真字的：这些页不再是「空白／疑缺页」，该照拦
    （GM2 12-28：后汉书 06:82 等 10 页在基线里，后来补了字，换包才被「保旧页 u 作废」挡下）。读不到书文 → 空集（不改变原行为）。
    键＝书id:册:页；真字＝不是 □、不是图／标记。"""
    import os
    root = book_text or os.environ.get("GUJI_BOOK_TEXT")
    if not root:
        return set()
    out: set[str] = set()
    by_vol: dict[tuple[str, str], set[int]] = {}
    for k in known:
        b, _, rest = k.partition(":")
        v, _, pg = rest.partition(":")
        if b and v and pg.isdigit():
            by_vol.setdefault((b, v), set()).add(int(pg))
    for (b, v), pages in by_vol.items():
        f = Path(root) / "Book" / b[-3] / b[-2] / b[-1] / b / "default" / f"{v}.char.json"
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for pg in d.get("pages", []):
            n = pg.get("page") if isinstance(pg, dict) else None
            if n is None or int(n) not in pages:
                continue
            if any(x.get("c") not in (None, "", "□") and x.get("fig") is None and x.get("unk") is None
                   for c in pg.get("columns", []) for x in c.get("cells", [])):
                out.add(f"{b}:{v}:{int(n)}")
    return out


def failed_pages(root: Path | str, book: str, steps: list[str] | None = None) -> dict[str, list[int]]:
    """{步: [页]}：每步 `_manifest.jsonl` 里页键最新记录是 failed 的页。"""
    out: dict[str, list[int]] = {}
    base = Path(root) / book
    for d in sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []:
        if steps and d.name not in steps:
            continue
        mf = d / "_manifest.jsonl"
        if not mf.exists():
            continue
        last: dict[str, str] = {}
        for ln in mf.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(ln)
                last[str(r["key"])] = str(r.get("status") or "ok")
            except (ValueError, KeyError, TypeError):
                continue
        bad = sorted({n for k, st in last.items() if st == "failed" and (n := _pno(k)) is not None})
        if bad:
            out[d.name] = bad
    return out


def zero_text_pages(root: Path | str, book: str, nonbody: dict | None = None, ws: str | None = None,
                    blank: dict | None = None) -> tuple[bool, list[int]]:
    """(算了没有, 页)。没有定字层页文件＝没算。扣：册配置登记的非正文页、闸判空白页、config/blank_pages.json 登记的空白页（键 书id:册:页）。"""
    ws = ws or ""            # 书 id 由调用方给（pack_pages 不 import col_leak／datastore.packs：避免 import 环）
    blank = load_blank() if blank is None else blank
    from ..products_io import decide_pages, layer_strict
    vol = Path(root) / book
    files = decide_pages(vol)
    if not files:
        return False, []
    nb = {str(int(k)) for k in (nonbody or {}) if str(k).isdigit()}
    out: list[int] = []
    for f in files:
        m = re.match(r"p(\d+)", f.stem)
        if not m:
            continue
        pg = int(m.group(1))
        if str(pg) in nb or (ws and f"{ws}:{book}:{pg}" in blank):
            continue
        try:
            gate = (json.loads((vol / "border_detect_gate" / f.name).read_text(encoding="utf-8")).get("border_detect_gate_manifest") or {})
        except (OSError, ValueError):
            gate = {}
        if gate.get("page_type") == "blank":
            continue
        try:
            cols = layer_strict(json.loads(f.read_text(encoding="utf-8"))).get("columns") or []
        except (OSError, ValueError, KeyError):
            out.append(pg)               # 读不出定字层页文件，按没有字算（要放行就写明）
            continue
        if not any(c.get("chars") for c in cols):
            out.append(pg)
    return True, sorted(out)


def uncut_cells(root: Path | str, book: str) -> list[str]:
    """切分（row_segment）标了字（kind 不是 blank）、cell_shrink 却没收的格（0.8.115，全上古文 001 p135:12:14a 漏一字）：→ ['页:列:格号']。
    只告警不拦。没有 row_segment／cell_shrink 页文件的页跳过（失败页另查）。"""
    vol = Path(root) / book
    out: list[str] = []
    rs = vol / "row_segment"
    if not rs.is_dir() or not (vol / "cell_shrink").is_dir():
        return out
    for f in sorted(rs.glob("p*.json")):
        g = vol / "cell_shrink" / f.name
        if not g.exists():
            continue
        try:
            cols = (json.loads(f.read_text(encoding="utf-8")).get("cells") or {}).get("columns") or []
            have = {m.groups() for m in re.finditer(r'"id":\s*"[^":]*:(\d+):(\d+):(-?\d+[ab]{0,2})(?:\.\d)?"', g.read_text(encoding="utf-8"))}
        except (OSError, ValueError, AttributeError):
            continue
        pg = str(_pno(f.stem))
        for c in cols:
            for x in c.get("cells") or []:
                if x.get("kind") == "blank" or x.get("slot") is None:
                    continue
                key = (pg, str(c.get("col")), f"{x['slot']}{x.get('sub') or ''}")
                if key not in have:
                    out.append(":".join(key))
    return out


STRICT_STOP_FILE = "_strict_stop.json"      # 执行机严格停时写在 <产物根>/<册>/：存包记进 page_check，promote／标 main 拒绝


def write_strict_stop(root: Path | str, book: str, pages: list[int], pins: list[str], why: str = "") -> Path:
    f = Path(root) / book / STRICT_STOP_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"pages": sorted(int(p) for p in pages), "pins": sorted(pins), "why": why,
                             "missing": "char_decide 起各步"}, ensure_ascii=False), encoding="utf-8")
    return f


def clear_strict_stop(root: Path | str, book: str) -> bool:
    """删标记（本次跑完 char_decide、检查通过、补账没严格停才调）。有标记且删了回 True。"""
    f = Path(root) / book / STRICT_STOP_FILE
    try:
        f.unlink()
        return True
    except OSError:
        return False


def read_strict_stop(root: Path | str, book: str) -> dict | None:
    try:
        d = json.loads((Path(root) / book / STRICT_STOP_FILE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def skipped_type_pages(root: Path | str, book: str, pages: list[int]) -> dict[str, str]:
    """0 字页里页型被判成跳过（label 等，不是 body／blank）的：页→页型。这类页常是卷末短页（只有一两列字）被误判跳过，
    12-23 全唐文 024:154 等；真是题署／封面的登记 nonbody，有字的要报 CV2。"""
    out: dict[str, str] = {}
    for pg in pages:
        f = Path(root) / book / "border_detect_gate" / f"p{pg:04d}.json"
        try:
            t = (json.loads(f.read_text(encoding="utf-8")).get("border_detect_gate_manifest") or {}).get("page_type")
        except (OSError, ValueError):
            continue
        if t and t not in ("body", "blank"):
            out[str(pg)] = str(t)
    return out


def check(root: Path | str, book: str, nonbody: dict | None = None, steps: list[str] | None = None,
          ws: str | None = None, blank: dict | None = None, ran_pages: set[int] | None = None,
          human_rows: list[dict] | None = None, text_skip: set[int] | None = None) -> dict:
    """``ran_pages``＝本单实际跑的页（部分页重跑的单）：0 字页只拦这些页，没跑的页（底包带来的）只告警，列进 ``zero_unrun``。"""
    res = {"failed": failed_pages(root, book, steps)}
    ss = read_strict_stop(root, book)
    if ss:
        res["strict_stop"] = ss
    ws = ws or ""
    if steps and not any(s in ("char_decide", "seed_admit") for s in steps):
        res["zero_computed"], res["zero_text"] = False, []
    else:
        res["zero_computed"], res["zero_text"] = zero_text_pages(root, book, nonbody, ws, blank)
    if text_skip is None:                          # 册配置 text_skip_pages 登记的页（装订重复叶、缺影像灰图占位）：本来就不出正文，0 字页不报、不用进基线
        try:
            from ..text_skip import skip_pages
            text_skip = set(skip_pages(book))
        except Exception:  # noqa: BLE001 —— 读不到册配置当没有登记
            text_skip = set()
    if text_skip:
        res["zero_text_skip"] = [p for p in res["zero_text"] if p in text_skip]
        res["zero_text"] = [p for p in res["zero_text"] if p not in text_skip]
    known = load_known() if ws else set()          # 12-23 main 包里已有的 0 字页（基线）：只告警不拦，新出现的才拦
    known -= known_pages_with_text(known)          # 12-28：基线页现行书文已有真字的不再放过（要配 GUJI_BOOK_TEXT；没配照旧）
    res["zero_known"] = [p for p in res["zero_text"] if f"{ws}:{book}:{p}" in known]
    res["zero_text"] = [p for p in res["zero_text"] if f"{ws}:{book}:{p}" not in known]
    if ran_pages:
        res["zero_unrun"] = [p for p in res["zero_text"] if p not in ran_pages]
        res["zero_text"] = [p for p in res["zero_text"] if p in ran_pages]
    res["uncut"] = uncut_cells(root, book)
    if res["zero_computed"]:       # 人裁晚于该页定字产物且没体现：存包不拦，标 main／换包拦（ops/stale_human）
        try:
            from . import stale_human as SH
            res["snapshot"] = SH.pack_record(root, book)          # 存包之后才写的人裁，之后拿它对当下的决定表再核（SH.live）
            if human_rows is not None:
                sh = SH.scan(root, book, human_rows)
                res["stale_human"] = {"pages": sh["pages"], "cells": len(sh["blocked"]), "same": sh["same"],
                                      "sample": [f"{b['key']}:人裁{b['human']}/包{b['pack'] or '无'}" for b in sh["blocked"][:6]]}
        except Exception as e:  # noqa: BLE001 —— 核对自己出错不拦，记一笔
            res["stale_human"] = {"error": f"{type(e).__name__}: {e}"[:200]}
    sk = skipped_type_pages(root, book, sorted(set(res["zero_text"]) | set(res["zero_known"])))
    if sk:
        res["zero_skipped"] = sk
    return res


def parse_allow(s: str | None) -> set[int]:
    out: set[int] = set()
    for part in filter(None, (x.strip() for x in str(s or "").split(","))):
        a, _, b = part.partition("-")
        if a.isdigit() and (not b or b.isdigit()):
            out.update(range(int(a), int(b or a) + 1))
    return out


def blocks(pc: dict | None, allow: set[int] | None = None, allow_why: str | None = None, *, for_push: bool = False) -> list[str]:
    """拒存／拒标 main 的理由（空＝过）。``pc``＝check() 的结果或 manifest 里的 page_check；放行页要有理由。"""
    if not pc:
        return []
    allowed = set(allow or set()) | set(pc.get("allowed") or [])
    why = (allow_why or pc.get("allow_why") or "").strip()
    ok = allowed if why else set()
    out = []
    ss = pc.get("strict_stop")
    if ss and not for_push:      # 严格停下的上游包：能存（留着补锚后当 base 重交），不能标 main／换包；--allow-pages 放不了
        out.append(f"严格停：平移页 {ss.get('pages')} 上有带 u 不带框的钉 {ss.get('pins')}，没入账、缺 {ss.get('missing') or 'char_decide 起各步'}；"
                   "补锚或入账后以此包为 base 从 char_decide 重交")
    fl: dict[int, list[str]] = {}
    for step, pages in (pc.get("failed") or {}).items():
        for n in set(pages) - ok:
            fl.setdefault(n, []).append(step)
    if fl:
        pg = sorted(fl)
        steps = sorted({x for v in fl.values() for x in v})
        out.append(f"失败页 {len(pg)} 页（{'、'.join(map(str, pg[:12]))}{'…' if len(pg) > 12 else ''}；涉及 {len(steps)} 步：{'、'.join(steps[:4])}{'…' if len(steps) > 4 else ''}）")
    zt = sorted(set(pc.get("zero_text") or []) - ok)
    if zt and not for_push:      # 12-23：0 字页不在存包时拦（#31236 整册跑 1 小时 46 分，存包被 1 页拦掉）：包照存、记「待核 0 字页」，不能标 main／换包，到登记空白或重切为止
        out.append(f"0 字页 {len(zt)} 页（{'、'.join(map(str, zt[:12]))}{'…' if len(zt) > 12 else ''}，不是登记的空白页）")
    sh = pc.get("stale_human") or {}
    shp = sorted(set(sh.get("pages") or []) - ok)
    if shp and not for_push:     # 0.8.118：人裁晚于该页定字产物、没体现在包里的页：存包照存，不能标 main／换包（--allow-pages 加理由可放行）
        out.append(f"人裁晚于定字产物且没体现 {len(shp)} 页（{'、'.join(map(str, shp[:12]))}{'…' if len(shp) > 12 else ''}；{'、'.join(sh.get('sample') or [])}）："
                   f"以此包为 base，--from char_decide --pages {','.join(map(str, shp[:30]))} 重交")
    return out


def pending_zero(pc: dict | None) -> list[int]:
    """待核 0 字页：存了包、但不能标 main／换包的 0 字页（放行了的不算）。"""
    if not pc:
        return []
    allowed = set(pc.get("allowed") or []) if (pc.get("allow_why") or "").strip() else set()
    return sorted(set(pc.get("zero_text") or []) - allowed)


def note(pc: dict) -> str | None:
    """没算的提示、已知基线 0 字页提示（都不拦）。"""
    out = []
    pz = pending_zero(pc)
    if pz:
        out.append(f"待核 0 字页 {len(pz)} 页（{'、'.join(map(str, pz[:12]))}{'…' if len(pz) > 12 else ''}，不是登记的空白页）：包照存，但不能标 main／换包；"
                   "看原图：真空白登记 config/blank_pages.json，有字是切分漏页报 CV2 重切")
    if not pc.get("zero_computed"):
        out.append("没算 0 字页（包里没有定字层）；失败页已查")
    if pc.get("zero_known"):
        out.append(f"另有 {len(pc['zero_known'])} 页 0 字页是 12-23 起的已知基线（config/zero_text_known.json），只告警：{'、'.join(map(str, pc['zero_known'][:12]))}"
                   + ("…" if len(pc["zero_known"]) > 12 else "") + "；看图后真空白登记 blank_pages.json，漏字补好后从基线删")
    if pc.get("zero_unrun"):
        out.append(f"另有 {len(pc['zero_unrun'])} 页 0 字页不是本单跑的（底包带来的），只告警：{'、'.join(map(str, pc['zero_unrun'][:12]))}"
                   + ("…" if len(pc["zero_unrun"]) > 12 else ""))
    if pc.get("uncut"):
        u = pc["uncut"]
        out.append(f"切分标了字、cell_shrink 没收的格 {len(u)} 个（页:列:格，{'、'.join(u[:12])}{'…' if len(u) > 12 else ''}），不拦：看图，有字的报 CV2")
    if pc.get("zero_skipped"):
        sk = pc["zero_skipped"]
        out.append(f"0 字页里 {len(sk)} 页页型被判成跳过（{'、'.join(f'{p}:{t}' for p, t in list(sk.items())[:8])}）：看图，页上有成列字的是卷末短页被误判，报 GM2／CV2")
    return "；".join(out) or None

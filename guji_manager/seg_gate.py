"""`guji seg gate`：标 main 前的切分「不回退闸」（A22，2026-11-13，Sheldon 定）。

拿两份 `guji seg check` 的输出目录比：新包（候选 main）和旧包（现役 main）。只看「结构」类的列
（钉子未生效、格号不符、版式不符、需钉子），装饰和对位类不管。

挡标 main 的只有两类（退出码 3）：
1. **回退**：新包里的结构列，旧包里这一列不是结构列（新包把原来没毛病的列切坏了）；
2. **页级错**：一页里结构列 ≥ `--page-cols`（缺省 4）列且占该页有记录列的一半以上（整页列网错一列这类），
   且旧包这页没这么坏。

不算回退（2026-11-14，全唐文 R020）：新包冒出来的结构列，若两份 seg check 都带 `格几何.tsv`、这一列格号集合一样、
格框和收墨字框（整页坐标）各边挪不到 `GEO_SAME_TOL` 格高，算「格几何没变」——切分没动，结构旗是对位、放行、参校本等下游变了
（全唐文 s1 对 g1：143 列回退里 QTW 看图 73 列格子没变，闸按 0.05 格高收 53 列，32 列真回退一列不放）。这些列照样进 `切分未定.tsv`（结构问题还在，只是不是这包切坏的）。
页级降级（seg check 同页 ≥3 列对位串错降成提示）的门槛闸里不动：格线挪过的列，切得更好和真切坏在列清单上分不开
（R020 剩 90 列里 32 列真回退），只能看图。

不挡、但要交代的：旧包就有的结构列（已知未清）。每列看根因台账（ai-team domain/CV/A22/切分根因台账.tsv）
有没有挂上：挂上的记根因号，没挂上的列成「未登记」提醒，**不挡**。

不管挡不挡，都出 `切分未定.tsv`：新包里所有剩下的结构列（册、页、列、处置、根因号）。下游各层照常推进别的页，
这些列先跳过或当待审，切分修好、重跑后从表里消失。

非正文页（2026-12-14，三国志 10:91、15:163 卷首题名页声明 roster 后仍被页级错挡）：册配置 `page_kinds` 声明为
roster／table／cover 的页（`--nonbody-yaml` 给册 yaml，round-check 自动读工作区册 yaml），这些页上的结构列**不算回退、不算页级错**，
单列「非正文页（不挡）」，照样进 `切分未定.tsv`（处置后标「非正文」）。当前只优化正文页，非正文页的格位不按正文版式量，结构旗多是版式本来就不同。

换图页（2026-12-14，后汉书 21／22／28 重拆 18 页）：候选包这页的原图（包里 `_raw_index.json` 的 sha）与对照包不同——
页图重拆／换图源后，旧包的列几何对不上新图，列图再生不出来（StaleRenderError），旧包这页也没有可比的「原来没毛病」。
round-check 对照包那份 seg check 不查这些页，闸收 `--resourced 册:页 …`：这些页上的结构列**不算回退**，单列「换图页（无基线）」，
照样进 `切分未定.tsv`（处置后标「换图」）；**页级错照挡**（重拆就是为了修整页错列，重拆后还整页坏要挡）。

对位串错回退（2026-12-15，全上古文 cv0.11.3 轮检 597 列回退，CV2 判读）：新包冒出来的结构列若**只因对位串错（pair，seg check 的 ALIGN 旗，结构分＝3×ALIGN）**，且
旧包本列已经带对位串错（处置「对位串错·整页」「…无逐列参校」或例格带「对位串错」），或旧包同页 ≥ `PAIR_PAGE_DOWN`（3）列带对位串错（整页被页级降级成提示、没进闸）——
新包 pair 少了，每页剩 1–2 列、低于页级降级门槛，反成结构列，闸误判回退（pair 越少回退越多）。pair 只看放行与参校对位，不看切线。这类列记「已知（旧包同页降级）」，
**不算回退、不挡**，报告和 gate.json 单列计数并逐列列出（不静默），照样进 `切分未定.tsv`（回退列标「旧包已降级」）。页级错的判定不动。

旧包无格（2026-12-21，全上古文 011:110:1、010:96:13；CV4 统计任务库 1034 张收轮检查单，四本书只有这 2 列）：新包冒出来的结构列，若旧包**同一页查过**
（有 `格几何.tsv` 行）而**这一列在旧包里一格也没有**（整列丢了／没切出），新包把它切出来了——没有「原来没毛病」的东西可回退，不算回退，单列「旧包无格」，
报告和 gate.json（`n_base_empty`／`base_empty`）逐列列出，照样进 `切分未定.tsv`（回退栏标「旧包无格」）。两份 seg check 缺 `格几何.tsv`、或旧包这页整页没有记录（新页）时不适用，照旧算回退。
各书统一生效，不用逐列写清单；是否真切对由 premain 绝对检查和看图兜底。

看图放行（2026-12-21，全上古文 011:110:1：旧包整列无格，新包切出 38 格被标 cv丢笔，1× 看图无真错，闸却只能挡）：
`--allow 放行.tsv`（与 `guji seg premain --allow` **同一份清单**：`册<TAB>页<TAB>列[<TAB>原因]`）。**回退**列若在清单里（册、页、列都写死；
页或列写 `*` 的行闸不认——通配会把整页整册的真回退一并放过，只给 premain 用）→ 不算回退，单列「看图放行」逐列列出（含原因），gate.json 记 `n_allowed`／`allowed`，
**照样进 `切分未定.tsv`（回退列标「看图放行」）**，不当作已修好；页级错不动。清单只该写 ≥1× 原图带邻格看过、确认没切坏的列（见 SGW 经验「回退真假判须原图1x带邻格」）。

比的是列（册:页:列），不比格号；两份 seg check 要用同样的页范围和检查开关跑，否则差异里会混进开关差。
"""
from __future__ import annotations

import collections
import csv
import fnmatch
import json
import time
from pathlib import Path

STRUCT_ACTS = ("钉子未生效", "格号不符", "版式不符", "cv丢笔", "需钉子")
#: 两包同一列格框、收墨字框各边挪动 ≤ 这么多格高算「格几何没变」。R020 143 列量（整页坐标）：真回退 32 列最小挪 0.178 格高；
#: QTW 看图「切分没变」73 列：0 挪 45 列，≤0.05 共 53 列，≤0.1 共 57 列。取 0.05：低于 seg check 劈字检查的最小挪动 CUT_MOVE 0.07，
#: 挪线修劈字的列不会被当成「没变」。史記 42 册 k10→k11 量过：动过的 69 列都挪 >0.3 格高；殿本 vol12 cv0.6.29→0.7.17 1,368 列全同。
GEO_SAME_TOL = 0.05
#: 旧包同页带对位串错的列 ≥ 这么多，算旧包这页被页级降级（seg check 同页 ≥3 列 pair 降成提示）
PAIR_PAGE_DOWN = 3
PAIR_ACTS = ("对位串错·整页", "对位串错·无逐列参校")
LEDGER_COLS = ("根因号", "书", "层", "根因", "涉及", "状态", "归谁", "来源", "更新")


def _norm_book(b: str) -> str:
    b = str(b).strip()
    return b[3:] if b.startswith("vol") else b


def _key(col: str) -> tuple[str, int, int]:
    b, p, c = col.rsplit(":", 2)
    return _norm_book(b), int(p), int(c)


def read_check(d: Path) -> dict[tuple[str, int, int], dict]:
    """一份 seg check 输出目录（或直接给 列清单.tsv）→ {(册,页,列): 行}。"""
    d = Path(d)
    f = d / "列清单.tsv" if d.is_dir() else d
    if not f.exists():
        raise SystemExit(f"❌ 找不到 {f}：先对这个包跑 guji seg check --out <目录>")
    with open(f, encoding="utf-8") as fh:
        return {_key(r["列"]): r for r in csv.DictReader(fh, delimiter="\t")}


def read_ledger(path: Path | None, book: str = "") -> list[dict]:
    """根因台账 TSV，只留 `书` 等于 book（或写 `*`、空）的行——各书册号会撞（殿本 vol01 与史記 01）。`涉及` 一格里用空格分隔多个模式：`42:114:2`、`37:164`（整页）、`vol28:*:*`、`*:*:*`（整书配合 `书`）。"""
    if not path:
        return []
    with open(path, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh, delimiter="\t"))
    miss = [c for c in ("根因号", "涉及", "状态") if rows and c not in rows[0]]
    if miss:
        raise SystemExit(f"❌ 台账 {path} 缺列 {miss}（列见 seg_gate.LEDGER_COLS）")
    if book:
        rows = [r for r in rows if str(r.get("书", "")).strip() in (book, "*", "")]
    return rows


def read_geometry(d: Path) -> dict[tuple[str, int, int], str]:
    """seg check 输出目录（或其 列清单.tsv）旁的 `格几何.tsv` → {(册,页,列): 格几何串}；老 seg check 没出这张表返回空。"""
    d = Path(d)
    f = (d if d.is_dir() else d.parent) / "格几何.tsv"
    if not f.exists():
        return {}
    with open(f, encoding="utf-8") as fh:
        return {_key(r["列"]): r["格几何"] for r in csv.DictReader(fh, delimiter="\t")}


def _parse(part_str: str) -> dict[str, tuple[int, ...]]:
    out = {}
    for part in filter(None, part_str.split(";")):
        k, v = part.split(":")
        out[k] = tuple(int(t) for t in v.split(","))
    return out


def geometry_same(a: str | None, b: str | None, tol: float = GEO_SAME_TOL) -> bool:
    """两份格几何串（`seg_check.col_geometry`：`格框#字框`）：格号（含夹注 a/b）集合一样、格框和收墨字框各边挪动
    都 ≤ tol × 格高中位数。缺一份算不同。"""
    if not a or not b:
        return False
    (ra, _, ba), (rb, _, bb) = a.partition("#"), b.partition("#")
    sa, sb, xa, xb = _parse(ra), _parse(rb), _parse(ba), _parse(bb)
    if not sa or set(sa) != set(sb) or set(xa) != set(xb):
        return False
    hs = sorted(v[-1] - v[-3] for v in sa.values())
    lim = tol * (hs[len(hs) // 2] or 1)
    return all(abs(u - v) <= lim for d1, d2 in ((sa, sb), (xa, xb)) for k in d1 for u, v in zip(d1[k], d2[k]))


def ledger_hit(ledger: list[dict], key: tuple[str, int, int]) -> str:
    """这一列挂在台账哪条根因上（状态为「已结」的不算），没有就空串。"""
    b, p, c = key
    me = f"{b}:{p}:{c}"
    for r in ledger:
        if str(r.get("状态", "")).strip() == "已结":
            continue
        for pat in str(r.get("涉及", "")).split():
            parts = pat.split(":")
            if len(parts) == 2:
                parts.append("*")
            if len(parts) != 3:
                continue
            parts[0] = _norm_book(parts[0]) if parts[0] != "*" else "*"
            if fnmatch.fnmatchcase(me, ":".join(parts)):
                return str(r["根因号"])
    return ""


def _has_pair(r: dict) -> bool:
    """这一列（任何处置）带对位串错旗：处置是对位串错提示，或例格里写了「对位串错」。"""
    return r.get("处置") in PAIR_ACTS or "对位串错" in str(r.get("例格", ""))


def _pair_only(r: dict) -> bool:
    """新包结构列只因对位串错：各项里有 ALIGN，且结构分＝3×ALIGN（没有别的结构旗）。读不出各项就不算。"""
    try:
        n = int(json.loads(r.get("各项") or "{}").get("ALIGN", 0))
        return n > 0 and int(float(r.get("结构分", -1))) == n * 3
    except (ValueError, TypeError, AttributeError):
        return False


def pair_known(k: tuple[str, int, int], new_row: dict, base: dict) -> str:
    """新包结构列 k 是不是「对位串错回退但旧包已降级」：返回原因（「旧包本列已是 pair」「旧包同页降级」），不是就空串。"""
    if not _pair_only(new_row):
        return ""
    old = base.get(k)
    if old is not None and _has_pair(old):
        return "旧包本列已是 pair"
    if sum(1 for (b, p, _), r in base.items() if (b, p) == k[:2] and _has_pair(r)) >= PAIR_PAGE_DOWN:
        return "旧包同页降级"
    return ""


def _struct(rows: dict) -> dict:
    return {k: r for k, r in rows.items() if r.get("处置") in STRUCT_ACTS}


def _bad_pages(rows: dict, struct: dict, page_cols: int) -> set[tuple[str, int]]:
    seen = collections.Counter((b, p) for b, p, _ in rows)
    bad = collections.Counter((b, p) for b, p, _ in struct)
    return {k for k, n in bad.items() if n >= page_cols and n * 2 > seen[k]}


def gate(new: dict, base: dict, ledger: list[dict], page_cols: int = 4,
         new_geo: dict | None = None, base_geo: dict | None = None,
         nonbody: set[tuple[str, int]] | None = None, resourced: set[tuple[str, int]] | None = None,
         allow: dict[tuple[str, int, int], str] | None = None) -> dict:
    """`allow`：{(册, 页, 列): 原因} 看图放行清单（`read_allow`）——回退列在里面就不算回退，单列 `allowed`。
    `nonbody`：{(册, 页)} 非正文页（册配置 page_kinds 声明的 roster／table／cover）——上面的结构列不挡，单列 `nonbody`。
    `resourced`：{(册, 页)} 换图页（候选包原图与对照包不同，无可比基线）——结构列不算回退，单列 `resourced`；页级错照算。"""
    ns, bs = _struct(new), _struct(base)
    new_geo, base_geo = new_geo or {}, base_geo or {}
    nb = {(_norm_book(b), int(p)) for b, p in (nonbody or ())}
    rs = {(_norm_book(b), int(p)) for b, p in (resourced or ())} - nb
    on_nb = sorted(k for k in ns if k[:2] in nb)
    on_rs = sorted(k for k in ns if k[:2] in rs)
    cand = sorted(k for k in ns if k not in bs and k[:2] not in nb and k[:2] not in rs)
    pair_why = {k: w for k in cand if (w := pair_known(k, ns[k], base))}
    geo_same = [k for k in cand if k not in pair_why and geometry_same(new_geo.get(k), base_geo.get(k))]
    base_pages = {k[:2] for k in base_geo}
    base_empty = [k for k in cand if k not in pair_why and k not in set(geo_same) and k not in base_geo and k[:2] in base_pages]
    reg_all = [k for k in cand if k not in pair_why and k not in set(geo_same) and k not in set(base_empty)]
    allowed = {k: allow[k] for k in reg_all if k in (allow or {})}
    regress = [k for k in reg_all if k not in allowed]
    new_bad_pages = {k for k in _bad_pages(new, ns, page_cols) - _bad_pages(base, bs, page_cols) if k not in nb}
    known = sorted(k for k in ns if k in bs)
    fixed = sorted(k for k in bs if k not in ns)
    hit = {k: ledger_hit(ledger, k) for k in ns}
    unreg = [k for k in known if not hit[k]]
    return {"regress": regress, "geo_same": geo_same, "bad_pages": sorted(new_bad_pages), "known": known, "fixed": fixed,
            "unregistered": unreg, "ledger": hit, "struct": ns, "nonbody": on_nb, "resourced": on_rs,
            "pair_known": pair_why, "allowed": allowed, "base_empty": base_empty, "blocked": bool(regress or new_bad_pages)}


def read_allow(path: Path | None) -> tuple[dict[tuple[str, int, int], str], int]:
    """放行清单 TSV（同 `seg_premain.load_allow`：`册<TAB>页<TAB>列[<TAB>原因]`，`#` 开头为注释）→ ({(册,页,列): 原因}, 被忽略的通配行数)。
    闸只认册、页、列都写死的行；页或列写 `*` 的行忽略（计数，报告里明说）。"""
    out: dict[tuple[str, int, int], str] = {}
    skipped = 0
    if not path:
        return out, skipped
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        p = ln.split("\t")
        if ln.startswith("#") or len(p) < 3 or not p[0].strip():
            continue
        if "*" in (p[1].strip(), p[2].strip()):
            skipped += 1
            continue
        try:
            out[(_norm_book(p[0]), int(p[1]), int(p[2]))] = (p[3].strip() if len(p) > 3 else "")
        except ValueError:                  # 表头等非数据行
            continue
    return out, skipped


def _fmt(k) -> str:
    return ":".join(map(str, k))


def read_nonbody(yaml_paths: list[Path] | None) -> set[tuple[str, int]]:
    """册 yaml（文件名＝册号，如 books/10.yaml）→ {(册, 页)} 非正文页（`pending_stats.nonbody_of_yaml`：roster／table／cover）。"""
    from .pending_stats import nonbody_of_yaml
    out: set[tuple[str, int]] = set()
    for f in yaml_paths or ():
        f = Path(f)
        out |= {(_norm_book(f.stem), int(p)) for p in nonbody_of_yaml(f.read_text(encoding="utf-8"))}
    return out


def parse_resourced(items: list[str] | None) -> set[tuple[str, int]]:
    """`["21:56", "21:57-58"]`（也可逗号连写）→ {(册, 页)}。"""
    out: set[tuple[str, int]] = set()
    for it in items or ():
        for part in filter(None, (x.strip() for x in str(it).split(","))):
            b, _, ps = part.rpartition(":")
            if not b:
                raise SystemExit(f"❌ --resourced 要写 册:页 或 册:起-止，给了 {part!r}")
            a, _, z = ps.partition("-")
            out |= {(_norm_book(b), p) for p in range(int(a), int(z or a) + 1)}
    return out


def run(new_dir: Path, base_dir: Path, out: Path, *, ledger_path: Path | None = None, page_cols: int = 4,
        new_label: str = "", base_label: str = "", book: str = "",
        nonbody: set[tuple[str, int]] | None = None, resourced: set[tuple[str, int]] | None = None,
        allow_path: Path | None = None) -> tuple[str, int]:
    new, base = read_check(new_dir), read_check(base_dir)
    allow, allow_skipped = read_allow(allow_path)
    if ledger_path and not book:
        raise SystemExit("❌ 给了 --ledger 就要给 --book（台账里的书名，如 殿本／史記／全唐文），各书册号会撞")
    ledger = read_ledger(ledger_path, book)
    new_geo, base_geo = read_geometry(new_dir), read_geometry(base_dir)
    g = gate(new, base, ledger, page_cols, new_geo, base_geo, nonbody, resourced, allow)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "切分未定.tsv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["册", "页", "列", "处置", "回退", "根因号", "例格"])
        reg, same, onb, ors = set(g["regress"]), set(g["geo_same"]), set(g["nonbody"]), set(g["resourced"])
        alw, bem = g["allowed"], set(g["base_empty"])
        pk = g["pair_known"]
        for k in sorted(g["struct"]):
            r = g["struct"][k]
            w.writerow([k[0], k[1], k[2], r.get("处置", ""),
                        "是" if k in reg else "几何没变" if k in same else "看图放行" if k in alw else "旧包无格" if k in bem else "旧包已降级" if k in pk else "非正文" if k in onb else "换图" if k in ors else "",
                        g["ledger"].get(k, ""), r.get("例格", "")[:200]])
    meta = {"new": str(new_dir), "base": str(base_dir), "new_label": new_label, "base_label": base_label,
            "ledger": str(ledger_path or ""), "book": book, "page_cols": page_cols, "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "blocked": g["blocked"], "n_regress": len(g["regress"]), "n_geo_same": len(g["geo_same"]),
            "n_pair_known": len(g["pair_known"]), "pair_known": {_fmt(k): w for k, w in sorted(g["pair_known"].items())},
            "geometry": bool(new_geo and base_geo), "n_bad_pages": len(g["bad_pages"]),
            "n_known": len(g["known"]), "n_fixed": len(g["fixed"]), "n_unregistered": len(g["unregistered"]),
            "n_nonbody": len(g["nonbody"]), "nonbody_pages": sorted({f"{b}:{p}" for b, p, _ in g["nonbody"]}),
            "n_resourced": len(g["resourced"]),
            "n_base_empty": len(g["base_empty"]), "base_empty": [_fmt(k) for k in g["base_empty"]],
            "n_allowed": len(g["allowed"]), "allowed": {_fmt(k): w for k, w in sorted(g["allowed"].items())},
            "allow_file": str(allow_path or ""), "allow_wildcard_ignored": allow_skipped,
            "resourced_pages": sorted(f"{b}:{p}" for b, p in {(_norm_book(b), int(p)) for b, p in (resourced or ())}),
            "ledger_used": bool(ledger_path)}
    (out / "gate.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    by_root = collections.Counter(v or "（未登记）" for k, v in g["ledger"].items())
    lines = [f"# 切分不回退闸：{new_label or new_dir} 对 {base_label or base_dir}", "",
             f"- 结论：**{'不能标 main' if g['blocked'] else '可以标 main'}**"
             f"（回退 {len(g['regress'])} 列、新页级错 {len(g['bad_pages'])} 页）",
             f"- 格几何没变、不算回退 {len(g['geo_same'])} 列" + ("" if new_geo and base_geo else
                                                              "（有一份 seg check 没出 格几何.tsv，没比几何：两份都用新版 seg check 重出）"),
             f"- 旧包无格（旧包这列没有格、新包切出，无可回退，不挡）{len(g['base_empty'])} 列",
             f"- 对位串错回退但旧包已降级（已知，不挡）{len(g['pair_known'])} 列：本列旧包已是 pair "
             f"{sum(1 for w in g['pair_known'].values() if w == '旧包本列已是 pair')}、旧包同页降级 "
             f"{sum(1 for w in g['pair_known'].values() if w == '旧包同页降级')}",
             f"- 已知未清（旧包就有）{len(g['known'])} 列，" + (f"其中未挂台账 {len(g['unregistered'])} 列" if ledger_path else
                 "没带台账、没比根因（要比加 --ledger <台账> --book <书名>；台账只影响登记，不影响挡不挡）")
             + f"；本包修好 {len(g['fixed'])} 列",
             "- 剩下结构列按根因：" + ("，".join(f"{k} {v}" for k, v in by_root.most_common()) or "无"),
             f"- 切分未定清单 `切分未定.tsv`（{len(g['struct'])} 列）：下游跳过这些列或先当待审", "",
             "## 回退（新包冒出来的结构列，挡）", ""]
    lines += [f"- {_fmt(k)} {new[k]['处置']}：{new[k].get('例格', '')[:120]}" for k in g["regress"]] or ["- 无"]
    if any("钉子未生效" in str(new[k].get("处置", "")) for k in g["regress"]):
        lines += ["", "（回退里有「钉子未生效」：钉子比候选包新。多半是候选包早于 main、或钉子后没从 row_segment 重跑，"
                      "先按钉子重跑出新包再比，不算算法回退。）"]
    lines += ["", "## 格几何没变（新冒出的结构列，但格子与旧包一样：对位／放行／参校本变了，不挡）", ""]
    lines += [f"- {_fmt(k)} {new[k]['处置']}" for k in g["geo_same"][:200]] or ["- 无"]
    lines += ["", "## 旧包无格（旧包同页查过、这一列一格也没有，新包切出来了；没有可回退的，不挡；是否真切对看 premain 与看图）", ""]
    lines += [f"- {_fmt(k)} {new[k]['处置']}：{new[k].get('例格', '')[:80]}" for k in g["base_empty"]] or ["- 无"]
    lines += ["", f"## 已知（旧包同页降级）：对位串错回退，旧包本列已是 pair 或同页 ≥{PAIR_PAGE_DOWN} 列被降成提示，不挡", ""]
    lines += [f"- {_fmt(k)} {w}：{new[k].get('例格', '')[:80]}" for k, w in sorted(g["pair_known"].items())] or ["- 无"]
    if allow_path:
        lines += ["", "## 看图放行（`--allow` 清单里写明的回退列，已有人 ≥1× 看过；不算回退，仍在切分未定清单里）", ""]
        lines += [f"- {_fmt(k)} {new[k]['处置']}｜{w or '（没写原因）'}" for k, w in sorted(g["allowed"].items())] or ["- 无（清单里没有命中回退列的行）"]
        if allow_skipped:
            lines += [f"- 注：清单里页或列写 `*` 的 {allow_skipped} 行不认（通配只给 premain 用）"]
    lines += ["", f"## 新页级错（一页 ≥{page_cols} 列且过半是结构列，挡）", ""]
    lines += [f"- {_fmt(k)}" for k in g["bad_pages"]] or ["- 无"]
    if g["nonbody"]:
        lines += ["", "## 非正文页（册配置 page_kinds 声明 roster／table／cover，不挡）", ""]
        lines += [f"- {_fmt(k)} {new[k]['处置']}" for k in g["nonbody"][:200]]
    if resourced:
        lines += ["", "## 换图页（候选包原图与对照包不同、无可比基线；结构列不算回退，页级错照挡）", "",
                  "- 换图页：" + "，".join(f"{b}:{p}" for b, p in sorted({(_norm_book(b), int(p)) for b, p in resourced}))]
        lines += [f"- {_fmt(k)} {new[k]['处置']}" for k in g["resourced"][:200]]
    lines += ["", "## 已知未清、未挂台账（不挡，请登记根因或钉住）", ""]
    lines += [f"- {_fmt(k)} {new[k]['处置']}" for k in g["unregistered"][:200]] or ["- 无"]
    text = "\n".join(lines) + "\n"
    (out / "gate.md").write_text(text, encoding="utf-8")
    return text, (3 if g["blocked"] else 0)

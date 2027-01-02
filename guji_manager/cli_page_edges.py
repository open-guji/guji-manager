# -*- coding: utf-8 -*-
"""guji start page-edges：页首末列字级比对，找折口并字／整行偏移／整页错位候选（GM1 12-06，T2）。

只读。逐页取识别串（产物包 seed_admit／char_decide）的首列、末列，对整理本该半叶全文的开头、结尾做字级匹配：
差＝未配的识别字＋整理本这头多出的字。分类（据切分线 12-06 对 061–120 看图抽 30 页：全是真错）：
  整页错位：首末列都差 ≥ big（缺省 5）；
  整行偏移：首列差 ≥ big 且整理本 ±40 行内找到非 0 偏移（差一整列，相邻页成对）；
  折口(短列)：一头差 ≥ big、另一头 ≤ 2（篇题／撰者短列跨页）；
  待看：一头 ≥ big、另一头 3–4；
  折口候选：差 1–4 且只在一头多／少 1–3 字；
  差1(疑列尾漏识)：总差恰为 1 的上述形状，多半是识别漏一字，不算折口。
首列取真正第一列（撰者名等 1–2 字短列也算；12-06 切分线查出跳过短列会把「尹暢｜暢開元朝進士」假报成折口）。
首／末列含双行小注的页照常比：小注一段按「先右行 a、后左行 b」排序，与整理本 `<a|b>` 一致（12-06 前整页跳过，汉书、史記覆盖只有三成到一半）。修法一律挪半叶头、不改字，每页挪多少看图定。
数据：产物 `guji products pack fetch <册> --steps char_decide --to <根>`（旧册包里是 seed_admit，同样认）；
整理本、page_pins.jsonl、books/ 取自中心库只读副本（wiki/新书启动/整理本与页钉位「别整库拉图」）。
退出码：0 无候选；1 有候选。
"""
from __future__ import annotations

import collections
import difflib
import json
import os
import re
import sys
from pathlib import Path

from .products_io import decide_pages

CJK = re.compile(r'[^㐀-鿿\U00020000-\U0003ffff]')
cl = lambda s: CJK.sub('', s)

LINES = {}   # 整理本文件 -> 全部清洗后的行（找偏移用）
START = {}   # 整理本文件 -> {head: 首行在 LINES 的下标}

def load_grid(path):
    blocks, cur = {}, None
    lines, start = [], {}
    for l in open(path, encoding='utf-8'):
        l = l.rstrip('\n')
        if l.startswith('#@ '):
            # 页钉的 head 有两种写法：只写首个词（全唐文 QTW_…），或整行（汉书「0249-0005 249-1b h0」）；两种键都登记
            full = l[3:].strip(); cur = full
            blocks[full] = []; start[full] = len(lines)
            first = full.split()[0]
            if first != full:
                blocks.setdefault(first, blocks[full]); start.setdefault(first, len(lines))
        elif cur is not None and l.strip():
            c = cl(l); blocks[cur].append(c); lines.append(c)
    LINES[path] = lines; START[path] = start
    return blocks

def find_shift(path, head, rec, W=40):
    """识别串首列前 8 字（中段取，避开首字噪声）在整理本 ±W 行里的行偏移：最近的一处；找不到返回 None。"""
    key = rec[1:9] if len(rec) >= 9 else rec[:8]
    if len(key) < 6: return None
    L = START[path][head]; ls = LINES[path]
    for d in sorted(range(-W, W + 1), key=abs):
        if 0 <= L + d < len(ls) and key in ls[L + d]: return d
    return None

def reading_order(chars):
    """一列的字按阅读序：正文按 slot；双行小注一段（连续的带 sub 的格）先右行 a 后左行 b，与整理本 `<a|b>` 的写法一致。
    只按 slot 排会把 a／b 交错成「右左右左」，和整理本对不上（旧版因此整页不比小注页）。"""
    cs = sorted(chars, key=lambda x: int(x['slot']))
    out, run = [], []
    def flush():
        out.extend(sorted(run, key=lambda x: (x.get('sub') != 'a', int(x['slot']))))   # sorted 稳定：a 在前，各自保持 slot 序
        run.clear()
    for x in cs:
        if x.get('sub'):
            run.append(x)
        else:
            flush(); out.append(x)
    flush()
    return out


def cols_of(seed, table=frozenset()):
    """每列 (字串, 是否含小注字, 是否表格列)。小注列的字序（左右双行）与整理本行序对不上，只记不比。
    表格列＝册 yaml `page_kinds.table_cols` 点名的列号，或产物里本列因「table_column」被拒（不切、没字）。"""
    out = []
    for i, c in enumerate(seed['columns'], 1):
        cs = reading_order(c['chars'])
        is_table = int(c.get('col') or i) in table or 'table_col' in str(c.get('error') or '')
        out.append((cl(''.join(x['char'] for x in cs if x['char'])), any(x.get('sub') for x in cs), is_table))
    return out


def table_cols_of(yaml_text):
    """册 yaml 的表格列（page_layout 列级 col_kind: table，或旧写法 page_kinds.table_cols）→ {页: {列号}}；列写法 5、"6-8" 都认。"""
    import yaml
    from .page_kinds_of import kinds_of
    try:
        tc = kinds_of(yaml.safe_load(yaml_text) or {}).get("table_cols") or {}
    except yaml.YAMLError:
        return {}
    out = {}
    for pg, cols in tc.items():
        ss = set()
        for c in (cols if isinstance(cols, list) else [cols]):
            m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+))?\s*", str(c))
            if m:
                ss.update(range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1))
        out[int(pg)] = ss
    return out


def edge(rec, ref_text, end, pad=6):
    """识别串这一列 rec 对整理本半叶全文 ref_text 的起端(head)／末端(tail)。
    取 ref 这一头长 len(rec)+pad 的窗口，SequenceMatcher 求匹配块。返回 (差, rec头/尾未配字数, ref头/尾多出字数, 内部未配字数)。
    差 = 未配 rec 字数 + ref 这头多出的字数。"""
    if not rec or not ref_text: return None
    w = ref_text[:len(rec) + pad] if end == 'head' else ref_text[-(len(rec) + pad):]
    sm = difflib.SequenceMatcher(None, rec, w, autojunk=False)
    bl = [t for t in sm.get_matching_blocks() if t.size]
    if not bl: return len(rec), len(rec), 0, 0
    matched = sum(t.size for t in bl)
    if end == 'head':
        lead_rec, lead_ref = bl[0].a, bl[0].b            # 起端：rec 多 / ref 多
    else:
        lead_rec, lead_ref = len(rec) - (bl[-1].a + bl[-1].size), len(w) - (bl[-1].b + bl[-1].size)
    # ref 窗口比 rec 长 pad 字：起端 ref 多出的 lead_ref 才算；末端同理（pad 部分在另一端，不计）
    internal = max(0, len(rec) - matched - lead_rec)
    return lead_rec + lead_ref + internal, lead_rec, lead_ref, internal



def shifted_leaf(path, head, leaf, k, first=0):
    """钉位 `row_offset=k`：半叶 `head` 的行区间整体挪 k 行（可跨邻半叶，空行不算行）；k=0 或挪出范围＝原样。
    `first`：页上第一个有字列的列序（0 起，前面是空列）：第 c 列对半叶头后第 c−1+k 行，所以窗口从 k+first 行起。"""
    if not (k or first) or path not in LINES or head not in START.get(path, {}):
        return leaf
    a = START[path][head] + k + first
    ls = LINES[path]
    out = ls[max(0, a):max(0, a + len(leaf))]
    return out or leaf


def _default_grid(data):
    """册 yaml 没写 references 时：先读数据目录的 config/book_defaults.yaml（汉书等把 references 放在书默认里），再退到 corpus 下唯一的 .txt，最后才是全唐文的老名。"""
    bd = Path(data).parent / "config" / "book_defaults.yaml"
    if bd.exists():
        m = re.search(r"references:\s*\n\s*-\s*file:\s*(\S+)", bd.read_text(encoding="utf-8"))
        if m:
            return m.group(1)
    txt = sorted(Path(data).glob("*.txt"))
    if len(txt) == 1:
        return txt[0].name
    return "qtw_kanripo_grid.txt"


def _pins_of(pins, v):
    """册号按数值认（001 与 1、01 同一册），判法用 cv 的 same_number（core.volume_alias），不自写补零；同一拼写 same_number 返回 False，故先比 ==。"""
    from ._cv import same_number
    return [x for k, lst in pins.items() if k == v or same_number(k, v) for x in lst]


def scan(prod, data, books, vols=None, big=5):
    """返回 (候选行列表, 分册统计)。候选行：(册, 页, head, 首差, 末差, 类别, 识别首列, 整理本首窗, 识别末列, 整理本末窗)。"""
    pins = collections.defaultdict(list)
    for l in open(f"{data}/page_pins.jsonl", encoding="utf-8"):
        d = json.loads(l)
        off = d.get("row_offset", 0)         # 页钉位可选整数 row_offset（cv 12-17）：第 c 列对半叶头后第 c−1+offset 行
        pins[str(d["book"])].append((int(d["page"]), d["head"], off if isinstance(off, int) and not isinstance(off, bool) else 0))
    vols = vols or sorted(v for v in os.listdir(prod) if os.path.isdir(f"{prod}/{v}"))
    grids, rows, stat = {}, [], {}
    for v in vols:
        yp = f"{books}/{v}.yaml"
        if not os.path.exists(yp):
            continue
        ytext = open(yp, encoding="utf-8").read()
        tcols = table_cols_of(ytext)
        m = re.search(r"references:\s*\n\s*-\s*file:\s*(\S+)", ytext)
        gf = m.group(1) if m else _default_grid(data)
        gpath = f"{data}/{gf}"
        if gpath not in grids:
            grids[gpath] = load_grid(gpath)
        G = grids[gpath]
        n = nbig = nfold = nmiss = nskip = nnote = 0
        pages_of = {f.name: f for f in decide_pages(prod, v)}   # 新旧目录并存按页并认
        for page, head, roff in sorted(_pins_of(pins, v)):
            if head not in G or not G[head] or head.startswith("QTW_TOC"):
                nskip += 1
                continue
            fp = pages_of.get(f"p{page:04d}.json")
            if fp is None:
                nmiss += 1
                continue
            dd = json.load(open(fp, encoding="utf-8"))
            raw = cols_of(dd.get("seed_admit") or dd["char_decide"], tcols.get(page, frozenset()))
            if raw and (raw[0][2] or raw[-1][2]):   # 首／末列是表格列（不切、没字）：整理本首末行对不上，不比
                nskip += 1
                continue
            cols = [c for c in raw if len(c[0]) >= 1]
            if len(cols) < 2:
                nskip += 1
                continue
            if cols[0][1] or cols[-1][1]:
                nnote += 1   # 含小注列：按「先右行后左行」排序后照常比，只计数
            cols = [c[0] for c in cols]
            n += 1
            # row_offset≠0：整理本这半叶的行区间整体挪 roff 行；窗口长按页上有字的列数（空列不占参照行，
            # 汉书23 p5 页上 7 列有字＋1 空列，整理本该半叶 8 行，挪 1 行后不能把下一半叶首行也圈进末窗）
            first = next((i for i, c in enumerate(raw) if len(c[0]) >= 1), 0)
            hl = shifted_leaf(gpath, head, G[head][:len(cols)] if roff else G[head], roff, first if roff else 0)
            ref = "".join(hl)
            r1, r2 = cols[0], cols[-1]
            e1, e2 = edge(r1, ref, "head"), edge(r2, ref, "tail")
            # 识别串的首／末列恰好等于整理本该半叶的首／末整行：这一列本来就是短列（如考證末行「十家」），不是折口。
            # （只看窗口会把整理本前一行的字也算成「多出」，史記 24 册 p162 假报末差 6）
            if e1 is not None and len(r1) >= 2 and r1 == hl[0]:
                e1 = (0, 0, 0, 0)
            if e2 is not None and len(r2) >= 2 and r2 == hl[-1]:
                e2 = (0, 0, 0, 0)
            if e1 is None or e2 is None:
                n -= 1
                nskip += 1
                continue
            d1, d2 = e1[0], e2[0]
            cat = ""
            if max(d1, d2) >= big:
                sh = find_shift(gpath, head, r1)
                if min(d1, d2) >= big:
                    base = "整页错位"
                elif sh is not None and sh != 0 and d1 >= big:
                    base = "整行偏移"
                elif min(d1, d2) <= 2:
                    base = "折口(短列)"
                else:
                    base = "待看(一头≥5另一头3-4)"
                # 偏N行＝首个有字列对应整理本半叶头后第 N 行；页首有空列（首个有字列的列序 first>0）时要填的
                # row_offset ＝ N − first（第 c 列对半叶头后第 c−1+row_offset 行，空列也占一行）
                first = next((i for i, c in enumerate(raw) if len(c[0]) >= 1), 0)
                cat = base + ("" if sh is None else f":偏{sh}行" + (f"(首列空，row_offset={sh - first})" if first else ""))
                nbig += 1
            else:
                def kind(e):
                    d, lr, lf, it = e
                    if d and it <= 1 and ((lr > 0) != (lf > 0)) and max(lr, lf) <= 3:
                        return "rec多" if lr else "ref多"
                    return ""
                k1, k2 = kind(e1), kind(e2)
                if d1 + d2 == 1 and (k1 or k2):   # 总差 1 且形状是一头多／少 1 字：多半是列尾漏识一字，不算折口
                    k1 = k2 = ''
                    cat = '差1(疑列尾漏识)'; nfold += 1
                if cat:
                    pass
                elif (k1 and d2 <= 1) or (k2 and d1 <= 1):
                    cat = "折口候选:" + (f"首{k1}" if k1 else "") + (f"末{k2}" if k2 else "")
                    nfold += 1
            if cat:
                rows.append((v, page, head, d1, d2, cat, r1, ref[:len(r1) + 6], r2, ref[-(len(r2) + 6):]))
        stat[v] = dict(scanned=n, big=nbig, fold=nfold, no_product=nmiss, skipped=nskip, note_cols=nnote)
    return rows, stat


COVERAGE_MIN = 0.9   # 扫到的页占钉过页的比例低于它，报「覆盖不足」


def coverage(s: dict) -> float:
    """扫到的页 ÷（扫到＋无产物＋跳过）；一页都没有记 0。"""
    tot = s["scanned"] + s["no_product"] + s["skipped"]
    return s["scanned"] / tot if tot else 0.0


def cmd_page_edges(args) -> int:
    rows, stat = scan(args.prod, args.data, args.books, args.vols or None, args.big)
    w = open(args.out, "w", encoding="utf-8") if args.out else sys.stdout
    print("册\t页\thead\t首差\t末差\t类别\t识别首列\t整理本首窗\t识别末列\t整理本末窗", file=w)
    for r in rows:
        print(*r, sep="\t", file=w)
    if args.out:
        w.close()
    cnt = collections.Counter(r[5].split(":")[0] for r in rows)
    print(f"扫 {sum(s['scanned'] for s in stat.values())} 页，候选 {len(rows)}：" + "，".join(f"{k} {v}" for k, v in sorted(cnt.items())), file=sys.stderr)
    for v, s in stat.items():
        cov = coverage(s)
        low = "  ⚠ 覆盖不足（<%d%%）：0 候选不等于全对，不得写「无错位」" % round(COVERAGE_MIN * 100) if cov < COVERAGE_MIN else ""
        if s["big"] or s["fold"] or low:
            print(f"  {v}: 扫{s['scanned']}/{s['scanned'] + s['no_product'] + s['skipped']}（覆盖 {cov:.0%}） 大{s['big']} 折口{s['fold']} 无产物{s['no_product']} 跳过{s['skipped']} 含小注列{s['note_cols']}（已比）{low}", file=sys.stderr)
    return 1 if rows else 0


def add_parser(sub) -> None:
    p = sub.add_parser("page-edges", help="[v2] 页首末列字级比对：折口并字／整行偏移／整页错位候选（只读）")
    p.add_argument("--prod", required=True, help="产物根（<根>/<册>/seed_admit|char_decide/pNNNN.json）")
    p.add_argument("--data", required=True, help="中心库副本的 corpus 目录（page_pins.jsonl、整理本）")
    p.add_argument("--books", required=True, help="中心库副本的 books 目录（册 yaml，读 references[0].file）")
    p.add_argument("--vols", nargs="*", help="只扫这些册（缺省产物根下全部）")
    p.add_argument("--big", type=int, default=5, help="整页级差异的字数阈值，缺省 5")
    p.add_argument("--out", default=None, help="候选 TSV 输出路径，缺省打到标准输出")


def _cmd(args) -> None:
    sys.exit(cmd_page_edges(args))


COMMANDS = {"page-edges": (add_parser, _cmd)}

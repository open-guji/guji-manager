"""书文缺整列检查·参校本口径 E（GM1 写、GM2 审口径；12-23；先只报警，不拦截）。

与同目录两套并列的口径合成一套「缺列检查」：
  A–D  pack_vs_booktext：包 char_decide 放行格 对 书文（按页）；
  墨带 col_ink_check：页图字墨竖带 对 cord 框；
  E    本模块：书文整册连成字串 对 整书参校本（``<ws>/corpus/*_wyg_daizhige.txt``），参校多出 ≥12 字、书文同处没有的记一处；
  （第五条，书文 cord 图 sha 不等于现页表，在 ai-team domain/GM/GM2/补整列-图sha口径-1223/。）
F    列首小缺口（GUJI-885 第二部分，CV2 12-24）：书文整册对参校本，缺在**某列列首**、参校有 1–3 字、前后各 ≥6 字完全一致的位置记一处
     （殿本 14:87:3:1「俯」、94:3:1:1「聖」这类列首漏字，E 要 ≥12 字抓不到）。与 E 同一次对齐，缺省就算、只告警，不拦发版、不改字。
     误报来源：参校本异文（多出的「一」「先」「舊」等，书文本来没有）；抬头列首 2 格空白本来就该空，「缺」的字若落在抬头空格里要看图。
E 的特点：不需要包、不需要页图，只要书文 char.json 和参校本，整册一次算完；定位只到「前后两格所在页列」（缺在 prev 与 next 之间）。
没有参校本、或锚点 <5 的册报 quality=MISSING（value null，**未查，不能当通过**）。
误报来源（人看图归因，机器只给位置）：参校本异文、书衣／目录／题署页项目口径不出字、缺页、卷次划分不同。
实测（三国志 18 册、后汉书 32 册，GM1 12-23）：真缺比例 三国志 23/24、后汉书 16/20（抽样看图）；金标 22 页（GM2 样本）命中 21。

输出 TVQ：``BOOK.<ws>.<册>.MISSCOL.GAPS`` ／ ``MISSCOL.CHARS``（dry_run，quality GOOD／UNCERTAIN／MISSING）；--detail 写每处位置 json。
用法：
  python -m guji_manager.ops.missing_columns --bt <book-text 根> --data ~/.guji-data/main --out x.jsonl --detail x.json 988g25ri0x:30 988g44mdch:13
"""
from __future__ import annotations

import argparse
import bisect
import datetime
import difflib
import glob
import json
import re
import sys

SRC = "missing_columns@v1"

KEEP = re.compile(r'[\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003ffff\U000f0000-\U000fffff□○]')
MIN_DEFICIT = 12
HEAD_MAX = 3       # F：缺口最多几字
HEAD_CTX = 6       # F：缺口前后各至少连续几字完全一致
CUT_CTX_AFTER = 4  # F 疑漏切：缺口后相同段至少几字（「御定」后面常紧跟异体字，6 太严）
RECUR_MIN_1 = 5    # F：参校多出的是同一个单字（如「本」）时，一册里命中几次就当固定异文（真缺的同一单字一册里最多 1–2 处）
RECUR_MIN = 3      # F：同一条（≥2 字）参校多出字串在一册里命中几次就当固定异文

def load_ref(data, ws, bt=None):
    """参校本全文（只留汉字）。优先 corpus/*_wyg_daizhige.txt；没有就读 book-text 里的 wyg-cd 版本（殿本：<bt>/Book/*/*/*/<ws>/wyg-cd/*.md）。"""
    fs = sorted(glob.glob(f'{data}/{ws}/corpus/*_wyg_daizhige.txt'))
    if not fs and bt:
        fs = sorted(glob.glob(f'{bt}/Book/*/*/*/{ws}/wyg-cd/*.md'))
    if not fs:
        from . import ref_corpus as _RC            # 参校本 txt 多数机器没有：从殆知阁 jsonl 分片现拼（本机有就拼，没有从中心库取）
        return _RC.ref_text(data, ws)
    t = []
    for fp in fs if 'wyg-cd' in fs[0] else fs[:1]:
        for l in open(fp, encoding='utf-8'):
            if not l.startswith('#'): t += KEEP.findall(l)
    return ''.join(t)

def load_book(path):
    d = json.load(open(path, encoding='utf-8')); s = []; where = []
    for p in d['pages']:
        for c in p['columns']:
            for x in c['cells']:
                for k in (x.get('c') or ''):
                    s.append(k); where.append((p['page'], c['col']))
    return ''.join(s), where, d.get('version')

def load_book_meta(path):
    """{(页, 列): lead_blank}：书文列首留空的格数（`lead_blank` 键，抬头／新条目低几格起书的列才有）。没有的列不在表里。"""
    d = json.load(open(path, encoding='utf-8')); out = {}
    for p in d['pages']:
        for c in p['columns']:
            if c.get('lead_blank'): out[(p['page'], c['col'])] = c['lead_blank']
    return out

#: 口径 F 的单点放行表（已看原图核过、书文不改、不再报）：(ws, 册, 页, 列) → 依据。新增一行写清谁在哪天看图核的。
#: manager 里没有现成的「已核、不再报」登记（seg premain 的 --allow 是按次传的 TSV，不随包走），所以放这里，随代码走。
HEAD_ALLOW = {
    ("96mid1ogzk", "24", 51, 1): "找错线 12-24 看原图：该处列首留空、图上没有字，参校多出的「一」是序号／异文（ZM 12-24 22:45Z）",
    # GM2 12-24 逐处看原图：列首没有这个字，参校异文（或在上列尾），书文不改。清单 ai-team domain/GM/GM2/列首缺字看图-1224/30处看图结果.tsv
    ("988g44mdch", "13", 182, 1): "GM2 12-24 看原图：181 页列尾与 182 页列首都没有「道病卒」，参校异文",
    ("988g44mdch", "17", 177, 8): "GM2 12-24 看原图：列首无「百」，参校异文",
    ("988g44mdch", "18", 29, 7): "GM2 12-24 看原图：列首无「範委身」，参校异文",
    ("988g89tszv", "18", 67, 7): "GM2 12-24 看原图：列首无「會」，参校异文",
    ("988g89tszv", "22", 120, 5): "GM2 12-24 看原图：列首无「之」，参校异文",
    ("988g89tszv", "22", 188, 3): "GM2 12-24 看原图：列首无「句」，在上列尾，非列首",
    ("988g89tszv", "22", 189, 6): "GM2 12-24 看原图：列首无「曰重卦」，书文作「於是重易六爻作上古」，参校异文",
}


def head_allow(ws, vol):
    """某册的放行表 {(页, 列): 依据}。册号不补零也认。"""
    v = str(int(vol)) if str(vol).isdigit() else str(vol)
    return {(pg, col): why for (w, b, pg, col), why in HEAD_ALLOW.items() if w == ws and (str(int(b)) if b.isdigit() else b) == v}


def anchors(s, R):
    pos = []
    for i in range(0, len(s) - 10, 40):
        g = s[i:i + 10]
        if '□' in g: continue
        j = R.find(g)
        if j >= 0 and R.find(g, j + 1) < 0: pos.append((i, j))
    return pos

def _align_ops(s, R):
    """书文 s 对参校本 R 整册对齐 → (opcodes 列表 [(t, a1, a2, b1, b2) 绝对下标], 锚点数)；锚点<5 → (None, 锚点数)。E、F 共用。"""
    A = anchors(s, R)
    if len(A) < 5: return None, len(A)
    tails = []; ti = []; prev = [-1] * len(A)
    for k, (i, j) in enumerate(A):
        m = bisect.bisect_left(tails, j)
        if m == len(tails): tails.append(j); ti.append(k)
        else: tails[m] = j; ti[m] = k
        prev[k] = ti[m - 1] if m else -1
    k = ti[-1]; C = []
    while k >= 0: C.append(A[k]); k = prev[k]
    C = C[::-1]
    pts = [(0, max(0, C[0][1] - C[0][0]))] + C + [(len(s), min(len(R), C[-1][1] + len(s) - C[-1][0]))]
    ops = []
    for (i0, j0), (i1, j1) in zip(pts, pts[1:]):
        if i1 <= i0 or j1 < j0 or (j1 - j0) > 20000: continue
        sm = difflib.SequenceMatcher(None, s[i0:i1], R[j0:j1], autojunk=False)
        for t, a1, a2, b1, b2 in sm.get_opcodes():
            ops.append((t, i0 + a1, i0 + a2, j0 + b1, j0 + b2))
    return ops, len(A)


def scan_vol(s, where, R):
    """返回 (gaps, 锚点数)；锚点<5 → None。"""
    ops, na = _align_ops(s, R)
    if ops is None: return None, na
    G = []
    for t, a1, a2, b1, b2 in ops:
        if t == 'equal' and a2 - a1 >= 3: continue
        if G and a1 - G[-1][1] <= 3 and b1 - G[-1][3] <= 3: G[-1] = [G[-1][0], a2, G[-1][2], b2]
        else: G.append([a1, a2, b1, b2])
    gaps = []
    for a1, a2, b1, b2 in G:
        d = (b2 - b1) - (a2 - a1)
        if d >= MIN_DEFICIT and a1 > 0 and a2 < len(s):
            gaps.append(dict(prev=where[a1 - 1], next=where[min(a2, len(s) - 1)], deficit=d, ref=R[b1:b2][:120], before=s[max(0, a1 - 12):a1], after=s[a2:a2 + 12]))
    return gaps, na


def head_gaps(s, where, R):
    """口径 F：缺在列首的 1–`HEAD_MAX` 字（kind="缺字"）；以及列首一格顶了参校 2 字（kind="疑漏切"，如殿本 94:3:8「御定」只切出一格）。
    返回 (gaps, 锚点数)；锚点<5 → (None, n)。
    缺字：对齐里一段纯「参校多出」（insert，1–3 字），前后紧挨的相同段各 ≥`HEAD_CTX` 字，且缺口后第一格是某页某列的第一格
    （where 与前一格不同）。不要求缺口前是上一列末（列首之前可以是抬头空白）。
    疑漏切：同样的前后文条件，但是 replace，书文 1 字对参校 2 字，且书文那 1 字是列首格。"""
    ops, na = _align_ops(s, R)
    if ops is None: return None, na
    out = []
    for n in range(1, len(ops) - 1):
        t, a1, a2, b1, b2 = ops[n]
        if t == 'insert' and 1 <= b2 - b1 <= HEAD_MAX: kind = "缺字"
        elif t == 'replace' and a2 - a1 == 1 and b2 - b1 == 2 and s[a1] not in '□○': kind = "疑漏切"   # □ 是阙文占位，另有「□ 有去向」管
        else: continue
        pe, ne = ops[n - 1], ops[n + 1]
        if pe[0] != 'equal' or ne[0] != 'equal' or pe[2] - pe[1] < HEAD_CTX or ne[2] - ne[1] < (HEAD_CTX if kind == "缺字" else CUT_CTX_AFTER): continue
        if a1 <= 0 or a1 >= len(s) or where[a1] == where[a1 - 1]: continue
        out.append(dict(kind=kind, prev=where[a1 - 1], next=where[a1], ref=R[b1:b2], text=s[a1:a2], before=s[max(0, a1 - 8):a1], after=s[a2:a2 + 8]))
    return out, na


def check_head(s, where, R, meta=None, allow=None):
    """口径 F 的对外函数（GM2 接进收尾检查／标 main 前／换包干跑）。入参：书文整册字串 s、逐字 (页, 列) 的 where（`load_book` 的输出）、
    参校本字串 R（`load_ref`；没有参校本传 None）、meta（`load_book_meta` 的列首留空表，可缺）、allow（`head_allow(ws, 册)`，已看图核过不再报的 {(页, 列): 依据}，可缺）。
    返回 {"checked": 是否已核, "why": 没核的原因, "hits": [...], "suppressed": {原因: 个数}, "anchors": 锚点数}。
    **没有参校本、或锚点不足 5＝checked False（显示「未核」，不能显示 0 命中）**。
    hits 每项 kind（"缺字"｜"疑漏切"，要分开写）、prev／next（页, 列）、ref（参校多出的字）、text（疑漏切：书文那一格的字）、before／after。
    排除（只记个数，不进 hits）：
      列首留空：该列有 `lead_blank`≥2（新条目低两格起书）且参校只多 1–2 字——殿本 15:66:1、16:129:7、63:117:1、64:187:1 的「一」「初」是条目前的序号／连接字；
      固定异文：同一册里同一条参校多出的字串命中——≥2 字 ≥3 次、单字 ≥5 次——系统性异文（如「舊本題」），不是漏字。
      已核放行：allow 里登记的 (页, 列)（看原图核过、书文不改）。
    精度（GM2 12-24 逐处看原图）：三国志、汉书 30 处命中 23 处真缺。"""
    if not R:
        return {"checked": False, "why": "无参校本", "hits": [], "suppressed": {}, "anchors": 0}
    if not s:
        return {"checked": False, "why": "无书文", "hits": [], "suppressed": {}, "anchors": 0}
    hits, na = head_gaps(s, where, R)
    if hits is None:
        return {"checked": False, "why": f"锚点不足 {na}", "hits": [], "suppressed": {}, "anchors": na}
    sup = {}
    freq = {}
    for h in hits:
        if h["kind"] == "缺字": freq[h["ref"]] = freq.get(h["ref"], 0) + 1
    keep = []
    for h in hits:
        why = None
        if tuple(h["next"]) in (allow or {}):
            why = "已核放行"
        elif h["kind"] == "缺字" and len(h["ref"]) <= 2 and (meta or {}).get(tuple(h["next"]), 0) >= 2:
            why = "列首留空"
        elif h["kind"] == "缺字" and freq.get(h["ref"], 0) >= (RECUR_MIN if len(h["ref"]) >= 2 else RECUR_MIN_1):
            why = "固定异文"
        if why: sup[why] = sup.get(why, 0) + 1
        else: keep.append(h)
    return {"checked": True, "why": "", "hits": keep, "suppressed": sup, "anchors": na}


def classify(g: dict, first_page: int, last_page: int) -> dict:
    """给一处缺口自动分类（GM2 12-23 口径）。返回 {cls, tags}：
    cls 取 缺页／卷次不同／整列／异文?／其他；tags 为全部命中的标签。
    缺页：prev.page+1≠next.page（跨页），或缺口 ≥8 列（≥168 字）；
    卷次不同：缺口起在册首页或止在册末页（参校本卷次划分与书文不同）；
    整列：缺字数落在 21±3 或 42±5 的倍数；
    异文?：缺字 12–20 且参校本缺段含校语／小注标记，标 UNCERTAIN（人看）。"""
    d = g["deficit"]
    pp, np_ = g["prev"][0], g["next"][0]
    tags = []
    if np_ - pp > 1 or d >= 168:
        tags.append("缺页")
    if pp <= first_page or np_ >= last_page:
        tags.append("卷次不同")
    if any(abs(d - 21 * k) <= 3 for k in range(1, 9)) or any(abs(d - 42 * k) <= 5 for k in range(1, 5)):
        tags.append("整列")
    if 12 <= d <= 20 and re.search(r"[校注按案〔〕（）()]", g.get("ref", "")):
        tags.append("异文?")
    for c in ("缺页", "卷次不同", "异文?", "整列"):
        if c in tags:
            return {"cls": c, "tags": tags}
    return {"cls": "其他", "tags": tags}


def ref_name(data, ws):
    """参校本文件名；无则 None。"""
    import os
    fs = sorted(glob.glob(f"{data}/{ws}/corpus/*_wyg_daizhige.txt"))
    return os.path.basename(fs[0]) if fs else None


def ref_lines(data, ws):
    fs = sorted(glob.glob(f"{data}/{ws}/corpus/*_wyg_daizhige.txt"))
    if not fs:
        return None
    with open(fs[0], encoding="utf-8") as f:
        return sum(1 for _ in f)


def check_vol(ws: str, vol: str, bt: str, data: str, refs: dict, ts: str):
    """一册：返回 (TVQ 行, 明细)。"""
    vol = vol.zfill(2)
    if ws not in refs:
        refs[ws] = load_ref(data, ws, bt)
    R = refs[ws]
    fs = glob.glob(f"{bt}/Book/*/*/*/{ws}/default/{vol}.char.json")
    base = f"BOOK.{ws}.{vol}.MISSCOL"
    rows, det = [], []

    def row(m, v, n, q, d):
        return dict(ts=ts, tag=f"{base}.{m}", value=v, n=n, window="latest", unit="count", quality=q, src=SRC, dry_run=True, detail=d)

    if R is None or not fs:
        why = "无参校本" if R is None else "无书文 char.json"
        return [row(m, None, None, "MISSING", {"why": why, "ref_file": ref_name(data, ws), "ref_lines": ref_lines(data, ws)}) for m in ("GAPS", "CHARS", "GAPS_HIGH", "GAPS_REVIEW", "HEADGAPS")], det
    s, where, ver = load_book(fs[0])
    gaps, na = scan_vol(s, where, R)
    ref_info = {"ref_file": ref_name(data, ws) or "wyg-cd（book-text）", "ref_lines": ref_lines(data, ws), "ref_chars": len(R)}
    if gaps is None:
        return [row(m, None, len(s), "MISSING", {"why": f"锚点不足 {na}"}) for m in ("GAPS", "CHARS", "GAPS_HIGH", "GAPS_REVIEW", "HEADGAPS")], det
    try:
        meta = load_book_meta(fs[0])
    except Exception:
        meta = None
    hc = check_head(s, where, R, meta, head_allow(ws, vol))
    heads = hc["hits"]
    q = "GOOD" if len(s) >= 20 else "UNCERTAIN"
    fp, lp = where[0][0], where[-1][0]
    for g in gaps:
        g.update(classify(g, fp, lp))
        g["tier"] = "高可信" if g["cls"] in ("整列", "其他") else "待看图"
    n_high = sum(1 for g in gaps if g["tier"] == "高可信")
    by_cls = {}
    for g in gaps:
        by_cls[g["cls"]] = by_cls.get(g["cls"], 0) + 1
    rows = [row("GAPS", len(gaps), len(s), q, {"book_text_version": ver, "min_deficit": MIN_DEFICIT, **ref_info, "by_cls": by_cls}),
            row("GAPS_HIGH", n_high, len(s), q, {"cls": "整列+其他"}),
            row("GAPS_REVIEW", len(gaps) - n_high, len(s), q, {"cls": "缺页+卷次不同+异文?，待看图"}),
            row("CHARS", sum(g["deficit"] for g in gaps), len(s), q, {"book_text_version": ver}),
            row("HEADGAPS", len(heads), len(s), q, {"cls": "F 列首缺 1–3 字／疑漏切（只告警不拦）", "head_max": HEAD_MAX, "head_ctx": HEAD_CTX, "suppressed": hc["suppressed"], "n_cut": sum(1 for h in heads if h["kind"] == "疑漏切")})]
    det = [dict(ws=ws, vol=vol, kind="E", **g) for g in gaps] + [dict(ws=ws, vol=vol, src="F", **g) for g in heads]
    return rows, det


def merge_sources(gaps: list, pack_pages: list) -> list:
    """合成两个来源的命中页：E（参校本口径，缺口 prev→next 覆盖的页）＋ pack_vs_booktext（A+B／C／D）。
    gaps＝check_vol 的明细（带 cls）；pack_pages＝[{"page": int, "flags": ["A+B"|"C"|"D"]}]。
    返回 [{"page", "sources": ["E", "A+B", …], "e_cls": [...]}]，按页号排序。
    E 抓不到「每列缺首字」（缺字 <12），pack 的 C 补；「包里也缺列」只有 E 抓得到，A／B 抓不到——所以两路都保留，不互相覆盖。"""
    pages: dict = {}
    for g in gaps:
        if g.get("kind", "E") != "E":      # F（列首小缺口）没有 cls／deficit，不并进缺页命中
            continue
        for pg in range(g["prev"][0], g["next"][0] + 1):
            d = pages.setdefault(pg, {"page": pg, "sources": [], "e_cls": []})
            if "E" not in d["sources"]:
                d["sources"].append("E")
            d["e_cls"].append(g.get("cls", "其他"))
    for p in pack_pages:
        d = pages.setdefault(p["page"], {"page": p["page"], "sources": [], "e_cls": []})
        for f in p.get("flags") or []:
            if f not in d["sources"]:
                d["sources"].append(f)
    return [pages[k] for k in sorted(pages)]


def load_pack_tsv(path) -> list:
    """读 pack_vs_booktext 写的明细 tsv（页\t命中口径\t…）。"""
    out = []
    with open(path, encoding="utf-8") as f:
        next(f, None)
        for line in f:
            c = line.rstrip("\n").split("\t")
            if len(c) >= 2 and c[0].isdigit():
                out.append({"page": int(c[0]), "flags": c[1].split("+") if "A+B" not in c[1] else ["A+B"] + [x for x in c[1].replace("A+B", "").split("+") if x]})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bt", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--out")
    ap.add_argument("--detail")
    ap.add_argument("--pack-dir", help="pack_vs_booktext 的 --out 目录；给了就按册合成两路命中页，写进 --detail 的 merged 段")
    ap.add_argument("specs", nargs="+", help="<ws>:<册>")
    a = ap.parse_args(argv)
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows, det, refs, merged = [], [], {}, []
    for sp in a.specs:
        ws, vol = sp.split(":")
        r, d = check_vol(ws, vol, a.bt, a.data, refs, ts)
        rows += r
        det += d
        if a.pack_dir:
            import os
            pt = os.path.join(a.pack_dir, f"{ws}-{vol.zfill(2)}-dev-packbt.tsv")
            if not os.path.exists(pt):
                pt = os.path.join(a.pack_dir, f"{ws}-{vol}-dev-packbt.tsv")
            if os.path.exists(pt):
                merged.append({"ws": ws, "vol": vol, "pages": merge_sources(d, load_pack_tsv(pt))})
        print(ws, vol, r[0]["value"], r[0]["quality"], flush=True)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    if a.detail:
        with open(a.detail, "w", encoding="utf-8") as f:
            json.dump({"gaps": det, "merged": merged} if a.pack_dir else det, f, ensure_ascii=False, indent=0)
    return 0


if __name__ == "__main__":
    sys.exit(main())

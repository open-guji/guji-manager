"""出页：选页型 → 填模板 → 单文件 HTML（用 Artifact 发布，要 db 能力）。

输入统一用 items（jsonl 或 json 列表），每项字段按页型：
  char_card / char_grid：{id, pre(预选字), pre_conf?, kind?, img(图文件路径或 data URI), cov?}
    img 用 crop.py 按 cell_shrink 字框裁（不要按 row_segment 的 quad 裁，会带进边框线）
    ref_img?/ref_label?（char_card 1.5）：标准字形图（如维基 SKQS 僻字图）与本书切图并排，label 默认「标准」
  pair_whitelist：{key, label?, pre?(选项之一), n?(全组格数), hint?, tiles:[[格号, 图, 说明?, {left,right,ref_char}?]]}
    tile 带上下文时逐格点同字/不同字/看不清，每组页尾显示同字率（pair.py 的 sample_groups 按组各抽 30 格出这个格式）
  codepoint：{key, chars:[字…], pre?(unify:X|other:X|split_follow|split_distinct), hint?,
             glyphs?:{字:图}（字体缺字时候选的字形图，如私用码）,
             rows:{字:{adm?, kr?, img?(同 glyphs), tiles:[[格号, 图]…]}}}（见 codepoint.py）
  seg_cause：{key, vol, page, cause, cause_name, advice, detail, flags, pre, cells[{id, reason, img}]}（seg_causes.build_cards 出）
  near_pair：{key, a, b, ex_a:[[实例号, 图]…], ex_b:[…], diff?(差异区高亮图), cells:[{id, img, ctx?, sa?, sb?, inst?(是库里的刻例), cur?(现标的字)}]}
  lib_audit：{char, tiles:[{id, img, ctx?, prov?, score?, sug?, trad?}], trad?}（id 是库里的实例号；sug＝建议改成的字，「改成」一点即填；
             trad＝sug 的繁体列表（缺省 build 时用 opencc 算，一简多繁给全，如 发→[發,髮]；合法两刻形吕呂脱脫宫宮并幷不出），
             有则并列再出繁体「改成」按钮；字头项的 trad：{简:繁或[繁…]} 覆盖表，手填字落在表里就出「繁」按钮一点即改）
  gold_sample：{id, pre, left, right, cands:{字:[来源…]}, img?, kind?(pending_reason，页内可筛选), fact?, pilot?,
               ref_char?(整理本字，上下文里标【】), strip?[图…](横向邻格条), strip_at?(目标格下标，红框), col?(整列图，红框标目标格，并排在字块图旁)}
  punct_judge：{id, vol, cell, dim, sub, ours, wiki, ctx_ours, ctx_wiki, basis?}（punct_judge.read_items 从 ZM 待判清单 tsv 出）
  entity_dynasty：{id, src, name, eid, guess, basis, conf, note, work, flag?(nonperson|foreign|variant)}（entity_dynasty.read_items 从 A12 审表 tsv 出）
  closeout：{id, label, n, rate?, examples?[格号 或 {id, img, note?}…], pre?(放行|留人审|算法再处理)}；img 按 cell_shrink 字框裁
  glyph_quality：{id, book?, char?, end?, ctx?, ref?, crops:[{key, sha, img}]}，或 dataset 金标信封（expected.crops.{off,on}，
             图路径相对 root）；--exclude 里的格号撤整格、sha 撤单块（见 glyph_quality.py）
  line_check：{id(行号), ws, vol, page, col, img(整列原图 PNG), phrase(整句), page_rev, src_sha256, cells:[{key, box, ref, old?, u|u_why, bbox_page}]}
             一行一条、整行核对，改字行置前（见 line_check.py）
  col_check：{id(列号), vol, page, col, img(列图 PNG，调用者裁好缩好), cells:[{key, kind?, box:[x0,y0,x1,y1](图像素)}], note?}
  frame_shape：{id(格号 册:页:列:格), vol?, img(字块图 PNG，含框), after?(去框后字块图), note?, src?}（2e 框形态评测集，见 registry）
  cut_check：{id(格号), vol, page, col, img(格图 PNG，上下各带半个邻格), top:y|null, bottom:y|null, kind?, note?}（见 cut_check.py）
             一页书一屏、列从右到左（见 col_check.py）
图一律内嵌（缩略图由调用者准备好；这里只做 base64，不依赖 cv2/PIL）。
"""
from __future__ import annotations

import base64
import json
import mimetypes
from importlib import resources
from pathlib import Path

from . import cards as cards_mod
from . import pair_audit
from . import codepoint as cp_mod
from . import glyph_quality as gq_mod
from . import seg_cut as sc_mod
from . import col_check as cc_mod
from . import line_check as lc_mod
from . import cut_check as ct_mod
from . import wenyi as wenyi_mod
from .registry import PageType, get

KIND_NAMES = {"ref_vs_lib": "参校≠库", "ref_missing": "参校缺", "lib_missing": "库没有",
              "indep_dissent": "独立识读不同", "no_indep": "无独立识读", "weak_glyph": "字形分不足"}
_TPL = resources.files(__package__)


def embed(img: str | None) -> str:
    """文件路径 → data URI；已是 data URI/空串原样返回。"""
    if not img or img.startswith("data:"):
        return img or ""
    p = Path(img)
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    return f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()


def read_items(path) -> list[dict]:
    t = Path(path).read_text(encoding="utf-8").strip()
    if t.startswith("["):
        return json.loads(t)
    return [json.loads(l) for l in t.splitlines() if l.strip()]


def _read(name: str) -> str:
    return _TPL.joinpath("templates", name).read_text(encoding="utf-8")


def render(pt: PageType, data: dict) -> str:
    if pt.template is None:
        raise SystemExit(f"页型 {pt.key} 还没有模板")
    data = {"page_type": pt.key, "tpl_version": pt.version, "coll": pt.doc_prefix,
            "kind_names": KIND_NAMES, **data}
    html = _read(pt.template).replace("/*FONT_CSS*/", data.pop("font_css", ""))
    html = html.replace("/*SHELL*/", _read("_shell.html").replace("/*TITLE*/", pt.title)) if "/*SHELL*/" in html else html
    html = html.replace("/*PAGER_JS*/", _read("_pager.js")).replace("/*STORE_JS*/", _read("_store.js"))
    html = html.replace("/*COMMON_CSS*/", _read("_common.css")).replace("/*COMMON_JS*/", _read("_common.js"))
    return html.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False))


# 显示字形库存图（256 白底画布、只缩不放）的页型：缺省按墨迹放大显示。切线／整列／字块质量／切分归因看的是页面切图与边框，不开。
INK_FIT_PAGES = frozenset({"char_card", "char_grid", "codepoint", "pair_whitelist", "variant_compare", "gold_sample",
                           "ref_check", "near_pair", "lib_audit", "closeout"})

FONT_NAMES = ["I.Ming-8.10.ttf", "Jigmo.ttf", "Jigmo2.ttf", "Jigmo3.ttf"]   # cv fonts/ 下：I.Ming(IPA)、Jigmo(CC0)，按此顺序补字


def default_fonts(font_dir) -> list[str]:
    out = []
    for n in FONT_NAMES:
        for sub in ("iming", "jigmo", ""):
            p = Path(font_dir) / sub / n
            if p.exists():
                out.append(str(p)); break
    return out


def _bundled_fonts() -> list[str]:
    """本包自带 Jigmo3 20250912（CC0，补到 Unicode 17 扩展 J，如 U+32A39）；排在最后，只补前面字体没有的字。"""
    p = Path(__file__).parent / "fonts" / "Jigmo3-20250912.ttf"
    return [str(p)] if p.exists() else []


def auto_fonts() -> list[str]:
    """没显式给 --font/--font-dir 时自动找字体：环境变量 GUJI_FONT_DIR，或已装 open_guji_cv 旁的 fonts/（Jigmo CC0 覆盖到扩展 H、I.Ming）。
    找不到返回空表（页上缺字改显码位，不会空白）。"""
    import os
    cands = [os.environ.get("GUJI_FONT_DIR")]
    import importlib.util          # 只查位置、不 import cv（本包只经 _cv 门面碰 cv）
    spec = importlib.util.find_spec("open_guji_cv")
    if spec and spec.origin:
        cands.append(str(Path(spec.origin).resolve().parent.parent / "fonts"))
    for d in cands:
        if d and Path(d).is_dir():
            fs = default_fonts(d)
            if fs:
                return fs + _bundled_fonts()
    return _bundled_fonts()


def _strings(o):
    if isinstance(o, str):
        if not o.startswith("data:"):
            yield o
    elif isinstance(o, dict):
        for k, v in o.items():
            if k not in ("img", "ref_img", "strip", "col_img", "nb_imgs"):
                yield from _strings(k); yield from _strings(v)
    elif isinstance(o, (list, tuple)):
        for v in o:
            yield from _strings(v)


def is_rare(c: str) -> bool:
    """真生僻字：扩展 A（U+3400–4DBF）和第二、三平面（扩展 B 起、兼容补充）。看页的机器系统字体常缺，内嵌也没有时页上显码位。
    基本区、兼容区、部首符号等任何中文系统字体都有，不算（ZM 12-01：出页机没装字体时几乎全页显成 U+5BAE 之类）。"""
    o = ord(c)
    return 0x3400 <= o <= 0x4DBF or o >= 0x20000


def font_subset_css(data: dict, fonts: list[str]) -> tuple[str, list[str]]:
    """本页用到的字（候选、说明、上下文、预选字）按给定字体顺序子集化成 woff2，base64 内嵌，排在 --font-glyph 最前。
    返回（CSS，nofont）：nofont 只收内嵌字体都没有的**真生僻字**（is_rare）；常用字内嵌没有也不标，交给看页机器的系统字体
    （自带 Jigmo3 只有扩展 G–J，出页机找不到 cv fonts/ 时常用字全不在内嵌里）。没有 fonttools 时返回空 CSS，nofont＝页上的真生僻字。"""
    import base64, io
    chars = sorted({c for t in _strings(data) for c in t if ord(c) >= 0x2E80 and not 0xE000 <= ord(c) <= 0xF8FF
                    and not 0xF0000 <= ord(c) <= 0x10FFFF and not 0xFE00 <= ord(c) <= 0xFE0F})
    try:
        from fontTools.ttLib import TTFont
        from fontTools import subset as ftsub
    except ImportError:
        return "", [c for c in chars if is_rare(c)]
    try:
        import brotli  # noqa: F401
        flavor, mime = "woff2", "font/woff2"
    except ImportError:          # 没装 brotli 就用 woff（zlib），体积略大但不报错
        flavor, mime = "woff", "font/woff"
    left, css, fam = set(chars), [], []
    for i, fp in enumerate(fonts):
        if not left:
            break
        f = TTFont(fp, lazy=True)
        cm = f.getBestCmap()
        have = sorted(c for c in left if ord(c) in cm)
        if not have:
            continue
        opt = ftsub.Options(); opt.flavor = flavor; opt.layout_features = ["*"]; opt.notdef_outline = False
        sub = ftsub.Subsetter(opt); sub.populate(text="".join(have)); sub.subset(f)
        buf = io.BytesIO(); f.flavor = flavor; f.save(buf)
        css.append("@font-face{font-family:GujiSub%d;src:url(data:%s;base64,%s) format('%s')}" % (i, mime, base64.b64encode(buf.getvalue()).decode(), flavor))
        fam.append("GujiSub%d" % i)
        left -= set(have)
    if fam:
        # 字体顺序（Sheldon 11-10 定）：先用系统原字体（大陆标准字形：Noto Serif SC／Songti SC／SimSun），
        # 内嵌的全字库子集（Jigmo、I.Ming，非大陆标准字形）只排在后面，给系统字体没有的冷僻字兜底
        css.append(":root{--font-glyph:\"Noto Serif SC\",\"Songti SC\",\"SimSun\",\"SimSun-ExtB\",\"MingLiU-ExtB\",\"HanaMinB\",\"Jigmo\",%s,serif}" % ",".join(fam))
    return "".join(css), sorted(c for c in left if is_rare(c))


def _jigmo_extra() -> list[str]:
    """NOF 字渲 PNG 兜底用的 Jigmo／Jigmo2／Jigmo3（CC0）：GUJI_FONT_DIR、cv 旁 fonts/（jigmo/ 子目录或平铺）。找不到返回空表。"""
    import os
    import importlib.util
    cands = [os.environ.get("GUJI_FONT_DIR")]
    spec = importlib.util.find_spec("open_guji_cv")
    if spec and spec.origin:
        cands.append(str(Path(spec.origin).resolve().parent.parent / "fonts"))
    out: list[str] = []
    for d in cands:
        if d and Path(d).is_dir():
            for sub in ("jigmo", ""):
                for n in ("Jigmo.ttf", "Jigmo2.ttf", "Jigmo3.ttf"):
                    p = Path(d) / sub / n
                    if p.exists() and str(p) not in out:
                        out.append(str(p))
    return out


def nofont_pngs(nofont: list[str], fonts: list[str] | None, size: int = 56) -> dict[str, str]:
    """NOF（内嵌字体都没有的生僻字）用 Jigmo 等字体渲成小 PNG（data URI），页上显示图、U+ 码留作小字（用户 12-17）。
    先试本页已给的字体，再试 Jigmo／Jigmo2／Jigmo3；谁都没有的字不在返回里（页上仍只显码位）。没有 PIL 返回空。"""
    if not nofont:
        return {}
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return {}
    import base64, io
    paths = list(dict.fromkeys([*(fonts or []), *_jigmo_extra()]))
    out: dict[str, str] = {}
    left = list(nofont)
    for fp in paths:
        if not left:
            break
        try:
            ft = ImageFont.truetype(fp, size)
            try:
                from fontTools.ttLib import TTFont
                cm = TTFont(fp, lazy=True).getBestCmap()
            except Exception:
                cm = None          # 没 fonttools：只看渲出来有没有墨
        except Exception:
            continue
        nxt = []
        for ch in left:
            if cm is not None and ord(ch) not in cm:
                nxt.append(ch); continue
            im = Image.new("L", (size + 8, size + 8), 255)
            ImageDraw.Draw(im).text((4, 4), ch, font=ft, fill=0)
            if im.getbbox() is None or im.point(lambda v: 255 - v).getbbox() is None:
                nxt.append(ch); continue
            buf = io.BytesIO(); im.save(buf, "PNG")
            out[ch] = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
        left = nxt
    return out


def font_warn(n_chars: int, nofont: list[str], fonts: list[str] | None) -> str | None:
    """页上显码位的字占比异常（≥20% 且 ≥5 个）时给页顶红条的话；出页机缺字体／fonttools 时多半是这个。"""
    n = len(nofont or [])
    if n < 5 or n < 0.2 * max(1, n_chars):
        return None
    why = "出页机没找到 cv 字体目录（只有自带 Jigmo3）" if fonts and all("Jigmo3-2025" in f for f in fonts) else "出页机字体不全或没装 fonttools"
    return f"本页 {n}/{n_chars} 个字字体缺、显成码位（{why}）。请告诉出页方装字体（设 GUJI_FONT_DIR 或装 open_guji_cv）后重出。"


def read_ids(paths) -> set[str]:
    """已录入格号：json 列表 / jsonl（每行有 id）/ 每行一个格号的文本，可给多个文件。"""
    ids: set[str] = set()
    for p in paths or []:
        t = Path(p).read_text(encoding="utf-8").strip()
        if not t:
            continue
        if t.startswith("["):
            ids |= {x if isinstance(x, str) else x.get("sha") or x["id"] for x in json.loads(t)}
            continue
        for l in t.splitlines():
            l = l.strip()
            if l:
                o = json.loads(l) if l.startswith("{") else None   # 带 sha 的行（字块质量结果）按字块撤
                ids.add((o.get("sha") or o["id"]) if o else l.split("\t")[0])
    return ids


def stamp_u(items: list[dict], allow_missing: bool = False) -> tuple[list[dict], int, list[str]]:
    """char_card 1.6.8：给没带 u 的格按字格身份账补 u（`u_stamp`），点选落库随格写 u、收单按 u 认格。
    返回 (items, 带 u 的格数, 有账却查不到 u 的格号)。册没账、格号不是完整 `册:页:列:格` 的照旧不带 u。
    有账查不到 u（切字后没入账）缺省拒出页（ValueError，先 `guji uid advance <册>`）；
    确实没有 u 的格（如殿本无 u 四格）用 allow_missing=True（CLI `--allow-missing-u`）照出，缺的列进 missing_u。"""
    from ..u_stamp import _cell_ref, u_of
    from ..uid.ledger import UidMissing
    ref, out, n, miss = None, [], 0, []
    for r in items:
        if r.get("u") in (None, "") and u_of_ok(r.get("id")):
            ref = ref or _cell_ref()
            try:
                u = u_of(r["id"], ref)
            except UidMissing:
                miss.append(r["id"]); u = None
            if u is not None:
                r = dict(r, u=u)
        if r.get("u") not in (None, ""):
            n += 1
        out.append(r)
    if miss and not allow_missing:
        raise ValueError(f"{len(miss)} 格所在册有字格身份账但查不到 u（如 {', '.join(miss[:5])}）："
                         "先 guji uid advance <册> 再出页；确实没有 u 的格（如殿本无 u 四格）加 --allow-missing-u 照出")
    return out, n, miss


def u_of_ok(cid) -> bool:
    from ..u_stamp import is_full_cell
    return is_full_cell(cid)


#: 合法两刻形：简体写法本身是刻本里的真形，不当简体、不出并列繁体（GM2 12-04）
LEGIT_TWO_FORMS = frozenset("吕呂脱脫宫宮并幷")
_TRAD = None


def trad_table() -> dict[str, list[str]]:
    """简→[繁…]（一简多繁给全，如 发→發/髮）；opencc 没装就空表（页照出，只是没有并列繁体）。结果缓存、返回副本。"""
    global _TRAD
    if _TRAD is None:
        t: dict[str, list[str]] = {}
        try:
            from opencc import OpenCC
            t2s = OpenCC("t2s")
            for cp in list(range(0x4E00, 0xA000)) + list(range(0x3400, 0x4DC0)) + list(range(0x20000, 0x2A6E0)):
                c = chr(cp)
                sc = t2s.convert(c)
                if sc != c and len(sc) == 1 and sc not in LEGIT_TWO_FORMS and c not in LEGIT_TWO_FORMS:
                    t.setdefault(sc, []).append(c)
        except ImportError:
            pass
        _TRAD = t
    return {k: list(v) for k, v in _TRAD.items()}


def build(page_type: str, items: list[dict], book: str, out, per_page: int | None = None, k: int = 5,
          hint: str | None = None, exclude: set[str] | None = None, mode: str | None = None, root=None,
          include_labeled: bool = False, box: int | None = None, rest_ok: bool = True, next_ok: bool = False,
          fonts: list[str] | None = None, ink_fit: bool | None = None, allow_missing_u: bool = False, need_click: bool = False,
          sections: list | None = None, big: bool = False, hint_only: bool = False,
          marks: list | None = None, no_bulk: bool = False, tile: int | None = None) -> dict:
    """exclude：已录入的格号，出页时撤掉（点过即录入、不再上页）。
    rest_ok=False（char_card）：难认字页，没有「本页其余都对」，没点的格不算对，只存点过、改过的格。
    need_click（char_card，1.7.0）：没点的卡不算回答，页头显示还剩几张卡、按钮改「保存」、不写「其余记对」的页文档；
    与 rest_ok=False（难认字页）同时给时以难认字页为准（那边一格一卡、本来就没点不算）。
    allow_missing_u（char_card）：册有字格身份账而有格查不到 u 时照出页（缺 u 的格点选不带 u）；缺省拒出页，见 stamp_u。
    ink_fit：256×256 的字形库存图显示时按墨迹外框放大撑满并标原始比例（_common.js inkFit）；None 按页型缺省（INK_FIT_PAGES）。"""
    pt = get(page_type)
    no_human_n = 0
    if page_type in wenyi_mod.CHAR_PAGES:     # 己已巳等「拿不准也不出人工页」的组：不论调用方怎么拼 items 都撤（cv #2291）
        items, no_human_n = wenyi_mod.drop_items(page_type, items, wenyi_mod.no_human())
    if fonts is None and page_type in ("char_card", "char_grid"):
        fonts = auto_fonts()      # 1.3/1.7：扩展 G/H 等字系统字体常缺，默认内嵌子集（Jigmo）
    n0 = len(items)
    excluded_n = None
    if page_type == "glyph_quality":
        items = gq_mod.normalize(items, root, include_labeled)
        n0 = len(items)
        if exclude:
            items = [dict(r, crops=[c for c in r["crops"] if c["sha"] not in exclude])
                     for r in items if r["id"] not in exclude]
            items = [r for r in items if r["crops"]]
    elif exclude and page_type in ("near_pair", "lib_audit"):
        # 这两个页型的「格」在组里面：撤掉已录入的格/刻例，组空了整组撤
        sub = "cells" if page_type == "near_pair" else "tiles"
        before = sum(len(g.get(sub, [])) for g in items)
        items = [dict(g, **{sub: [x for x in g.get(sub, []) if (x["id"] if isinstance(x, dict) else x[0]) not in exclude]})
                 for g in items]
        items = [g for g in items if g[sub]]
        excluded_n = before - sum(len(g[sub]) for g in items)
    elif exclude:
        items = [r for r in items if r.get("id", r.get("key")) not in exclude]
    if page_type == "char_card":
        items, n_u, no_u = stamp_u(items, allow_missing_u)
        def _row(r):
            x = dict(r, img=embed(r.get("img")))
            if r.get("ref_img"):
                x["ref_img"] = embed(r["ref_img"])
            if r.get("col_img"):      # 1.6：整列图（本格红框）
                x["col_img"] = embed(r["col_img"])
            if r.get("nb_imgs"):      # 1.6：左右邻列图 [{img,label}]
                x["nb_imgs"] = [dict(n, img=embed(n["img"])) for n in r["nb_imgs"] if n.get("img")]
            return x
        rows = [_row(r) for r in items]
        cs = cards_mod.build_cards(rows, k, solo=not rest_ok, need_click=bool(need_click and rest_ok))
        pp = per_page or (24 if not rest_ok else 8)
        data = {"book": book, "per_page": pp, "cards": cs, "n_cells": sum(c["n"] for c in cs), "rest_ok": rest_ok, "need_click": bool(need_click and rest_ok), "next_ok": bool(next_ok and not rest_ok),
                "n_excluded": n0 - len(items)}
        if fonts:   # 本页用到的字子集化内嵌（1.5.1）；字体都没有的字页上显示码位，不留空白
            font_css, nofont = font_subset_css({"cards": cs}, fonts)
            data["font_css"], data["nofont"] = font_css, nofont
            data["font_warn"] = font_warn(len({c["char"] for c in cs}), nofont, fonts)
        stat = {"cards": len(cs), "cells": data["n_cells"], "shown": sum(len(c["samples"]) for c in cs),
                "pages": -(-len(cs) // pp), "with_u": n_u}
        if no_u:
            stat["missing_u"] = no_u
        (Path(out).with_suffix(".cards.json")).write_text(json.dumps(cs, ensure_ascii=False), encoding="utf-8")
    elif page_type == "char_grid":
        pp = per_page or 30
        tiles = [[r["id"], r["pre"], float(r.get("cov") or 0), embed(r.get("img")), r.get("n", 1)] for r in items]
        chars = {t[1] for t in tiles}
        data = {"book": book, "per_page": pp, "n_chars": len(chars),
                "n_cells": sum(t[4] for t in tiles), "tiles": tiles}
        if sections:   # 1.5：一段＝一页（按 items 顺序连续切），各段格数可不同；按钮写「本段看完」，没按的段不算全对
            secs = [{"title": t, "n": int(n)} for t, n in sections]
            if sum(s["n"] for s in secs) != len(tiles):
                raise ValueError(f"sections 格数合计 {sum(s['n'] for s in secs)} ≠ items {len(tiles)}")
            data["sections"] = secs
        if big:        # 1.5：字图放大（一格约 150×130），一屏仍放多格
            data["big"] = True
        if hint_only:  # 表格页（GM2 12-22）：预填字只作「机器较有把握」提示，不默认选中、不放行；点一下才算人裁
            data["hint_only"] = True
        if hint:
            data["hint"] = hint
        if fonts:   # 页上字（字头）子集化内嵌；字体都没有的字页上显示码位
            font_css, nofont = font_subset_css({"chars": sorted(chars)}, fonts)
            data["font_css"], data["nofont"] = font_css, nofont
            pngs = nofont_pngs(nofont, fonts)
            if pngs:    # 缺字体的字用 Jigmo 渲成小图内嵌，页上显示图＋小字码位
                data["nofont_png"] = pngs
            data["font_warn"] = font_warn(len(chars), [c for c in nofont if c not in pngs], fonts)
        stat = {"tiles": len(tiles), "chars": len(chars), "pages": -(-len(tiles) // pp)}
    elif page_type == "codepoint":
        pp = per_page or 8
        gs = []
        for g in items:
            if g.get("pre"):
                cp_mod.parse_pick(g["pre"])
            rows = {c: dict(r, tiles=[[t[0], embed(t[1])] for t in r.get("tiles", [])])
                    for c, r in (g.get("rows") or {}).items()}
            gl = {c: embed(u) for c, u in (g.get("glyphs") or {}).items()}
            rows = {c: (dict(r, img=embed(r["img"])) if r.get("img") else r) for c, r in rows.items()}
            ctx = [[t[0], embed(t[1])] for t in g.get("ctx", [])]   # 待审格上下文图（红框带上下字）
            gs.append(dict(g, rows=rows, **({"glyphs": gl} if gl else {}), **({"ctx": ctx} if ctx else {})))
        data = {"book": book, "per_page": pp, "groups": gs, "hint": hint}
        stat = {"groups": len(gs), "pages": -(-len(gs) // pp),
                "tiles": sum(len(r["tiles"]) for g in gs for r in g["rows"].values())}
    elif page_type in ("pair_whitelist", "seg_cause", "variant_compare", "class_pick"):
        pp = per_page or (10 if page_type == "class_pick" else 6)      # class_pick 缺省：每页 10 组、小图（tile 118）、少滚动（用户 12-22 15:02 PST）
        if page_type == "class_pick" and not tile:
            tile = 118
        gs = [dict(g, tiles=[[t[0], embed(t[1]), *t[2:]] for t in g.get("tiles", [])],
                   **({"cells": [dict(c, img=embed(c.get("img"))) for c in g["cells"]]} if "cells" in g else {})) for g in items]
        data = {"book": book, "per_page": pp, "groups": gs, "options": list(pt.options), "hint": hint}
        if page_type == "class_pick":   # 一组（一类）先选「这一类是哪个字」(g.options／g.pre)，再把个别不同的格点成例外；id 以 ref: 开头的格是对照字形，不点
            marks = marks or [["exc", "例外"], ["unclear", "看不清"]]
            no_bulk = True
        if page_type in ("variant_compare", "class_pick"):   # 逐格标记改成 终稿对／另本对／都可／看不清（模板据此换按钮与统计）
            data["marks"] = [[m[0], m[1], *([embed(m[2])] if len(m) > 2 and m[2] else [])] for m in marks] if marks else [["fin", "终稿对"], ["alt", "另本对"], ["both", "都可以"], ["unclear", "看不清"]]
            if marks:       # 自定义逐格选项（如 會／㑹／看不清）：不要整组选项和一键全标；g["ref"]=True 的组是对照图，不点
                data["options"] = []
                data["no_bulk"] = bool(no_bulk)
                data["big"] = bool(big)
                if tile: data["tile"] = int(tile)
        stat = {"groups": len(gs), "pages": -(-len(gs) // pp)}
    elif page_type == "near_pair":
        pp = per_page or 4
        gs = [dict(g, ex_a=[[t[0], embed(t[1])] for t in g.get("ex_a", [])],
                   ex_b=[[t[0], embed(t[1])] for t in g.get("ex_b", [])], diff=embed(g.get("diff")),
                   cells=[dict(c, img=embed(c.get("img"))) for c in g.get("cells", [])]) for g in items]
        data = {"book": book, "per_page": pp, "pairs": gs, "hint": hint,
                "n_cells": sum(len(g["cells"]) for g in gs)}
        stat = {"pairs": len(gs), "cells": data["n_cells"], "pages": -(-len(gs) // pp)}
        Path(out).with_suffix(".items.json").write_text(
            json.dumps(pair_audit.strip_images(items), ensure_ascii=False), encoding="utf-8")
    elif page_type == "lib_audit":
        pp = per_page or 6
        gs = [dict(g, tiles=[dict(t, img=embed(t.get("img"))) for t in g.get("tiles", [])]) for g in items]
        trad_of = trad_table()        # 并列繁体（lib_audit 1.4.0）：简→[繁…]，build 时算好，模板只显示
        for g in gs:
            for k, v in (g.pop("trad", None) or {}).items():
                trad_of[k] = [v] if isinstance(v, str) else list(v)
        for g in gs:
            for t in g["tiles"]:
                if isinstance(t.get("trad"), str):
                    t["trad"] = [t["trad"]]
                elif "trad" not in t and t.get("sug"):
                    t["trad"] = trad_of.get(t["sug"], [])
        data = {"book": book, "per_page": pp, "groups": gs, "hint": hint, "trad_of": trad_of,
                "n_tiles": sum(len(g["tiles"]) for g in gs)}
        stat = {"groups": len(gs), "tiles": data["n_tiles"], "pages": -(-len(gs) // pp)}
        Path(out).with_suffix(".items.json").write_text(
            json.dumps(pair_audit.strip_images(items), ensure_ascii=False), encoding="utf-8")
    elif page_type == "glyph_quality":
        pp = per_page or 24
        its = [dict(r, ctx=embed(r["ctx"]), ref=embed(r["ref"]),
                    crops=[dict(c, img=embed(c["img"])) for c in r["crops"]]) for r in items]
        data = {"book": book, "per_page": pp, "items": its, "hint": hint, "box": box,
                "options": [[o, gq_mod.LABEL_NAMES[o]] for o in pt.options], "n_excluded": n0 - len(items)}
        stat = {"items": len(its), "crops": sum(len(r["crops"]) for r in its), "pages": -(-len(its) // pp)}
    elif page_type == "seg_cut":
        pp = per_page or 6
        its = [dict(r, img=embed(r["img"])) for r in sc_mod.normalize(items, root)]
        data = {"book": book, "per_page": pp, "items": its, "hint": hint,
                "options": [[o, n] for o, n in zip(pt.options, ("要切", "不切", "看不出"))]}
        stat = {"items": len(its), "pages": -(-len(its) // pp)}
    elif page_type == "frame_shape":
        pp = per_page or 10
        its = [dict(r, img=embed(r["img"]), **({"after": embed(r["after"])} if r.get("after") else {})) for r in items]
        data = {"book": book, "per_page": pp, "items": its, "hint": hint, "img_h": box}
        stat = {"items": len(its), "pages": -(-len(its) // pp), "with_after": sum(1 for r in its if r.get("after"))}
    elif page_type == "col_check":
        its = [dict(r, img=embed(r["img"])) for r in cc_mod.normalize(items, root)]
        data = {"book": book, "items": its, "hint": hint}
        stat = {"items": len(its), "pages": len({r["screen"] for r in its})}
    elif page_type == "line_check":
        its = [dict(r, img=embed(r["img"])) for r in lc_mod.normalize(items, root)]
        data = {"book": book, "items": its, "hint": hint}
        stat = {"items": len(its), "pages": 1, "cells": sum(len(r["cells"]) for r in its), "changed_cells": sum(r["n_changed"] for r in its)}
    elif page_type == "cut_check":
        its = [dict(r, img=embed(r["img"])) for r in ct_mod.normalize(items, root)]
        data = {"book": book, "items": its, "hint": hint, "th": box}
        stat = {"items": len(its), "pages": len({r["screen"] for r in its})}
    elif page_type in ("gold_sample", "ref_check"):
        if page_type == "ref_check":
            mode = "check"
            hint = hint or ("看图和上下文（专名、书名、套语最快）判整理本字对不对：对→点「对」；库首位对→点「改作 X」；都不对→点「错（填字）」；"
                            "看不准→「看不清」，不要硬改。疑整理本错的格排在最前。每点一下就存。")
        pp = per_page or 10
        its = [dict(r, img=embed(r.get("img")), **({"col": embed(r["col"])} if r.get("col") else {}),
                    **({"strip": [embed(x) for x in r["strip"]]} if r.get("strip") else {}))
               for r in items]
        data = {"book": book, "per_page": pp, "items": its, "hint": hint, "mode": mode}
        stat = {"items": len(its), "pages": -(-len(its) // pp)}
    elif page_type == "punct_judge":
        pp = per_page or 10
        subs = sorted({r.get("sub") for r in items if r.get("sub")})
        data = {"book": book, "per_page": pp, "items": items, "hint": hint, "subs": subs}
        stat = {"items": len(items), "pages": -(-len(items) // pp)}
    elif page_type == "entity_dynasty":
        pp = per_page or 10
        srcs = sorted({r.get("src") for r in items if r.get("src")})
        data = {"book": book, "per_page": pp, "items": items, "hint": hint, "srcs": srcs}
        stat = {"items": len(items), "pages": -(-len(items) // pp)}
    elif page_type == "closeout":
        pp = per_page or 12
        # examples 的元素可以是格号字串，也可以是 {id, img(路径或 data URI), note?}（img 按 cell_shrink 字框裁）
        its = [dict(r, examples=[dict(e, img=embed(e.get("img"))) if isinstance(e, dict) else e
                                 for e in r.get("examples", [])]) for r in items]
        data = {"book": book, "per_page": pp, "items": its, "options": list(pt.options), "hint": hint}
        stat = {"items": len(items), "pages": -(-len(items) // pp)}
    else:
        raise SystemExit(f"页型 {page_type} 还没有模板")
    data["ink_fit"] = (page_type in INK_FIT_PAGES) if ink_fit is None else bool(ink_fit)
    Path(out).write_text(render(pt, data), encoding="utf-8")
    stat["excluded"] = excluded_n if excluded_n is not None else n0 - len(items)
    if no_human_n:
        stat["wenyi_no_human"] = no_human_n
    stat["bytes"] = Path(out).stat().st_size
    stat["page_type"], stat["tpl_version"] = pt.key, pt.version
    return stat

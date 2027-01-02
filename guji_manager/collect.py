"""收单快路：``guji collect``——用户在网站投完一张单，人裁直接落进 book-text、KV／中心库，不重放、不重出单。

ZM 第一册线（11-17、11-19）实测：收一张单净计算不到 5 分钟，总耗时 20 分钟到 2 小时，大头是 3–5 次 pull/sync 和
等任务库从 seed_admit 重放（人裁只有重放后才进产物，再导出才进 book-text）。可 book-text 只录首选字（sheldon 11-09），
人裁定了字，book-text 那一格该是什么字已经知道了，不必等重放：

1. ``db pull`` 一次（增量）。
2. 读线上单：rev、出单版产物包（``rev-<rev>``，没有就退到 ★main 包）。
3. ``cellvotes draft --from-inbox --items --pack``（读票、出草稿；挂起照旧）→ ``cellvotes write``（写人裁事件、落了票的条目标已裁、
   条目标已裁）。批次名 ``H-web-<册>-<日期>-<时分>``。
4. **定字直接写 book-text**：本次写下的定字票（``v=confirm`` 带字），加上 ``--batch`` 点名的早先人裁批次（过绑定表），
   逐格对 book-text 现文（dev）：
   - 字一样（含码位归一 别／別）：不动；
   - 格框对不上（出单版包的 cell_shrink 与 book-text cord 差 >8px、或本列格数不同＝book-text 不是这一版切分）：不写，
     记「等下一轮重放」；
   - 以图代字格（带 ``fig``）：不写（格里只能是 □）；
   - **图片格人裁**（``confirm v=figure``，不带 ``unk``；GM2 12-03，CV0 定）：过绑定表到现格后直接写 □（去 lacuna／guess／guess_c／zi），
     不等重放（出过 v0.1 的册不重跑，包里 Step7 还当字的格靠这条落）；图片格的说明与 fig.json 等下次重放导出补。无法识别字
     （带 ``unk``）、非字（``not_a_char``）不走这条，只列进说明。来源是本轮 ``v=figure`` 票与 ``--batch`` 点名批次里的图形人裁；
   - 其余：写人裁的字（去掉 lacuna／guess_c），校验字（标点 pre_char、专名 text）跟改，升 patch，``local_check --dev``，推 dev
     （1.x 册推 ``swap/<册>-1x`` 开草稿 PR，同 ``guji swap book-text``）。char-edits 手改与人裁冲突就停（守卫）。
   **AI 裁定也一起落**（用户 2026-11-20 定，``--no-ai`` 关）：出单版包里仍待审的格，文意裁定按窗口命中（同重放的键）且
   ``conf=high``、字在组内；终审看图裁定（group=O）``high``＋``admit_ok``、整理本对位字没变（夹注半格 12-10 起同正文）。人裁（票、现行人裁、
   ``--batch``）优先，AI 只补没人裁的格；单上的条目不结案（用户再投票仍以票为准）。见 ``ai_ruling_chars``。
5. ``--batch`` 落的格：线上单上还开着的条目标已裁。
6. ``db sync`` 一次（推事件、单子；人裁照常落字形库）。
7. 只发这一章（proofing-sync ``only=``），核线上单：本次定了字的格不再是待审。

不做的：不重放 seed_admit、不出新单（产物包里机器字等下一轮重放自然对上，人裁最高）；票的闸、挂起、切分票照旧
（看 ``draft/report.md``、``held.tsv``、``structure.tsv``）。

断点续跑：状态在 ``<工作区>/reports/<册>/_collect/<rev>/state.json``，每步做完记一笔；中途停了原命令再跑，做过的跳过
（``write`` 本身也有幂等键）。``--fresh`` 从头。

**一条命令落网站人审（GM4 11-23，用户定）**：``guji feedback collect -w <工作区> --book-text <检出>``（``--books`` 缺省 auto：读收件箱，
挑有票落在开着条目上的册）。全自动，除「特殊需要分析」「待定」的票（挂起、切分类、推翻旧裁、格位变了、条目 fp_changed／撤下的旧单票、
策略要多人而没到的格）——这些留在 held／old_sheet／waiting 里不落。旧单（vote_rev≠现行 rev）上投的条目票，条目图没变就按条目现格落，
永远新结果覆盖旧的。落票策略 ``--policy``（缺省 auto＝有会员票才落、纯匿名票不落；quorum:N 按审阅人会员身份分流，接口见 feedback/landing_policy.py）。
命令末尾打票账（每册：收件箱票→有效→旧单→等多人→写人裁→挂起→book-text 写／已一致／等重放），同存 ``reports/_collect/runs/<本趟>.ledger.tsv``。
批量落：每册一趟只做一个 book-text 提交；建议每半小时跑一次（没新票的册 auto 自动跳过）。

``guji collect --books vol20 -w <工作区> --book-text <book-text 检出> [--reviewer sheldon] [--batch <早先人裁批次> …]``
"""
from __future__ import annotations
from . import waive as _waive
from guji_manager import resources as _res
from .products_io import decide_page_dir
from .products_io import decide_pages, layer

import argparse
import shutil
import datetime as dt
import importlib
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from .swap import DIANBEN_ID, chapter_of, parse_books

PLACEHOLDERS = ("□", "〓", "▣")
LACUNA_SRC = "人裁阙文"     # want 来源里带这个＝level=human 的 confirm □（原书刻的阙文方框）：写 □＋lacuna，AI／机器给的 □ 仍当占位不落（GM4 12-04，史記 15:188）
FIG_SRC = "图片格"          # want 来源里带这个＝图片格人裁落 □（apply_edits 按它去掉阙文／猜字标记）
GUJI = [sys.executable, "-m", "open_guji_cv.cli_v2"]
STEPS = ("pull", "draft", "write", "book-text", "resolve", "sync", "publish", "verify")


# ───────────────────────── 纯函数（可测） ─────────────────────────

def _covered_or_unreadable(text_id) -> bool:
    """停落名单核对出错时，这本书算不算「受名单约束」（性质 uid.stable=有移位页）；性质表读不到＝算（宁停勿落）。"""
    try:
        from . import book_policy
        return text_id in book_policy.books_where("land_stop.covered")
    except (OSError, ValueError):
        return True


def _cells(char: dict) -> dict[str, dict]:
    return {x["a"]: x for pg in char.get("pages") or [] for col in pg.get("columns") or [] for x in col.get("cells") or []}


def batch_close_cells(plan: dict, same_ids, want: dict, char: dict, norm=None) -> dict[str, str]:
    """收单落完后单上要结案的格 {格: 说明}。结案要书文现字与人裁字**落进书文后的字**逐字相同，不按异体折叠（GM4 12-28：史記 34 的 97:6:20b／97:8:1a，
    11-15 人裁「装」、12-17 AI 已改成「裝」，same() 把两字折成同字，卡被「早先人裁已落文本」关掉）。比法同落字：``codepoint_canon.lands_as``
    （用户定过全书归一的对如 別→别，人裁写进书文是「别」，也算一致）；``norm`` 不给就按字面逐字比（更严）。
    plan 的 already 可以折叠（不必重写），但那不等于这张卡问的事已了；同格后来有 AI 改字的，书文现字就和人裁字不同，同样不结案。AI 落的格、票另走，不在这里结。"""
    cur = _cells(char)

    def _lands(c):
        if norm is None:
            return c
        from .codepoint_canon import lands_as
        return lands_as(c, norm, "human")

    out = {x[0]: x[3] for x in plan["apply"] + plan["already"]
           if not x[3].startswith("票") and not x[3].startswith("AI") and (x in plan["apply"] or x[1] == _lands(x[2]))}
    out.update({a_: "票与已有人裁一致" for a_ in same_ids if a_ in want and ((cur.get(a_) or {}).get("c") or "") == _lands(want[a_][0])})
    return out


def bare(a: str) -> str:
    """``vol20:84:3:10`` → ``84:3:10``。"""
    parts = str(a).split(":")
    return ":".join(parts[1:]) if len(parts) == 4 else str(a)


def ai_basis_of_src(src) -> str:
    """AI 来源标签 → 依据类别（给 ai_overwrite_hold）。「AI文意/」前缀只由收单自己的文意裁定路径生成（按组、按格、改版重键三处），
    才算文意；别的 AI 来源、写成「AI文意」没带斜杠的、读不出的，一律按看图从严（12-24 CV0：读不到依据就按只看图）。"""
    return "wenyi" if str(src).startswith("AI文意/") else "vision"


def collect_readback(vdir, ch: str, plan: dict, want: dict, same) -> dict:
    """收单落字读回（C9，照 land-web 14fbe1aa）：①账平：定字格数＝计划各类之和（对不上＝静默丢格）；
    ②落完重读 book-text 的 char.json，逐格核「现字＝要落的字」。只读，不改任何东西；结果写进 info 并落盘，由调用方决定怎么报。"""
    from .readback import readback_text
    acc = {k: len(v) for k, v in plan.items()}
    unacc = len(want) - sum(acc.values())
    rb = readback_text(Path(vdir), ".", ch, list(plan.get("apply") or []), same)
    return {"want": len(want), "accounted": acc, "unaccounted": unacc, "balanced": unacc == 0,
            "text": {"n": rb["n"], "ok": rb["ok"], "bad": [list(b) for b in rb["bad"][:50]]}}


def plan_edits(char: dict, want: dict[str, tuple[str, str]], box_problem=None, same=None, book: str | None = None) -> dict[str, list]:
    """``want``：{格: (人裁字, 来源)}。逐格对 book-text 现文分成：apply（要写）、already（已是这个字）、
    layout（格框对不上，等重放）、fig（以图代字格）、missing（book-text 没有这一格）。``box_problem(a)`` 返回 None＝对得上。"""
    eq = same or (lambda p, q: p == q)
    cur = _cells(char)
    out: dict[str, list] = {k: [] for k in ("apply", "already", "layout", "fig", "missing", "ai_keep")}
    for a in sorted(want, key=_key):
        c, src = want[a]
        x = cur.get(a)
        if x is None:
            out["missing"].append((a, None, c, src))
            continue
        old = x.get("c") or ""
        if x.get("fig") is not None:
            out["fig"].append((a, old, c, src))
            continue
        if old and eq(old, c) and not x.get("lacuna"):
            out["already"].append((a, old, c, src))
            continue
        why = box_problem(a) if box_problem else None
        if why:
            out["layout"].append((a, old, c, src, why))
            continue
        if str(src).startswith("AI"):
            from .ai_hold import ai_overwrite_hold
            if ai_overwrite_hold(old, c, ai_basis_of_src(src), same=eq, book=book):
                out["ai_keep"].append((a, old, c, src))      # CV0 12-24 21:17Z：AI 文意只给待审、缺字的格定字，书文已有字的格留现字挂待审；登记的同义异体对不论通道都留现字
                continue
        out["apply"].append((a, old, c, src))
    return out


def ai_dryrun_report(text_id: str, book: str, char: dict, plan: dict, ai_stats: dict, notes: list, same=None, ai: dict | None = None) -> tuple[str, list[list]]:
    """``--dry-run`` 专用：AI 裁定这一册会落什么、挡什么（GM2 12-28，不依赖有没有网站票）。**只汇总，不另写判断**：
    要写／留现字用的是 ``plan_edits`` 已算好的 ``plan``（里面就是 ``ai_overwrite_hold``），这里只对 plan 里来源是 AI 的格分类：
    补 □／改现字；留现字的拆「登记同义异体」和其他；再对每格取整理本字（``pack_ref_char``，同闸）数「与整理本不同」。
    ``ai``（{格: (字, 来源)}，AI 候选）给了就把没进计划的候选也逐格列出（类＝未进计划，说明取 notes 里点到这格的那条，没有就写「人裁已有或前面别的闸」）。
    → (摘要文字, 逐格行 [格, u, 类, 现字, AI字, 整理本字, 依据, 说明])。"""
    from .ai_hold import ai_overwrite_hold, pack_ref_char, registered_variant
    eq = same or (lambda p_, q_: p_ == q_)
    u_of = {x["a"]: x.get("u") for pg in char.get("pages") or [] for col in pg.get("columns") or [] for x in col.get("cells") or []}
    rows: list[list] = []
    cnt: dict[str, int] = {}
    src_of = {x[0]: x[3] for k_ in ("apply", "ai_keep", "already") for x in plan.get(k_) or []}

    def add(kind, a, old, new, why=""):
        u = u_of.get(a)
        ref = pack_ref_char(text_id, book, a, u) if u is not None else None
        cnt[kind] = cnt.get(kind, 0) + 1
        if ref is None:
            cnt["整理本字读不到"] = cnt.get("整理本字读不到", 0) + 1
        elif not (ref == new or eq(ref, new)):
            cnt["与整理本不同"] = cnt.get("与整理本不同", 0) + 1
        rows.append([a, u, kind, old or "", new, ref or "", src_of.get(a, ""), why])

    for x in plan.get("apply") or []:
        if str(x[3]).startswith("AI"):
            add("会落·补□" if (not x[1] or x[1] in "□〓▣") else "会落·改现字", x[0], x[1], x[2])
    for x in plan.get("ai_keep") or []:
        syn = bool(x[1]) and len(x[1]) == 1 and len(x[2]) == 1 and registered_variant(x[1], x[2])
        add("留现字·同义异体" if syn else "留现字·其他", x[0], x[1], x[2], (ai_overwrite_hold(x[1], x[2], ai_basis_of_src(x[3]), same=eq, book=book) or "")[:80])
    for x in plan.get("already") or []:
        if str(x[3]).startswith("AI"):
            cnt["已一致"] = cnt.get("已一致", 0) + 1
    inplan = {r[0] for r in rows} | {x[0] for x in plan.get("already") or []}
    for a, v in sorted((ai or {}).items()):
        if a in inplan:
            continue
        cur = next((x for pg in char.get("pages") or [] for col in pg.get("columns") or [] for x in col.get("cells") or [] if x["a"] == a), {})
        why = next((m for m in notes if a in m), "人裁已有或前面别的闸（见 ai_stats）")
        cnt["未进计划"] = cnt.get("未进计划", 0) + 1
        rows.append([a, cur.get("u"), "未进计划", cur.get("c") or "", v[0], "", v[1], str(why)[:120]])
    head = "AI 段（演练）：" + "；".join(f"{k} {v}" for k, v in sorted(cnt.items())) if cnt else "AI 段（演练）：没有 AI 格进计划"
    head += f"；ai_stats {json.dumps(ai_stats, ensure_ascii=False)}"
    return head, rows


def reconcile_char_edits(doc: dict | None, apply: list[tuple], tag: str) -> tuple[dict | None, list[tuple], list[str], bool]:
    """人裁落字撞上 ``NNN.char-edits.json`` 已登记的手改格（GM4 12-03 全唐文 040／047「龯」撞 QTW 手改「鉞」，local_check F-OV-15 拦「清单过期」）：
    - 人裁（来源不是 AI）：人裁高于手改，同一提交把清单那条的 new 改成人裁字（同格多次改字合并成一条：old 取最早、new 取最新，F-OV-15 的规矩）；
      改完 new＝old 的去掉这条；
    - AI 裁定：手改高于 AI，这格不落（留在清单的手改字）。
    返回 (改后的清单（None＝清空了，删文件）, 剩下要落的 apply, 说明, 清单改没改)。``doc`` 为 None（没有清单）原样返回。"""
    if not doc or not doc.get("edits"):
        return doc, apply, [], False
    by = {e.get("anchor"): e for e in doc["edits"] if isinstance(e, dict)}
    keep, notes, changed = [], [], False
    drop: set[str] = set()
    for x in apply:
        a, _old, c, src = x[0], x[1], x[2], x[3]
        e = by.get(a)
        if e is None or e.get("new") == c:
            keep.append(x)
            continue
        if str(src).startswith("AI"):
            notes.append(f"AI 裁定 {a}「{c}」撞改字清单手改「{e.get('new')}」：手改高于 AI，不落")
            continue
        keep.append(x)
        changed = True
        if e.get("old") == c:
            drop.add(a)
            notes.append(f"人裁 {a}「{c}」＝改字清单原字：清单这条去掉")
        else:
            notes.append(f"人裁 {a}「{c}」覆盖改字清单手改「{e.get('new')}」：清单 new 跟改")
            e["new"] = c
            e["ref"] = (str(e.get("ref") or "") + f"；人裁「{c}」覆盖（{tag}）").lstrip("；")
    if not changed:
        return doc, keep, notes, False
    out = dict(doc)
    out["edits"] = [e for e in doc["edits"] if not (isinstance(e, dict) and e.get("anchor") in drop)]
    return (out if out["edits"] else None), keep, notes, True


def apply_edits(char: dict, edits: list[tuple]) -> dict:
    """返回改好的 char 副本（只改 edits 里的格；格序不变，核对位）。
    来源带 ``FIG_SRC`` 的是图片格人裁：写 □，去掉 lacuna／guess／guess_c／zi（不是阙文，也不是猜的字）。"""
    from .swap.overlay_edits import _set_char, verify
    import copy
    out = copy.deepcopy(char)
    by = _cells(out)
    for a, _old, c, *rest in edits:
        _set_char(by[a], c)
        if c == "□" and rest and FIG_SRC in str(rest[0]):
            for k in ("lacuna", "guess", "guess_c", "zi"):
                by[a].pop(k, None)
        elif c == "□" and rest and LACUNA_SRC in str(rest[0]):
            for k in ("guess", "guess_c", "zi"):
                by[a].pop(k, None)
            by[a]["lacuna"] = True
    verify(char, out, {e[0] for e in edits})
    return out


def _key(a: str):
    import re
    return tuple(int(p) if p.isdigit() else p for p in re.findall(r"\d+|\D+", a))


def vote_chars(draft_dir: Path) -> dict[str, tuple[str, str]]:
    """草稿里可写的定字票 {格: (字, 来源)}：``v=confirm`` 且带 ``shape``、不是无法识别字。"""
    out = {}
    f = Path(draft_dir) / "drafts.jsonl"
    if not f.exists():
        return out
    for ln in f.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        r = json.loads(ln)
        pl = r.get("payload") or r
        if (pl.get("v") or r.get("v")) != "confirm" or pl.get("unk"):
            continue
        c = pl.get("shape") or r.get("shape")
        a = r.get("a") or bare(r.get("id") or "")
        if c and a and c not in PLACEHOLDERS:
            out[bare(a)] = (c, "票")
    return out


def _vote_times(draft_dir: Path) -> dict[str, str]:
    """本轮票的投票时刻 ``{格: ISO}``（``cellvotes draft`` 写的 ``vote_ts.tsv``；没有这个文件＝空）。"""
    f = Path(draft_dir) / "vote_ts.tsv"
    if not f.exists():
        return {}
    return {bare(a): ts for a, ts in (ln.split("\t")[:2] for ln in f.read_text(encoding="utf-8").splitlines() if "\t" in ln)}


def _git_out(cwd, *args) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True).stdout.strip()


def vote_figures(draft_dir: Path) -> set[str]:
    """草稿里的图片格票 {格}：``v=figure`` 且不带 ``unk``（无法识别字另走 unk，不在这里落 □）。"""
    out = set()
    f = Path(draft_dir) / "drafts.jsonl"
    if not f.exists():
        return out
    for ln in f.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        r = json.loads(ln)
        pl = r.get("payload") or r
        if (pl.get("v") or r.get("v")) != "figure" or pl.get("unk") or r.get("unk"):
            continue
        a = r.get("a") or bare(r.get("id") or "")
        if a:
            out.add(bare(a))
    return out


def figure_want(cells: dict[str, str], figs: dict[str, dict], hc: dict[str, str]) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """本轮涉及的格（票、``--batch``）里，现行生效的最新无字人裁是图片格（``v=figure``、不带 unk）且没有更晚的定字人裁的：
    ``{格: ("□", "<来源>·图片格")}``。``figs`` 是 ``current_figures`` 的结果。其余无字人裁只出说明。"""
    want, notes = {}, []
    for k, src in cells.items():
        r = figs.get(k)
        if r is None or k in hc:
            continue
        if r.get("v") == "unrec" or (r.get("v") == "figure" and r.get("unk")):
            notes.append(f"{k} 现行人裁是无法识别字（unk={r.get('unk') or '无法识别'}），collect 不落，等重放")
        elif r.get("v") != "figure":
            notes.append(f"{k} 现行人裁是 {r.get('v')}（非字），collect 不落，等重放")
        elif r.get("unk"):
            notes.append(f"{k} 现行人裁是无法识别字（unk={r['unk']}），collect 不落，等重放")
        else:
            want[k] = ("□", f"{src}·{FIG_SRC}")
    return want, notes


def consistent_cells(draft_dir: Path) -> dict[str, str]:
    """草稿里因「与已有人裁 X 一致」跳过的票 {格: 那条人裁的事件 id}：用户在这张单上投过、人裁早已落库，
    book-text 却可能还没跟上（上一轮只落了票、等重放），条目也可能还开着（11-19 前 write 不结条目）。"""
    import re
    meta = Path(draft_dir) / "meta.json"
    if not meta.exists():
        return {}
    out = {}
    for a, why in json.loads(meta.read_text(encoding="utf-8")).get("skipped") or []:
        m = re.match(r"与已有人裁 (\S+) 一致", str(why))
        if m:
            out[bare(a)] = m[1]
    return out


AI_VIS_VERS = ("vis-o1", "src-1", "ctx-m1")

#: 纯文意字组缺省表（同 tools/dianjiao/context_pairs/缺省.tsv；那边读不到时用这份）
CONTEXT_PAIRS_DEFAULT = (("己", "已"), ("已", "巳"), ("己", "巳"), ("日", "曰"))   # 千干 12-12 起由 cv 登记表 qg 派生进 A 档，不写在缺省表
#: 放行闸挡下、notes 里点名缺 ai_notes 行的标记（调用方据此计数）
NO_NOTE_TAG = "缺 ai_notes 行"


#: 书 id → 混用字组登记表里的书名（cv wenyi.json 的 book 层／overrides 按书名）。别的书取不到名＝只用全书通用组。
_WENYI_NAMES_OLD = {"995ejelvk0": "全唐文", "988g3f0wsu": "史記", "99k3i35yww": "脉经", "96mid1ogzk": "殿本"}


class _WenyiBookNames:
    """书 id → 登记表书名：来自书性质 ``wenyi.registry_name``（行为 wenyi.book_name），不再写死（GM3 12-28）。
    性质表读不到时用改写前的四本（不是放宽，也不是收紧）。只读映射：get／[]／in／values／items。"""

    @staticmethod
    def _map() -> dict:
        try:
            from . import book_policy as _bp
            return {b: _bp.behavior(b)["wenyi.book_name"] for b in _bp.books_where("wenyi.book_name")}
        except (OSError, ValueError):
            return dict(_WENYI_NAMES_OLD)

    def get(self, k, default=None):
        return self._map().get(k, default)

    def __getitem__(self, k):
        return self._map()[k]

    def __contains__(self, k) -> bool:
        return k in self._map()

    def __iter__(self):
        return iter(self._map())

    def __len__(self) -> int:
        return len(self._map())

    def keys(self):
        return self._map().keys()

    def values(self):
        return self._map().values()

    def items(self):
        return self._map().items()


WENYI_BOOK_NAMES = _WenyiBookNames()


def _wenyi_scope(book: str | None, series: str | None):
    """(书名, 系列)：环境变量 GUJI_WENYI_BOOK／GUJI_WENYI_SERIES 优先，其次书 id 查 WENYI_BOOK_NAMES，书名原样也认。"""
    import os
    b = os.environ.get("GUJI_WENYI_BOOK") or (WENYI_BOOK_NAMES.get(book or "") or (book if book in WENYI_BOOK_NAMES.values() else None))
    return b, (os.environ.get("GUJI_WENYI_SERIES") or series or None)


def _derive_from_registry(m: dict[str, set[str]], book: str | None, series: str | None) -> None:
    """A 档表按 cv 混用字组登记表派生（混用字组 v3 第 5.1 节，12-05 Book 定）：
    登记表里本书 wenyi_kind=mixed 的组，组内两两成对并入；本书 wenyi_kind≠mixed（partial，如全唐文日曰覆盖）的组，
    组内的对从表里**减掉**（书表只加不减的例外，只对登记表里有的组生效）。cv 读不到时不动 m。"""
    try:
        from . import _cv
        groups = _cv.wenyi_groups_for(book, series)
    except Exception:  # noqa: BLE001
        return
    for v in groups.values():
        cs = sorted(set(v.get("chars") or ()))
        for i, a in enumerate(cs):
            for b in cs[i + 1:]:
                if v.get("wenyi_kind") == "mixed":
                    m.setdefault(a, set()).add(b)
                    m.setdefault(b, set()).add(a)
                else:
                    m.get(a, set()).discard(b)
                    m.get(b, set()).discard(a)


def context_pairs(book: str | None = None, series: str | None = None, vol=None) -> dict[str, set[str]]:
    """纯文意字组 {字: 对字集合}（放行 A 档）：读本仓 ``tools/dianjiao/context_pairs.py``（缺省表＋``GUJI_CONTEXT_PAIRS``／
    ``GUJI_PAIR_ATTRIBUTION``）；装包后没有 tools/ 就用 ``CONTEXT_PAIRS_DEFAULT``。再按 cv 混用字组登记表派生：
    加本书 mixed 组（如文渊阁戍戌），减本书 partial 组（如全唐文日曰）。不给 book 只按全书通用组。"""
    book, series = _wenyi_scope(book, series)
    m: dict[str, set[str]] = {}
    f = Path(__file__).resolve().parents[1] / "tools" / "dianjiao" / "context_pairs.py"
    from . import ai_hold_dir as _ahd
    try:
        f = _ahd.resolve(f)
    except _ahd.TablesUnavailable as e:        # 缺省表 CONTEXT_PAIRS_DEFAULT 比 tsv 窄＝偏严，只告警
        import sys
        print(f"⚠ {e}；纯文意字组改用内置缺省表（偏严）", file=sys.stderr)
    loaded = False
    if f.exists():
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("_guji_context_pairs", f)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)            # type: ignore[union-attr]
            m = mod.load(book=book)
            loaded = True
        except Exception:  # noqa: BLE001
            pass
    if not loaded:
        for a, b in CONTEXT_PAIRS_DEFAULT:
            m.setdefault(a, set()).add(b)
            m.setdefault(b, set()).add(a)
    import os
    if not os.environ.get("GUJI_CONTEXT_PAIRS"):          # 整表覆盖时不再叠登记表
        _derive_from_registry(m, book, series)
        from . import book_pairs as BP                    # 书层 seed_admit.pure_meaning_pairs 是单一真源（GM3 12-11，脉经千干）
        for a, b in BP.load(vol=vol).pure_list:
            m.setdefault(a, set()).add(b)
            m.setdefault(b, set()).add(a)
    return m


def collocation_conflict(ch: str, left: str, right: str) -> str | None:
    """前后字搭配硬检查（``tools/dianjiao/collocation_guard.conflict``）；装包后没有 tools/ 或读失败＝不检查（只拦不放，缺了不会多放）。"""
    global _COLLOC
    if _COLLOC is None:
        f = Path(__file__).resolve().parents[1] / "tools" / "dianjiao" / "collocation_guard.py"
        from . import ai_hold_dir as _ahd
        f = _ahd.resolve(f)           # 读不到＝抛 TablesUnavailable（不检查＝偏松，所以拒）
        _COLLOC = False       # 解析过了才记「没加载」，抛错时下次还会重试
        if f.exists():
            try:
                import importlib.util
                spec = importlib.util.spec_from_file_location("_guji_collocation_guard", f)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)            # type: ignore[union-attr]
                _COLLOC = mod.conflict
            except Exception:  # noqa: BLE001
                pass
    return _COLLOC(ch, left, right) if _COLLOC else None


_COLLOC = None


def carve_pairs_env(book: str | None = None, vol=None) -> dict[str, set[str]]:
    """按刻形记的字对表 {字: 对字集合}。来源（并集，只会多拦）：

    1. 书层配置 ``seed_admit.ref_carved_pairs``（数据目录 ``config/book_defaults.yaml``＋册 yaml，``book_pairs.load``；单一真源，GM3 12-11）；
    2. 环境变量 ``GUJI_CARVE_PAIRS``（冒号分隔多张 TSV）；
    3. 给了书名（``book``）时，``tools/dianjiao/carve_pairs/<书名>.tsv`` 也并进来（书名按 ``WENYI_BOOK_NAMES`` 或原样；GM2 12-22，
       GM3 同意：此前书层配置一读到、TSV 就被忽略，全唐文书层刻形表为空而 TSV 有 41 行，刻形守卫实际没生效）。不给书名（``carve_pairs_env()``）不读 TSV，同旧。
    不再「没设环境变量＝刻形守卫默认关」。读失败按空表并出声。"""
    import os
    from . import book_pairs as BP
    m: dict[str, set[str]] = {}
    bl = BP.load(vol=vol)
    for a, bs in bl.carve.items():
        m.setdefault(a, set()).update(bs)
    name = (WENYI_BOOK_NAMES.get(book or "") or book) if book else None
    tsv_env = os.environ.get("GUJI_CARVE_PAIRS")
    if not tsv_env and not name:
        return m
    f = Path(__file__).resolve().parents[1] / "tools" / "dianjiao" / "carve_pairs.py"
    from . import ai_hold_dir as _ahd
    f = _ahd.resolve(f)      # 读不到＝抛 TablesUnavailable：刻形守卫缺了偏松，不当空
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("_guji_carve_pairs", f)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)            # type: ignore[union-attr]
        extra = mod.load() if tsv_env else mod.load(book=name)
    except Exception as e:  # noqa: BLE001 —— 设了却读不到会悄悄关掉刻形守卫，所以必须出声
        import sys
        if tsv_env:
            print(f"⚠️ GUJI_CARVE_PAIRS 已设置但读不了刻形字对表（{type(e).__name__}: {e}），刻形守卫未生效", file=sys.stderr)
        return m
    for a, bs in extra.items():
        m.setdefault(a, set()).update(bs)
    return m


def near_group_mates() -> dict[str, set[str]]:
    """形近字组登记表里的「组友」{字: 同组其他字}（cv ``near_groups/v2.json`` 注册组里 registry.kind=near_form 的 chars，异体组 variant 与 p:* 单立对不算；读不到返回空，这时 G 档不生效）。"""
    try:
        from ._cv import near_registry_mod as NR
        m: dict[str, set[str]] = {}
        for g in NR.load().groups.values():
            if not g.registered or (g.raw.get("registry") or {}).get("kind", "near_form") != "near_form":
                continue
            mem = set(g.chars)
            for c in mem:
                m.setdefault(c, set()).update(mem - {c})
        return m
    except Exception:  # noqa: BLE001
        return {}


#: 第二个独立证据里，「看图路」认的提示词版本（AI 看图判字，不是只读上下文）
AI_VISION_VERS = ("vis-o1", "src-1")


def second_evidence(ruling: dict | None) -> str:
    """AI 判字有没有**第二个独立证据**（除了文意）：返回证据名（空串＝没有）。
    ①``vision``：裁定本身是看图路（``prompt_ver`` 在 ``AI_VISION_VERS``），或带 ``ev``／``evidence`` 记了 vision（看图路与上下文盲判路各自判、同字）；
    ②``search``：带检索出处（``ev`` 记了 search，或有 ``search``／``sources`` 字段，出处要点名具体书与页／卷）。
    机器首选字、整理本字另算，不在这里（它们是 ``release_tier`` 里的 B 档）。"""
    r = ruling or {}
    if r.get("prompt_ver") in AI_VISION_VERS:
        return "vision"
    ev = r.get("ev") or r.get("evidence") or []
    ev = [ev] if isinstance(ev, str) else list(ev)
    if "vision" in ev:
        return "vision"
    if "search" in ev or r.get("search") or r.get("sources"):
        return "search"
    return ""


NO_EVIDENCE_MARGIN = 0.01


def overturn_kind(ch: str, machine: str, ref: str, lib_margin: float | None, same=None) -> str:
    """放行报表里的「推翻机器首选」只数机器首选真有证据的格（GM3 12-13，旧任务 #5；**只改报数，不改放行口径**）。
    AI 字≠机器首选才谈推翻；字形库首位与第二名分差 <``NO_EVIDENCE_MARGIN``（0.01）时机器首选约等于掷硬币（千干 43 格分差中位约 0.003），
    返回 ``"no_evidence"``（机器无证据，不计入推翻）；分差不明（None）返回 ``"overturn_unknown_margin"``；否则 ``"overturn"``；AI 字就是机器首选返回空串。"""
    same = same or (lambda a, b: a == b)
    if not machine or same(ch, machine):
        return ""
    if lib_margin is None:
        return "overturn_unknown_margin"
    return "no_evidence" if lib_margin < NO_EVIDENCE_MARGIN else "overturn"


def vision_dissent(ch: str, ruling: dict | None, same=None) -> str:
    """图像读法与文意判字相反（SJ 12-10，T30 放行时发现，B 档闸挡不住）：返回不放的原因（空串＝无分歧）。
    B 档只比「文意字＝机器首选／整理本字」，机器首选与文意都可能顺着文意走，图上刻的却是形近的另一个字。
    裁定里带看图路的读法（``vis``＝{``reads``[{c,conf}…]（统一字段）／``c``字, ``conf``把握}，或 ``vis_c``／``vision_c`` 字）且与 AI 字不同（``same`` 不算同字）时，
    不论档位（纯文意组 A 除外，图上本就分不开）一律不放，留网站人审并写 ai_notes「图读 X、文意 Y」。
    看图路没跑（无此字段）不在这里管，由调用方按流程补跑。"""
    same = same or (lambda a, b: a == b)
    r = ruling or {}
    v = r.get("vis")
    c = (v.get("c") or v.get("char") or "") if isinstance(v, dict) else (v if isinstance(v, str) else "")
    if isinstance(v, dict) and v.get("reads"):         # 统一字段 vis.reads=[{c, conf}…]（GM3 12-13）：任一路读出与 AI 字不同的字就算相反
        c = next((x.get("c") for x in v["reads"] if isinstance(x, dict) and x.get("c") and not same(ch, x["c"])), c)
    c = c or r.get("vis_c") or r.get("vision_c") or ""
    if c and not same(ch, c):
        return f"看图读「{c}」与文意判字「{ch}」相反（两读不一致），留人审"
    # 反方向（SJ f8ece74）：放行字来自看图路，但文意路另有把握≥mid 的字——看图单独推翻文意，不放
    k = r.get("ctx_c") or r.get("ai_c") or ""
    kc = r.get("ctx_conf") or r.get("ai_conf") or ""
    if k and kc in ("high", "mid") and not same(ch, k):
        return f"文意路判「{k}」（{kc}）与放行字「{ch}」相反，看图单独推翻文意，留人审（疑抄误或误读）"
    return in_name_hold(ch, r)


def in_name_hold(ch: str, ruling: dict | None) -> str:
    """专名里的混用字不放（规则文档第 15 节）：裁定带 ``in_name`` 且不在书层 ``in_name_ok_words`` 白名单词内，返回不放的原因。
    各档都管，包括纯文意组 A 档（千干 12-12 起进 A 档，全唐文「安叔千」AI 判错；用户 12-12 同意人名一律留人审）。"""
    r = ruling or {}
    if r.get("in_name"):
        from . import book_pairs as BP
        cx = r.get("ctx") if isinstance(r.get("ctx"), dict) else {}
        if not BP.in_name_ok(ch, cx.get("left") or "", cx.get("right") or "", BP.load().ok_words):      # 书层 in_name_ok_words 白名单（规则文档第 22 节，须 Sheldon 批）
            return f"「{ch}」在人名／地名／书名里的形近字，看图与文意之争留人审"
    return ""


def release_tier(ch: str, machine: str, ref: str, pairs: dict[str, set[str]], same=None,
                 groups: dict[str, set[str]] | None = None, strict_mates: bool = False) -> str:
    """放行档位（GM3 12-03 按用户「要有第二个独立证据」重定）：
    ``B`` AI 字等于机器首选字或整理本字（两个来源一致，放）；
    ``A`` 纯文意组（己已巳、日曰；图上分不开，没有别的证据可比，按文意放）里 AI 字与机器首选或整理本字同组；
    ``G`` AI 字与机器首选或整理本字同属一个形近字组，但与二者都不同——AI 单独推翻两个来源，要有 ``second_evidence`` 才放；
    ``C`` 其余（组外），不放。"""
    same = same or (lambda a, b: a == b)
    if (machine and same(ch, machine)) or (ref and same(ch, ref)):
        return "B"
    if ch in pairs and (not strict_mates or (machine and machine in pairs[ch]) or (ref and ref in pairs[ch])):
        return "A"                       # 混用组（只按文意）里的字；不再要求与机器首选／整理本同组（用户 12-13；strict_mates 是 12-03 旧读法）
    gm = (near_group_mates() if groups is None else groups).get(ch, set())
    if gm and ((machine and machine in gm) or (ref and ref in gm)):
        return "G"
    return "C"


#: 文意中档放宽（QTW 12-10 金标回测 己已巳/千干于/予子于 两路同字、都不低：42/42、9/9 全对）；其余组样本不足不放
MID_RELAX_CHARS = frozenset("己已巳千干于予子")


def mid_relax_ok(ch, machine, ref, r, pairs, same=None, groups=None) -> bool:
    """文意中档放行：只限 己已巳／千干于／予子于；两路同字且 conf_ab 都在 high/mid；非专名、非两读皆通；
    官方提示词重判 ``n_same``≥4 次同字；与按刻形记字对无关（调用方另查）。缺任一条件＝False（缺省不放宽）。"""
    same = same or (lambda a, b: a == b)
    if ch not in MID_RELAX_CHARS or r.get("in_name") or r.get("both_read_ok"):
        return False
    ab, cab = r.get("ab"), r.get("conf_ab")
    if not (isinstance(ab, list) and len(ab) >= 2 and all(same(x, ch) for x in ab)):
        return False
    if not (isinstance(cab, list) and len(cab) >= 2 and all(x in ("high", "mid") for x in cab)):
        return False
    if int(r.get("n_same") or 0) < 4:
        return False
    return release_tier(ch, machine, ref, pairs, same, groups) in ("A", "B") and bool(r.get("mid_relax"))


_DIFF_HOLD_MSG = ("机器首选「{machine}」≠整理本「{ref}」且二者不同义、不同属一个形近字组：AI 取「{ch}」只是在两者里盲二选一，"
                  "金标回测（QTW 12-10）人裁机器 48%／参校 39%／都不是 14%，不放，留人看图")


def ref_diff_blind(machine: str, ref: str, same=None, pairs: dict[str, set[str]] | None = None,
                   groups: dict[str, set[str]] | None = None) -> bool:
    """机器首选≠整理本字、二者不同义、也不同属一个形近字组／纯文意组 → True（ref_ocr_diff 的盲二选一局面）。
    与 open_guji_cv ``groups/release_gate.ref_diff_blind`` 同一份逻辑（cv db853be，Sheldon 12-10）；改一边必须同改另一边。
    机器或整理本任一为空不算（ref_gap／无参校另有口径）。"""
    same = same or (lambda a, b: a == b)
    if not machine or not ref or same(machine, ref):
        return False
    pairs = context_pairs() if pairs is None else pairs
    if ref in pairs.get(machine, ()) or machine in pairs.get(ref, ()):
        return False
    gm = (near_group_mates() if groups is None else groups).get(machine, set())
    return ref not in gm


def _tier_relaxed(ch: str, machine: str, same, ref_tier: str) -> bool:
    """参校本质量档放宽（GM4 规则文档 21.6；cv ae6a5da 同逻辑，改一边必须同改另一边）：high／mid 档 AI 字＝机器首选时不要求参校字作证；
    取参校字、very_high（缺省）一律不放。只放宽 diff_hold 里取机器首选这一支。书层键 seed_admit.ref_quality_tier。"""
    return ref_tier in ("high", "mid") and bool(machine) and same(ch, machine)


# 机器首选质量差、ref_gap 里 AI 推翻机器首选多半是对的书：不套 ref_gap 推翻硬拦（SJ 12-15：史記 24 格看图抽样 AI 对 17、机器首选 0 对；
# 全唐文人裁回放则 6/6 错，所以不能一刀切）。12-27 起由书性质 machine.top_quality=差 ＋规则 R-ref-gap-overturn-ok 推出（原写死「史記」）；
# （12-28 删了环境变量 GUJI_REF_GAP_OVERTURN_OK_BOOKS：加书改书性质表 ref_gap.overturn_ok，旧变量设着报错。）
def _overturn_ok_books() -> set:
    try:
        from . import book_policy
        ids = set(book_policy.books_where("ref_gap.overturn_ok"))
        nm = {n for n, i in book_policy.names().items() if i in ids}
        return ids | nm
    except (OSError, ValueError):
        return {"988g3f0wsu", "史記"}     # 性质表读不到：保持改写前的行为（不是放宽，也不是收紧）


def ref_gap_overturn_hold_for(book: str | None) -> bool:
    from .retired_env import reject as _reject_env
    _reject_env("GUJI_REF_GAP_OVERTURN_OK_BOOKS", "书性质表 ref_gap.overturn_ok（config/book_traits.json）")
    ok = _overturn_ok_books()
    name = _wenyi_scope(book, None)[0]      # 环境变量 GUJI_WENYI_BOOK（书名）也认，ctx_ruling 路径没传 book 时靠它
    return (book or "") not in ok and (name or "") not in ok


_LABEL_CACHE: dict = {}


def pack_labels_of(book: str, vol: str) -> list[str]:
    """这册各个包名（1／01／001 写法）下现行 main 包的标签（R2 main 指针，不下载包）；读不到＝空表。
    同一册可能有几个包名（全唐文 01–05 是只剩旧标签的 0 页旧包，现行包是 001–005），所以返回全部，登记标签是其中之一才算对得上。同进程同册只读一次。"""
    k = (book, vol)
    if k in _LABEL_CACHE:
        return _LABEL_CACHE[k]
    out: list[str] = []
    try:
        from .datastore.packs import main_label
        for cand in dict.fromkeys((vol, vol.zfill(2), vol.zfill(3))):
            lab = main_label(cand, ws=book)
            if lab:
                out.append(lab)
    except Exception:  # noqa: BLE001
        out = []
    _LABEL_CACHE[k] = out
    return out


def _label_stale(book: str, ent: dict, vol: str) -> bool:
    """登记记了 packs 的册：登记的 packs[册].label 不在现行各包名的 main 标签里、读不到、或这册没记 packs → 过期（从严）。登记没记 packs 的书不核。"""
    packs = ent.get("packs")
    if not packs:
        return False
    pk = packs.get(vol)
    return not pk or pk.get("label") not in pack_labels_of(book, vol)


#: manager 从这个版本起，新标的 main 指针必须带摘要（digests）；更早的指针走旧路径（按标签核）。CV0 12-28：新版发出后没带摘要的新指针一律从严。
REF_DIGEST_FROM = (0, 8, 206)
_REF_STATE: dict = {}
UNCHECKED: dict = {"n": 0}      # 读不到 main 指针／manifest 的次数（夜跑报「未检」，不静默；GM4 12-28）


def _ver(v) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split(".")[:3])
    except ValueError:
        return (0, 0, 0)


def _ref_state(book: str, vol: str):
    """这册现行 main 包的参校覆盖指纹状态（0.8.206，方案 domain/GM/GM3/参校登记）。→ (状态, 页表, 底本集合)：
    ``old``＝main 指针是 0.8.206 之前标的、没有摘要（走旧路径：按标签核）；
    ``ok``＝指针带摘要、manifest 里的 ref_cover 摘要与之一致，页表＝{页: [低参校, 底本指纹, 锚定]}；
    ``strict``＝其余（指针读不出（重试一次）、新指针没摘要、manifest 读不出或没 ref_cover、摘要对不上）→ 该册从严。按（书, 册）进程内缓存。"""
    k = (book, vol)
    if k in _REF_STATE:
        return _REF_STATE[k]
    from .datastore import packs as PK
    out = ("strict", None, None)
    try:
        for cand in dict.fromkeys((vol, vol.zfill(2), vol.zfill(3))):
            rec = None
            for _ in range(2):          # 读失败先重试一次
                try:
                    rec = PK.main_record(cand, ws=book)
                    break
                except Exception:  # noqa: BLE001
                    rec = None
            if rec:
                dg = rec.get("digests")
                if dg and any(v is None for v in dg.values()):      # 部分存包：有的步没进包，摘要写了 None＝没核，从严
                    out = ("strict", None, None)
                    break
                if not dg:
                    out = ("old", None, None) if _ver(rec.get("manager_version")) < REF_DIGEST_FROM else ("strict", None, None)
                else:
                    rc = (PK.pack_manifest(cand, rec["label"], ws=book) or {}).get("ref_cover") or {}
                    if rc.get("v") == rec.get("digests_v") and rc.get("digests") == dg and rc.get("pages"):
                        out = ("ok", rc["pages"], set(rc.get("corp") or []))
                break
        else:
            UNCHECKED["n"] += 1
    except Exception:  # noqa: BLE001
        UNCHECKED["n"] += 1
    _REF_STATE[k] = out
    return out


def _page_untrusted(book: str, ent: dict, vol: str, page: int) -> bool:
    """这页的参校登记现在能不能信（True＝不能，从严）。登记没记 packs 的书不核。
    有摘要的 main 包：按页认——页在包的 ref_cover 里是有参校（非低）、该页参校底本指纹在登记这册记的 corp（接受的底本集合）里才信，
    底本或对位变了的页从严，同册没变的页照认；没有摘要的旧指针：按标签核（旧路径）。
    登记里书或册带 ``hold``（如「待盲看」：错率还没量出来）＝这书／这册先不认，一律从严；去掉标才认（不按书名写死，GM4 12-28）。"""
    if ent.get("hold") or ((ent.get("packs") or {}).get(vol) or {}).get("hold"):
        return True
    if not ent.get("packs"):
        return False
    pk = ent["packs"].get(vol)
    if not pk:
        return True
    st, pages, corp = _ref_state(book, vol)
    if st == "old":
        return _label_stale(book, ent, vol)
    if st != "ok":
        return True
    row = pages.get(str(page))
    accepted = set(pk.get("corp") or [])
    return not row or row[0] != 0 or not accepted or row[1] not in accepted


def no_ref_seg_cell(book: str, cell_id: str, today: str | None = None, products=None) -> bool:
    """整理本为空的格是不是按「无参校段」从严放（AI放行规则第 24 节）。调用方先判整理本为空；有整理本字的格不走这里。
    ``book`` 是工作区 id（书 id），``cell_id`` 是格号 ``册:页:列:格``（不带书）。查 ``config/ref_coverage.json``（参校覆盖审计登记）：
    **只有落在 has_ref（量过且确有整理本对位的册／页）且不在 no_ref（人核过无参校）才不从严（返回 False）**，其余一律从严（True）：
    没登记的书、册页没量到、登记过期、文件读不出／JSON 坏／不是对象、格号对不上格式、不知道书。
    ``effective`` 日之前返回 False（过渡期，缺省即生效）。
    ``products``（本机产物根，0.8.199）给了就核指纹：登记里这册的页分类指纹 ``packs[册].sig`` 和产物里现算的对不上（或这册产物读不到对位数据）＝
    登记对不上现包，按过期从严；一样＝页对位没变，换了包也当有效。登记没记 packs 的册不核。"""
    import json
    import time
    today = today or time.strftime("%Y-%m-%d")
    try:
        d = json.loads((Path(__file__).parent / "config" / "ref_coverage.json").read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            return True
        if (d.get("effective") or "") > today:
            return False
        parts = (cell_id or "").split(":")
        if len(parts) < 3 or not book or not parts[1].isdigit():
            return True
        vol, page = parts[0].lstrip("0") or "0", int(parts[1])
        ent = (d.get("books") or {}).get(book)
        if not ent or (ent.get("expires") or "") < today:
            return True

        pk = (ent.get("packs") or {}).get(vol)
        if _page_untrusted(book, ent, vol, page):   # 现行 main 包对不上登记（旧指针按标签、新指针按页的摘要＋底本）：从严（GM4 12-28）；不下载包
            return True
        if products is not None and ent.get("packs"):
            from .ref_cover import sig_in_products
            if not pk or sig_in_products(products, parts[0]) != pk.get("sig"):
                return True

        def hit(rs) -> bool:
            for rg in rs or []:
                lo_hi = rg.get("pages") or []
                if (str(rg.get("vol", "")).lstrip("0") or "0") == vol and len(lo_hi) == 2 and lo_hi[0] <= page <= lo_hi[1]:
                    return True
            return False
        return hit(ent.get("no_ref")) or not hit(ent.get("has_ref"))
    except (OSError, ValueError, TypeError, AttributeError):
        return True


#: 因无参校段规则不放行的固定原因码（gate 原因的开头；ctx_ruling 事件另写 gate_code="no_ref_seg"，每晚指标按它数）
NO_REF_SEG_CODE = "[no_ref_seg] "


def registered_no_ref_page(book: str, cell_id: str, today: str | None = None) -> bool:
    """这格在**登记了的**无参校页吗（ref_coverage.json：书已登记、未过期，页在 no_ref 或不在 has_ref）。
    和 ``no_ref_seg_cell`` 的区别：没登记／过期／读不出一律 False（维持现状，不当无参校；登记要经量过的核对，不能因为没登记就换口径）。
    给 wenyi_batch prep 决定要不要跳过「邻字和整理本相同率」这道对整理本的闸用（SGW 12-28）。"""
    import json
    import time
    today = today or time.strftime("%Y-%m-%d")
    try:
        d = json.loads((Path(__file__).parent / "config" / "ref_coverage.json").read_text(encoding="utf-8"))
        parts = (cell_id or "").split(":")
        ent = (d.get("books") or {}).get(book) if isinstance(d, dict) else None
        if not ent or (ent.get("expires") or "") < today or len(parts) < 3 or not parts[1].isdigit():
            return False
        vol, page = parts[0].lstrip("0") or "0", int(parts[1])
        def hit(rs):
            return any((str(rg.get("vol", "")).lstrip("0") or "0") == vol and len(rg.get("pages") or []) == 2
                       and rg["pages"][0] <= page <= rg["pages"][1] for rg in rs or [])
        return hit(ent.get("no_ref")) or not hit(ent.get("has_ref")) or _page_untrusted(book, ent, vol, page)     # 现行 main 包对不上登记：按无参校页处理（GM4 12-28）
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return False


def release_gate(ch: str, machine: str, ref: str, ruling: dict | None, pairs: dict[str, set[str]],
                 same=None, carve: dict[str, set[str]] | None = None,
                 groups: dict[str, set[str]] | None = None, ctx: tuple[str, str] | None = None,
                 ref_coord: str = "", coord_agree: tuple[int, int] | None = None,
                 lib1: tuple[str, float, float] | None = None, diff_hold: bool = False, ref_tier: str = "very_high",
                 ref_gap_overturn_hold: bool = True,
                 zi: tuple[str, float, float] | None = None, strict: bool = False, no_ref_seg: bool = False) -> str | None:
    """AI 放行闸（用户 12-13 改口径：**高置信即放，不要第二证据**；中置信要 ≥1 个其他证据；低置信不放；硬拦项不论置信度都拦。
    各档定义见 guji-agent ``3a放行规则-各档定义.md``。``strict=True`` 走 12-03 旧口径（G 档须看图／检索、C 组外不放、A 须同组、B 受 diff_hold 约束），
    给字形库改字（``ops/glyph_audit_ai``）这类不是 3a 文意判字的路径用，那里没有改口径。下面 docstring 是 12-03 旧口径的细节，K／L／zi 旁路仍有效。）
    旧：AI 放行闸（用户 12-03 定「放行要有第二个独立证据」；manager wiki「文意判字标点专名合并判定」5a）。返回不放的原因，放行返回 None。

    前提：两次独立判断一致且都高置信（``conf=high``；带 ``ab``／``conf_ab`` 的两路须同字且都 high）。再按档位（``release_tier``）：
    B（等于机器首选或整理本字）放；A（纯文意组）放；G（形近字组内、但与二者都不同）须有第二个独立证据（看图路或检索出处，
    ``second_evidence``）才放，没有就留网站人审；C（组外）不放。
    任何档（A 除外）与按刻形记的字对（全唐文，``carve``，缺省读 ``GUJI_CARVE_PAIRS``）构成一对都不放。
    ``same``：同字判法（``charnorm.CharNorm.same``，宫／宮 算同字；码位表归一的字算同字）；不给按字面比。
    ``ctx``：(前文, 后文)，缺省取裁定里的 ``ctx``；给得到就先过前后字搭配硬检查（``tools/dianjiao/collocation_guard``：干支、千干词例、日曰，**只拦不放**）。
    ``ref_coord`` / ``coord_agree``（K 档，GM3 12-10，全唐文 061–120 千干/于子 144 格 ref_gap）：包里没有对位整理本字（``ref`` 空）但坐标对位页（coord）钉了整理本字时，
    AI 字＝``ref_coord`` 且 coord 可信才放。可信判据 ``coord_agree=(k, n)``：本格前后各 2 格（共 n≤4 个邻格）里，coord 整理本字与已定字（机器首选／已放行）相同的有 k 个，须 n≥4 且 k≥3；
    不给 ``coord_agree`` 就不放。
    ``lib1``（L 档，QTW 12-10，「欽定全唐文卷…目錄」页的全／定／制／康）：``(库首位字, cov, 与第二名的分差)``。整理本无字（整页锚不上，A5）、机器首选空时，
    领先第二名 ≥0.05 且 cov ≥0.99 时字形库一路就放（不要求 AI 高把握，Sheldon 12-10：人名、目录页文意判不了）；cov ≥0.992、领先 ≥0.03 时 AI 两路高把握同字也放——字形库本来就认定是这个字，只是被「形近字表伙伴」把 same 降成了 unsure。刻形字对照旧不放。
    AI 字≠机器首选时 coord 整理本字就是与 AI 一致的第二来源（等同 B 档里「＝整理本字」），不另要看图。刻形字对照旧不放。"""
    same = same or (lambda a, b: a == b)
    carve = carve_pairs_env() if carve is None else carve
    r = ruling or {}
    if r.get("pick2") or r.get("src") == "pick2":
        # 二选一盲读（QTW 12-10 金标回测 569 格错 2 格 异体；史記 4 格与文意相反）：答案按构造必在 机器首选／整理本 之中，必落 B 档，
        # 但它不是独立于二者的证据——不得走放行，一律留网站二选一卡人审
        return "二选一盲读的答案按构造在机器首选／整理本之中，不算第二个独立证据，留人审（二选一卡）"
    if r.get("release") == "carved" or r.get("basis") == "carved_form":     # 刻形通道（12-23，SJ 演练：库首位＝刻形的格被二选一拦下）：库首位＝看图＝写入字才放，其余硬拦不适用
        from .release_write_guard import carved_form_problem
        return carved_form_problem({**r, "shape": ch})
    if r.get("basis") == "blind2":            # 两路盲看通道（GM3 12-23 乙类）：四样齐（两路读字＝写入字、答案文件＋封存 sha256、对照全对、批在名单）才放
        from .release_write_guard import blind2_problem
        return blind2_problem({**r, "shape": ch})
    if r.get("release") == "majority":        # M 档（混用字组 v3 第 10.2 节）：独立于 A/B/G/C，不看把握高低，自己的入档条件
        why = majority_gate(ch, r, ctx)
        if why:
            return why
        # M 档提前返回不走下面的看图相反／刻形字对，这里补上（GM3 12-22）：裁定带的看图读法与多数字相反、或多数字与机器首选／整理本字／该格另一候选是按刻形记的字对，都不放
        why = vision_dissent(ch, r, same)
        if why:
            return why
        others = {x for x in (machine, ref, *(r.get("cand") or "")) if x and not same(x, ch)}
        if carve.get(ch, set()) & others:
            return f"「{ch}」与「{'、'.join(sorted(carve[ch] & others))}」是按刻形记的字对，不放（留人看图）"
        from .feedback.majority import registry_variant_pairs
        vp = registry_variant_pairs()
        vh = sorted(x for x in others if frozenset((ch, x)) in vp)
        if vh:
            return f"「{ch}」与「{'、'.join(vh)}」互为异体、字形不同，须看图，不放"
        return None
    # 无参校段（Sheldon 12-18，AI放行规则第 24 节）：参校本源缺叶或未声明的成片无文本锚（R04，或同段成片 R02/P02）按没有参校本来：
    # 坐标猜的参校字不是证据，整理本字不认 E1、K 档 coord 邻格不认、ref_gap 高置信也放不适用；高置信另要 E1′（AI 字＝机器首选）或 E2（看图）
    nrs = bool(no_ref_seg or r.get("no_ref_seg")) and not strict
    if nrs:
        ref, ref_coord, coord_agree = "", "", None
    if ctx is None and isinstance(r.get("ctx"), dict):
        ctx = (r["ctx"].get("left") or "", r["ctx"].get("right") or "")
    if ctx is not None:
        why = collocation_conflict(ch, ctx[0], ctx[1])
        if why:
            return f"与前后字搭配矛盾：{why}，留人审"
    if not ref and not machine and lib1 and same(ch, lib1[0]) and lib1[1] >= 0.99 and lib1[2] >= 0.05 \
            and not (carve and carve.get(ch, set()) & {x for x in (ref_coord,) if x}):
        return None      # L 档（Sheldon 12-10）：整理本缺位、机器首选空、库首位 cov≥0.99 且领先≥0.05，字形库一路就够，不要求 AI 高把握（人名、目录页判不了文意）
    # 简繁硬拦（R05 ref_simplified，CV4 12-17，GM3 评审）：与 cv seed_admit.ref_simplified_veto 同一份清单同一个判法（charnorm），改一边必须同改另一边
    from .charnorm import ref_simplified_hold
    why = ref_simplified_hold(ch, ref, machine, same=same, vision=bool(r.get("prompt_ver") in AI_VISION_VERS or "vision" in ([r.get("ev")] if isinstance(r.get("ev"), str) else list(r.get("ev") or r.get("evidence") or []))))
    if why:
        return why
    relax = mid_relax_ok(ch, machine, ref, r, pairs, same, groups)      # 中档放宽只放宽「都 high」，其余闸照过
    conf = r.get("conf")
    if conf not in ("high", "mid", "low") and not relax:
        return f"把握 {conf}"
    if strict and conf not in ("high",) and not relax:
        return f"把握 {conf}"
    ab, cab = r.get("ab"), r.get("conf_ab")
    if ab is not None or cab is not None:
        if not (isinstance(ab, list) and len(ab) >= 2 and all(same(x, ch) for x in ab)):
            return f"两路判字不一致（{ab}）"
        if not (isinstance(cab, list) and len(cab) >= 2):
            return f"两路把握记录不全（{cab}）"
    # 置信度（用户 12-13）：high＝两路同字且都 high，不要第二证据；mid＝都不低但不全 high，要 ≥1 个其他证据；low＝任一路 low 或只有一路低，要 ≥2 个
    high = conf == "high" and (cab is None or all(x == "high" for x in cab))
    low = conf == "low" or (isinstance(cab, list) and "low" in cab)
    if strict and not high:
        return f"两路不都是高把握（{cab}）" if cab else f"把握 {conf}"
    tier = release_tier(ch, machine, ref, pairs, same, groups, strict_mates=strict)
    # 硬拦项（不论置信度）：看图相反、专名、刻形字对
    if tier != "A":
        why = vision_dissent(ch, r, same)
        if why:
            return why
    else:
        why = in_name_hold(ch, r)          # A 档不看图，但专名里的混用字照样留人审（第 15 节）
        if why:
            return why
    if tier != "A" and carve and carve.get(ch, set()) & {x for x in (machine, ref) if x}:
        return f"「{ch}」与机器首选「{machine}」／整理本「{ref}」是按刻形记的字对，不放（留人看图）"
    if strict:
        # 旁路证据（12-03 旧读法）：K（coord 整理本）、Kanripo 刻形描述、L（库首位）
        if not ref and ref_coord and same(ch, ref_coord):
            if carve and carve.get(ch, set()) & {x for x in (machine, ref_coord) if x}:
                return f"「{ch}」与机器首选「{machine}」／coord 整理本「{ref_coord}」是按刻形记的字对，不放（留人看图）"
            if coord_agree and coord_agree[1] >= 4 and coord_agree[0] >= 3:
                return None
            if tier not in ("A", "B"):
                return f"coord 整理本字「{ref_coord}」没有邻格佐证（{coord_agree}，须 ≥3/4），ref_gap 留人审"
        if zi and same(ch, zi[0]) and zi[1] >= 0.5 and zi[2] >= 0.2:
            return None                      # Kanripo ``:zi[IDS]``；刻形字对已在上面拦过
        if not ref and not machine and lib1 and same(ch, lib1[0]) and lib1[1] >= 0.992 and lib1[2] >= 0.03:
            return None                      # L 档：库首位同字且遥遥领先，整理本缺位
        return _strict_tail(ch, machine, ref, r, tier, pairs, same, groups, diff_hold, ref_tier)
    # 新口径（用户 12-13）：高置信过硬拦项就放（含 ref_gap），不要证据；中置信要 ≥1 个、低置信要 ≥2 个其他证据
    # diff_hold（机器≠参校的盲二选一）任何置信度都拦（用户 12-13 晚定）；只有参校质量档放宽（AI 字＝机器首选、参校本 high／mid）可过
    if tier == "B" and diff_hold and ref_diff_blind(machine, ref, same, pairs, groups) and not _tier_relaxed(ch, machine, same, ref_tier):
        return _DIFF_HOLD_MSG.format(ch=ch, machine=machine, ref=ref)
    # ref_gap 推翻机器首选一律不放（GM3 12-15）：全唐文 241 格人裁回放，两路高置信同字放 33 格，AI＝机器首选 27 格 0 错，
    # 推翻机器首选 6 格全错（刻形字对、文意给通行字）；混用字组（A 档）按文意判，不在此限
    if ref_gap_overturn_hold and tier != "A" and not ref and machine and not same(ch, machine) \
            and not (ref_coord and same(ch, ref_coord) and coord_agree and coord_agree[1] >= 4 and coord_agree[0] >= 3):   # K 档（coord 整理本字有邻格佐证）不在此限
        return (f"整理本无字且 AI 字「{ch}」推翻机器首选「{machine}」（ref_gap 回放 6/6 错，12-15），留人审")
    if nrs and tier != "A":
        evs0 = release_evidence(ch, machine, "", r, tier, pairs, same, groups, carve, "", None, lib1, zi, diff_hold, ref_tier)
        if high and "E1机器首选或整理本一致" not in evs0:      # E2 看图自 12-24（§22）起不算依据，无参校段只认 E1′
            return (f"{NO_REF_SEG_CODE}无参校段（Sheldon 12-18）：高置信也要 AI 字＝机器首选「{machine or '空'}」（E1′，12-24 起看图路不算），"
                    f"整理本字／坐标猜的参校字不算证据，留人审")
    if high:
        return None
    if relax:
        return None
    evs = release_evidence(ch, machine, ref, r, tier, pairs, same, groups, carve, ref_coord, coord_agree, lib1, zi, diff_hold, ref_tier)
    need = 2 if low else 1
    if len(evs) >= need:
        return None
    if tier == "B" and diff_hold and ref_diff_blind(machine, ref, same, pairs, groups) and not _tier_relaxed(ch, machine, same, ref_tier):
        return _DIFF_HOLD_MSG.format(ch=ch, machine=machine, ref=ref)
    grade = "低" if low else "中"
    return (f"{grade}置信（{cab or conf}）要 ≥{need} 个其他证据，只有 {len(evs)} 个（{'、'.join(evs) or '无'}）；"
            f"机器首选「{machine or '空'}」、整理本「{ref or '空'}」、看图路、检索出处、coord、库首位、Kanripo 不够支持「{ch}」，留人审")


def release_evidence(ch, machine, ref, r, tier, pairs, same, groups, carve, ref_coord="", coord_agree=None, lib1=None, zi=None,
                     diff_hold=False, ref_tier="very_high") -> list[str]:
    """中低置信放行要数的「其他证据」（用户 12-13，3a 各档定义页第四节 E1–E6）：返回命中的证据名列表。
    E1 AI 字＝机器首选或整理本字（机器≠整理本且不同义不同组的盲二选一不算，参校质量档放宽照旧）；E2 看图路；E3 检索出处（推翻机器首选的只认看图路）；
    E4 coord 整理本字＝AI 字且邻格佐证 ≥3/4；E5 字形库首位 cov≥0.992 领先≥0.03（整理本、机器首选都空）；E6 Kanripo ``:zi`` IDS 相似≥0.5 领先≥0.2。"""
    evs: list[str] = []
    if tier == "B" and not (diff_hold and ref_diff_blind(machine, ref, same, pairs, groups) and not _tier_relaxed(ch, machine, same, ref_tier)):
        evs.append("E1机器首选或整理本一致")
    overturn = bool(machine) and not same(ch, machine) and (not ref or same(ref, machine))
    vis = r.get("prompt_ver") in AI_VISION_VERS or "vision" in ([r.get("ev")] if isinstance(r.get("ev"), str) else list(r.get("ev") or r.get("evidence") or []))
    sea = bool(r.get("search") or r.get("sources") or "search" in ([r.get("ev")] if isinstance(r.get("ev"), str) else list(r.get("ev") or [])))
    if vis:
        evs.append("E2看图路")
    if sea and not overturn:
        evs.append("E3检索出处")
    if not ref and ref_coord and same(ch, ref_coord) and coord_agree and coord_agree[1] >= 4 and coord_agree[0] >= 3 \
            and not (carve and carve.get(ch, set()) & {x for x in (machine, ref_coord) if x}):
        evs.append("E4coord整理本")
    if not ref and not machine and lib1 and same(ch, lib1[0]) and lib1[1] >= 0.992 and lib1[2] >= 0.03:
        evs.append("E5字形库首位")
    if zi and same(ch, zi[0]) and zi[1] >= 0.5 and zi[2] >= 0.2:
        evs.append("E6Kanripo")
    return evs

def _strict_tail(ch, machine, ref, r, tier, pairs, same, groups, diff_hold, ref_tier):
    """12-03 旧口径的收尾（B 受 diff_hold；A 放；G 须看图／检索；C 不放）。"""
    if tier == "B" and diff_hold and ref_diff_blind(machine, ref, same, pairs, groups) and not _tier_relaxed(ch, machine, same, ref_tier):
        return _DIFF_HOLD_MSG.format(ch=ch, machine=machine, ref=ref)
    if tier in ("A", "B"):
        return None
    if tier == "G":
        ev = second_evidence(r)
        overturn = bool(machine) and not same(ch, machine) and (not ref or same(ref, machine))
        if ev and not (overturn and ev != "vision"):
            return None
        if ev:
            return (f"AI 字「{ch}」推翻了机器首选「{machine}」（整理本{'无字' if not ref else '同机器首选'}），"
                    f"这一类只认看图路作第二证据，检索出处不够，留人审")
        return (f"AI 字「{ch}」与机器首选「{machine or '空'}」、整理本「{ref or '空'}」同属形近字组但与二者都不同，"
                f"AI 单独推翻两个来源，没有第二个独立证据（看图路或检索出处），留人审")
    if not ref:
        return f"整理本无字且 AI 字不是机器首选「{machine or '空'}」（ref_gap）"
    return f"AI 字既不是机器首选「{machine or '空'}」也不是整理本字「{ref}」，与二者也不同属一个形近字组"


def majority_gate(ch: str, r: dict, ctx: tuple[str, str] | None = None) -> str | None:
    """「文意多数」档（M 档，混用字组规则 v3 第 10.2 节，用户 12-04 批；GM3 12-06 并入 release_gate）：返回不能入档的原因，可入档返回 None。

    入档条件：①``r["group"]`` 是授权多数票的组（``feedback.majority.GROUPS``，现只有 jys 己已巳）且 ``ch`` 在组内；
    ②``r["votes"]``（{字: 票数}，逐码位不折叠）合计 ≥3 次独立判断（可用 ``n_trials`` 补空票数），``ch`` 独占第一且全部一致（12-23 起不取 2:1 多数）；
    ③前后字搭配硬检查不矛盾（只拦）。M 档**不是放行**：事件 ``admit_ok=false``、``low_conf=true``，不进 A 档放行数、覆盖率、金标；
    人裁、已有 AI 钉的格不盖由写入器（``feedback.majority.plan``）管。"""
    from .feedback.majority import GROUPS, MIN_FRAC, MIN_TRIALS
    g = r.get("group")
    if g not in GROUPS:
        return f"组 {g!r} 没有多数票授权（只有 {list(GROUPS)}）"
    if ch not in GROUPS[g]:
        return f"多数字「{ch}」不在组 {g}（{GROUPS[g]}）内"
    votes = r.get("votes") or {}
    n = max(int(r.get("n_trials") or 0), sum(int(v) for v in votes.values()))
    if n < MIN_TRIALS:
        return f"独立判断只有 {n} 次，不足 {MIN_TRIALS}"
    k = int(votes.get(ch) or 0)
    if any(int(v) >= k for c, v in votes.items() if c != ch):
        return f"「{ch}」{k}/{n} 票不是独占第一"
    if k / n < MIN_FRAC - 1e-9:
        return f"「{ch}」{k}/{n} 票有分歧（须全部一致）"
    if ctx is None and isinstance(r.get("ctx"), dict):
        ctx = (r["ctx"].get("left") or "", r["ctx"].get("right") or "")
    if ctx is not None:
        why = collocation_conflict(ch, ctx[0], ctx[1])
        if why:
            return f"与前后字搭配矛盾：{why}，留人审"
    return None


def coord_agree_of(neigh: list[tuple[str, str]], same=None) -> tuple[int, int]:
    """K 档邻格佐证（规则文档第 17 节）：``neigh`` 是本格前后各 2 格的 (coord 整理本字, 已定字)，→ (相同个数 k, 邻格数 n)。缺字的邻格不计入 n。"""
    same = same or (lambda a, b: a == b)
    ok = [(c, d) for c, d in neigh if c and d]
    return sum(1 for c, d in ok if same(c, d)), len(ok)


def admit_gate(ch: str, machine: str, ref: str, ruling: dict | None, same=None, book: str | None = None,
               ref_coord: str = "", coord_agree: tuple[int, int] | None = None,
               ref_tier: str = "very_high", no_ref_seg: bool = False) -> str | None:
    """写裁定事件时给 ``admit_ok`` 用的闸（用户 12-03 定：所有写放行标记的路径都过同一个闸）。

    返回不放的原因（该写 ``admit_ok=false``、``gate`` 记原因），放行返回 None。包装 ``release_gate``，
    纯文意组、刻形字对、近形字组都按落库端同一份读法取；夹注半格（格号以 a/b 结尾）这里不管，由落库端按序列定字处理。"""
    return release_gate(ch, machine or "", ref or "", ruling, context_pairs(book), same, carve_pairs_env(book=book), None,
                        ref_coord=ref_coord, coord_agree=coord_agree, diff_hold=True, ref_tier=ref_tier,
                        ref_gap_overturn_hold=ref_gap_overturn_hold_for(book), no_ref_seg=no_ref_seg)


def _notes_index(store, book: str) -> dict | None:
    """这册的 ai_notes（``<feedback>/notes/<册>.jsonl``，册名 vol 前缀／前导 0 不计）；读不到返回 None（不核）。"""
    try:
        from .review.dian_trace import load_notes, norm_vol
        d = Path(store.log.root) / "notes"
    except Exception:  # noqa: BLE001
        return None
    idx: dict = {}
    if d.is_dir():
        for f in sorted(d.glob("*.jsonl")):
            if norm_vol(f.stem) == norm_vol(book):
                try:
                    idx.update(load_notes(f))
                except (OSError, ValueError):
                    continue
    return idx


def _has_note(idx: dict, book: str, cid: str, u) -> bool:
    from .review.dian_trace import norm_vol
    if u is not None:
        try:
            if ("u", norm_vol(book), int(u)) in idx:
                return True
        except (TypeError, ValueError):
            pass
    return ("cell", cid) in idx or ("cell", bare(cid)) in idx


def _central_ruling_rows(ws: str, book: str) -> int | None:
    """中心库 ``ctx_ruling`` 表里这个工作区这一册有没有裁定（只问有没有，走 (book, ts) 索引取 1 行）；问不到返回 None。"""
    try:
        from .datastore.connect import connect
        with connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM ctx_ruling WHERE ws = %s AND book = %s LIMIT 1", (ws, book))
            return len(cur.fetchall())
    except BaseException:  # noqa: BLE001
        return None


def _rulings_dir_check(store, book: str) -> None:
    """文意裁定（大模型 ctx_ruling）12-15 起在中心库 ``ctx_ruling`` 表，本机 ``<feedback>/rulings/*.jsonl`` 靠 ``db pull`` 落出来；
    本机目录不在而库里这一册有裁定＝没拉下来，不能当「0 条裁定」往下放行（和人裁读 0 同一类，协调者 12-22）。
    读不到中心库也报错退出（不能确认，定时收单没人看警告）；确实没有裁定的册（库里 0 行）照常。``GUJI_RULINGS_OPTIONAL=1`` 跳过本检查。"""
    import os
    if os.environ.get("GUJI_RULINGS_OPTIONAL") == "1":
        return
    try:
        d = Path(store.log.events_dir)
    except AttributeError:
        return                                   # 不是落盘的裁定库（测试替身、内存库）
    if d.is_dir() and any(d.glob("*.jsonl")):
        return
    from .datastore import gitmode
    if gitmode.is_git_mode(d.parent.parent):
        return           # 书仓为真源：裁定就在书仓 feedback/rulings/，本机没有＝这册确实没有，不再问中心库 ctx_ruling（01-02 只走书仓）
    ws = d.parent.parent.name
    n = _central_ruling_rows(ws, book)
    if n:
        raise SystemExit(f"✗ 本机没有文意裁定文件（{d}），而中心库 ctx_ruling 里 {ws} 册 {book} 有裁定：这次 db pull 没把它拉下来，"
                         "不能当 0 条裁定放行。先 `guji db pull --only feedback/rulings/ --vol <册>`；确认册确实没有裁定可设 GUJI_RULINGS_OPTIONAL=1")
    if n is None:
        # 定时收单里没人看警告，和人裁读 0 那次一样：问不到也报错退出（协调者 12-22）。确要离线跑设 GUJI_RULINGS_OPTIONAL=1
        raise SystemExit(f"✗ 本机没有文意裁定文件（{d}），也问不到中心库有没有（{ws} 册 {book}）：不能当 0 条裁定放行。"
                         "查网络／令牌后重试，或先 `guji db pull --only feedback/rulings/ --vol <册>`；确要离线跑设 GUJI_RULINGS_OPTIONAL=1")


def _ai_ruling_chars_raw(products_root, book: str, store=None, members=None,
                    rekey: list | None = None, same=None) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """AI 裁定可直接落文本的格 {格（无册前缀）: (字, 来源)}（用户 2026-11-20 定：AI 裁定像人裁一样直接写 book-text，不等重放）。

    只认出单版包里**仍待审**的格，且裁定确定对得上这一格：
    - 文意（L3 组）：这格的 ask 窗口在裁定库里**按窗口命中**（与重放 seed_admit 同一把键），``conf=high``、字在组内、不是「其他」；
    - 终审／看图（group=O，``vis-o1``/``src-1``/``ctx-m1``）：按格号取最新一条，``conf=high``、``admit_ok``、有字，
      且裁定时的整理本对位字与包里现在的一样；夹注半格（格号带 a／b）12-10 起同正文（Sheldon 12-10 选 C，全放开；门槛仍是 high＋admit_ok＋放行闸）。
    人裁优先由调用方处理（有现行人裁的格不用这里的字）。

    **放行闸（12-01，有意收紧）**：以上三路落字前都过 ``release_gate``——AI 字须等于机器首选字（包里这格的字）或整理本
    对位字，纯文意字组（己已巳、日曰）例外；不满足的不落、留网站待审，notes 记原因，这格在 ``<feedback>/notes/<册>.jsonl``
    没有 ai_notes 行的另记一条「缺 ai_notes 行」（留审格要把 AI 分析附在待审单上）。

    ``rekey`` 给了列表：文意裁定按窗口键没命中、但这格最新一条裁定**窗口与 ask 相同**、只是提示词版本（含模型后缀）或字组名变了
    （ZM 11-21 殿本未命中 395 格里约 210 格是这种），也照上面的条件落，并把 ``(ask, 原裁定)`` 记进列表，由调用方按现行
    组／版本补写一条（下次重放即命中）。窗口不同的仍不认。"""
    import re
    from ._cv import llm_questions_of_page
    if store is None:
        from ._cv import RulingStore
        store = RulingStore()
    _rulings_dir_check(store, book)
    if members is None:
        try:
            from ._cv import near_registry_mod as NR
            members = {k: set(g.chars) for k, g in NR.load().groups.items() if g.registered}
        except Exception:  # noqa: BLE001
            members = {}
    root = Path(products_root) / book
    out: dict[str, tuple[str, str]] = {}
    notes: list[str] = []
    pending: set[str] = set()
    admitted: dict[str, str] = {}      # 包里已放行（admit）格 {id: 字}：AI 裁定与它同字时也要落进 book-text（book-text 可能还停在放行前的占位字，GM4 12-08）
    machine: dict[str, str] = {}
    uid: dict[str, object] = {}
    asks: list[dict] = []

    def mine(cid: str) -> bool:
        parts = str(cid).split(":")
        return len(parts) != 4 or parts[0] == book

    for f in sorted(decide_pages(root)):
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for col in (layer(doc).get("columns") or []):
            for c in col.get("chars") or []:
                if c.get("id") and not c.get("admit") and mine(c["id"]):
                    pending.add(c["id"])
                    machine[c["id"]] = c.get("char") or ""
                    if c.get("u") is not None:
                        uid[c["id"]] = c["u"]
                elif c.get("id") and c.get("admit") and c.get("char") and mine(c["id"]):
                    admitted[c["id"]] = c["char"]
                    machine[c["id"]] = c["char"]
                    if c.get("u") is not None:
                        uid[c["id"]] = c["u"]
        asks += [q for q in llm_questions_of_page(doc) if q.get("cell") and mine(q["cell"])]
    ref: dict[str, str] = {}
    for f in sorted((root / "align_ref").glob("p*.json")):
        try:
            from .alt_cut import align_ref_alt
            from .ref_read import ref_chars
            _ar = align_ref_alt(root, f.name)
            for _id, _ch in ref_chars(_ar).items():          # chars→coord（12-24 公共读法，CV4 656）
                if _id in pending or _id in admitted:
                    ref[_id] = _ch
        except (OSError, ValueError):
            continue
    pairs = context_pairs(book)
    carve, groups = carve_pairs_env(book=book), near_group_mates()      # 每次调用只算一次，不在每格里重读
    if same is None:
        from .charnorm import load_norm
        same = load_norm(book).same
    nidx = None
    nidx_read = False

    def gated(cid: str, ch: str, v: dict, tag: str, ctx: tuple[str, str] | None = None, cand=None) -> bool:
        """过放行闸：挡下返回 True（记 notes，查 ai_notes 行）。``cand``＝这一问的候选（文意组成员）：整理本字不在里面、放行字又不是整理本字 → 候选缺字，不落（CV3 713）。"""
        nonlocal nidx, nidx_read
        from .cand_gate import ref_missing_hold
        why = ref_missing_hold(ch, ref.get(cid, ""), cand) or release_gate(ch, machine.get(cid, ""), ref.get(cid, ""), v, pairs, same, carve, groups, ctx, diff_hold=True)
        if why is None:
            return False
        notes.append(f"{bare(cid)} {tag}「{ch}」不过放行闸：{why}，留待审")
        if not nidx_read:
            nidx, nidx_read = _notes_index(store, book), True
        u = uid.get(cid)
        if u is None:
            try:
                from .u_stamp import u_of
                u = u_of(cid)
            except Exception:  # noqa: BLE001
                u = None
        if nidx is not None and not _has_note(nidx, book, cid, u):
            notes.append(f"{bare(cid)} 不过放行闸、留待审，但{NO_NOTE_TAG}（AI 分析要写进 feedback/notes/{book}.jsonl 附在待审单上）")
        return True

    by_cell: dict[str, dict] = {}
    if store.log.events_dir.exists():
        from .ruling_hits import _rulings_by_cell
        from ._cv import ruling_ctx_hash
        by_cell = {k: v for k, v in _rulings_by_cell(store).items() if v.get("group") != "O" and mine(k)}
    asked: set[str] = set()
    for q in asks:
        if q["cell"] not in pending:
            continue
        v = store.get(q["group"], q["ver"], q["l"], q["r"])
        cross = False
        if v is not None:
            asked.add(q["cell"])
        if v is None and rekey is not None and q["cell"] in by_cell:
            r0 = by_cell[q["cell"]]
            c0 = r0.get("ctx") or {}
            if ruling_ctx_hash(c0.get("left", ""), c0.get("right", "")) == ruling_ctx_hash(q["l"], q["r"]):
                v, cross = r0, True
        if not v or v.get("other") or not v.get("char") or v.get("char") in PLACEHOLDERS:
            continue
        if v.get("conf") != "high":
            notes.append(f"{bare(q['cell'])} 文意裁定「{v.get('char')}」把握 {v.get('conf')}，不直接落")
            continue
        if members.get(q["group"]) and v["char"] not in members[q["group"]]:
            notes.append(f"{bare(q['cell'])} 文意裁定「{v['char']}」不在组 {q['group']} 内，不落")
            continue
        if bare(q["cell"]) in out or gated(q["cell"], v["char"], v, f"文意裁定（{q['group']}）", (q["l"], q["r"]), cand=members.get(q["group"])):
            continue
        if cross:
            rekey.append((q, v))
            asked.add(q["cell"])
            out[bare(q["cell"])] = (v["char"], f"AI文意/{q['group']}/改版重键")
        else:
            out.setdefault(bare(q["cell"]), (v["char"], f"AI文意/{q['group']}"))
    if not store.log.events_dir.exists():
        return out, notes
    # 按格写的文意裁定（ZM write_ctx_ruling_by_cell：「格号＋字」、自算窗口）：这格 seed_admit 没记 ask
    # （字组没进：分差内有组外字，如 兩雨 格候选里的 而／南），或 ask 窗口与裁定窗口不完全一样 → 上面按窗口键取不到，
    # 以前静默跳过（ZM 11-21 vol28/36/98 兩雨、vol55 閔 landed 0）。现在按格号取最新一条，核对窗口大体一致再落。
    # 有 ask 但组／提示词版本不同的格归上面的改版重键路（rekey），这里不管
    ask_of: dict[str, dict] = {}
    for q in asks:
        ask_of.setdefault(q["cell"], {})[(q["group"], q["ver"])] = q
    rest = {k: v for k, v in by_cell.items() if k in pending and k not in asked and bare(k) not in out
            and (k not in ask_of or (v.get("group"), v.get("prompt_ver")) in ask_of[k])}
    if rest:
        _cell_rulings(root, rest, asks, members, out, notes, gated)
    from ._cv import RULING_KIND, replay_key
    vis: dict[str, dict] = {}
    for e in sorted((e for e in store.log.iter_all(raw=True) if e.kind == RULING_KIND), key=replay_key):
        p = e.payload or {}
        if p.get("cell") and p.get("group") == "O" and p.get("prompt_ver") in AI_VIS_VERS:
            vis[p["cell"]] = p
    vis_adm = {k: v for k, v in vis.items() if k in admitted and k not in pending and bare(k) not in out
               and same(v.get("char") or "", admitted[k])}      # 包里已放行、AI 看图字与放行字相同
    vis = {k: v for k, v in vis.items() if k in pending and bare(k) not in out}
    if not vis and not vis_adm:
        return out, notes
    vis.update(vis_adm)
    for k, v in sorted(vis.items()):
        if not (v.get("char") and not v.get("other")) or v["char"] in PLACEHOLDERS:
            continue
        if v.get("conf") != "high" or not v.get("admit_ok"):
            notes.append(f"{bare(k)} 终审裁定「{v['char']}」{v.get('prompt_ver')} 把握 {v.get('conf')}、admit_ok={v.get('admit_ok')}，不直接落")
            continue
        if (v.get("ref") or "") != ref.get(k, ""):
            notes.append(f"{bare(k)} 看图裁定「{v['char']}」时整理本对位字 {v.get('ref') or '空'}，现 {ref.get(k) or '空'}，不落")
            continue
        if gated(k, v["char"], v, f"看图裁定（{v.get('prompt_ver')}）"):
            continue
        out[bare(k)] = (v["char"], f"AI看图/{v.get('prompt_ver')}")
    return out, notes


#: 按格写的文意裁定：裁定窗口与包里这格现在的窗口，格两边各这么多字必须一样，整体相似度不低于下面的比例
CELL_RULING_NEAR = 2
CELL_RULING_RATIO = 0.8


def ai_blocked_by_skip(cell: str, hc_skip: dict | None, ai_ts: dict | None = None) -> bool:
    """12-22：这格现行人裁是人跳过（v=skip，人看过、判旧字不对又给不出字）→ 比它早的 AI 字不能落回去（ZM 殿本01册 p88：只靠 skip 撤 AI 字）。
    只有**晚于** skip 的 AI 裁定（人跳过之后重判出的新裁定）才放行；查不到这格 AI 裁定的时间按「不晚于」算（保守，不落）。
    ``hc_skip`` 是 ``current_human(skipped=…)`` 记下的 {现格号（无册前缀）: {"ts": …}}；``ai_ts`` 是 {格号: 最新 AI 裁定 ts}（``ai_ruling_ts``）。"""
    if not hc_skip or cell not in hc_skip:
        return False
    sk_ts = str((hc_skip[cell] or {}).get("ts") or "")
    t = str((ai_ts or {}).get(cell) or "")
    return not (t and sk_ts and t > sk_ts)


_AI_TS_BOOK_CACHE: dict[str, dict] = {}      # {书: {格: 最新 AI 裁定 ts}}，进程内整本书只读一次


def ai_ruling_ts(book: str, store=None) -> dict[str, str]:
    """本书每个格（无册前缀）最新一条裁定事件（RULING_KIND）的 ts。只给 ``ai_blocked_by_skip`` 比先后用。"""
    from ._cv import RULING_KIND, RulingStore
    store = store or RulingStore()
    pre = f"{book}:"
    out: dict[str, str] = {}
    for e in store.log.iter_all(raw=True):
        if e.kind != RULING_KIND:
            continue
        c = (e.payload or {}).get("cell") or ""
        if c.startswith(pre):
            c = c[len(pre):]
        if c and str(e.ts or "") > out.get(c, ""):
            out[c] = str(e.ts)
    return out


def ai_event_ts_by_u(data, ch: str) -> dict[int, str]:
    """本册决定表里 level=ai 的事件（含 evt_ 放行批、AI 放行行）每个 u 最新的 ts。补 ``ai_ruling_ts`` 只读裁定库的缺口：
    从放行行来的 AI 字不在裁定库里，只看裁定库会按「读不到 AI 裁定时间」把有卡的格全停（GM4 12-25 复审）。读不到返回 {}。"""
    out: dict[int, str] = {}
    try:
        from .human_follow import spelling_files
        for f, _other in spelling_files(data, ch):
            for line in f.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                r = json.loads(line)
                if r.get("level") != "ai" or not isinstance(r.get("u"), int):
                    continue
                t = str(r.get("ts") or "")
                if t > out.get(int(r["u"]), ""):
                    out[int(r["u"])] = t
    except Exception:  # noqa: BLE001
        return {}
    return out


def ai_card_held(ai: dict, char: dict, ch: str, book: str, ai_ts, skip=(), open_cards_fn=None, data=None) -> dict[str, str]:
    """开着的待审卡在 AI 裁定之后开／重开／动过的格：AI 字不落（与 land-web 共用 ``land_web.card_blocks_ai``；GM2 12-25，
    ZM 殿本 43 u130）。→ {格: 原因}；读不到卡时这批 AI 字全不落（原因空串，下一趟再收）。``ai_ts``：返回 {格: AI 裁定 ISO 时间} 的函数。"""
    try:
        import importlib
        _LW = importlib.import_module("guji_manager.land_web")       # 晚绑定：直接 import 会把 collect 与 land_web 拉成新环
        u_cell = {c["a"]: c["u"] for p_ in char.get("pages", []) for col in p_.get("columns", [])
                  for c in col.get("cells", []) if c.get("a") and isinstance(c.get("u"), int)}
        us = {u_cell[k] for k in ai if k in u_cell and k not in skip}
        _cells = [(ch, k) for k in ai if k in u_cell and k not in skip]
        cards = ((open_cards_fn or (lambda us_: _LW.open_cards(_LW._d1(), book, us_, _cells)))(us)) if us else {}
        out: dict[str, str] = {}
        ev_ts = ai_event_ts_by_u(data, ch) if (data is not None and us) else {}
        rts = ai_ts() if us else {}
        for k in ai:
            if k in skip or k not in u_cell:
                continue
            cd = cards.get((_LW._vnorm(ch), int(u_cell[k]))) or cards.get((_LW._vnorm(ch), _LW._cell_norm(k)))
            t_ai = max(str(rts.get(k) or ""), ev_ts.get(int(u_cell[k]), "")) or None      # 裁定库与放行行取最晚的 AI 时间
            why = _LW.card_blocks_ai(cd, t_ai) if cd else None
            if why:
                out[k] = why
        return out
    except Exception as e:  # noqa: BLE001
        print(f"  ⚠ AI 落字前查开着的待审卡失败（{type(e).__name__}: {str(e)[:150]}），这批 AI 字全不落，下一趟再收", flush=True)
        return {k: "" for k in ai}


def ai_ruling_chars(products_root, book: str, *a, norm=None, **kw):
    """同 ``_ai_ruling_chars_raw``，但落文本的字先按本书码位表规范化（GM3 12-22，GM4 同意：AI 级写入点归一，人裁不动；
    表外字、拆判字组原样）。放行闸（gated）仍用原字判，只改最终写出的字。"""
    out, notes = _ai_ruling_chars_raw(products_root, book, *a, **kw)
    # 夹注半格（格号以 a／b 结尾）：与 land-web、swap 共用 ``ai_hold.jiazhu_ai_allowed``（§25，GM3 12-27，0.8.199）。文意裁定里没有 ctx／两路证据，
    # 过不了，所以夹注格不经这里落字，留给带 ctx 的 AI 事件走 land-web；人裁、保现字、已落 AI 定字不走这里，不受影响
    from .ai_hold import is_jiazhu_key, jiazhu_ai_allowed
    for _k in [k for k, v in out.items() if is_jiazhu_key(k) and not jiazhu_ai_allowed(str(v[0]), {})[0]]:
        out.pop(_k)
        notes.append(f"{_k} 夹注半格：AI 文意裁定没有上下文与 §25 第二证据，不经收单落字（jiazhu_ai_allowed）")
    try:
        from .charnorm import load_norm
        from .codepoint_canon import canon_release
        norm = norm if norm is not None else load_norm(book)
    except Exception:  # noqa: BLE001
        return out, notes
    if norm:
        out = {k: ((canon_release(v[0], norm, level="ai") or v[0]), *v[1:]) for k, v in out.items()}
    return out, notes


def _window_ok(rl: str, rr: str, pl: str, pr: str) -> tuple[bool, str]:
    """裁定窗口 (rl, rr) 与产物窗口 (pl, pr) 大体一致：紧邻格的字一样、整体相似度够（邻格放行字小变不算换了地方）。"""
    import difflib
    rl, rr, pl, pr = (rl or "")[-20:], (rr or "")[:20], (pl or "")[-20:], (pr or "")[:20]
    n = CELL_RULING_NEAR
    if rl[-n:] != pl[-n:] or rr[:n] != pr[:n]:
        return False, f"紧邻字不同（裁定 {rl[-n:]}｜{rr[:n]}，现 {pl[-n:]}｜{pr[:n]}）"
    ratio = difflib.SequenceMatcher(None, rl + "|" + rr, pl + "|" + pr, autojunk=False).ratio()
    if ratio < CELL_RULING_RATIO:
        return False, f"窗口相似度 {ratio:.2f} < {CELL_RULING_RATIO}"
    return True, ""


def _cell_rulings(root: Path, rest: dict, asks: list, members: dict, out: dict, notes: list, gated=None) -> None:
    """``ai_ruling_chars`` 的第三路：按格号取的文意裁定（非 group=O）。条件：``conf=high``、有字、不是「其他」；
    裁定字是这格整理本字、库候选或裁定组的组员之一；裁定窗口与包里这格的窗口大体一致（`_window_ok`；有 ask 用 ask 窗口，
    没有按 5c 口径现算）。落了也不会让下一次重放命中（seed_admit 不按格取裁定），所以照样记 AI 来源、单上条目不结案。"""
    from .ruling_hits import _vis_window
    by_page: dict[str, list[str]] = {}
    for k in rest:
        parts = k.split(":")
        if len(parts) == 4:
            by_page.setdefault(f"p{int(parts[1]):04d}.json", []).append(k)
    win_old: dict[str, tuple] = {}
    win = {q["cell"]: (q["l"], q["r"]) for q in asks
           if q["cell"] in rest and (q["group"], q["ver"]) == (rest[q["cell"]].get("group"), rest[q["cell"]].get("prompt_ver"))}
    refs: dict[str, str] = {}
    cands: dict[str, set] = {}
    for fn, ks in by_page.items():
        amap: dict[str, str] = {}
        try:
            from .alt_cut import align_ref_alt
            ar = align_ref_alt(root, fn)
            anchored = ar.get("anchored", True) is not False
            from .ref_read import ref_chars
            for _id, _ch in ref_chars(ar).items():          # chars→coord（12-24 公共读法，CV4 656）
                if anchored:
                    amap[_id] = _ch
                if _id in rest:
                    refs[_id] = _ch
        except (OSError, ValueError):
            pass
        try:
            from .alt_cut import glyph_match_columns
            gm = json.loads((root / "glyph_match" / fn).read_text(encoding="utf-8"))
            # 取列走统一函数：备选切法列只取 alt_columns 那份、其余取 columns；同 id 只有现行一份（以前递归扫整个文件，备选列同号格会互相覆盖，CV3 12-22）
            for col in glyph_match_columns(gm, root, int(fn[1:5])):
                for o in col.get("chars") or []:
                    if o.get("id") in rest and isinstance(o.get("candidates"), list):
                        cands[o["id"]] = {c[0] for c in o["candidates"][:5] if c}
        except (OSError, ValueError):
            pass
        need = [k for k in ks if k not in win]
        if need:
            try:
                doc = json.loads((decide_page_dir(root, None, Path(fn).stem) / fn).read_text(encoding="utf-8"))
                w = _vis_window(doc, amap)
                for k in need:
                    if k in w:
                        win[k] = (w[k][1], w[k][2])
                        if getattr(w[k], "old", None):
                            win_old[k] = w[k].old        # 新旧口径并查（cv #2375 vis_ctx_stable）
            except Exception:  # noqa: BLE001
                pass
    for k, v in sorted(rest.items()):
        ch, g = v.get("char"), v.get("group")
        if not ch or v.get("other") or ch in PLACEHOLDERS:
            continue
        tag = f"{bare(k)} 按格文意裁定「{ch}」（{g}/{v.get('prompt_ver')}）"
        if v.get("conf") != "high":
            notes.append(f"{tag}把握 {v.get('conf')}，不直接落")
            continue
        ok_chars = {refs.get(k) or ""} | cands.get(k, set()) | set(members.get(g) or ())
        if ch not in ok_chars:
            notes.append(f"{tag}不是整理本字、库前五或组员，不落")
            continue
        if k not in win:
            notes.append(f"{tag}：算不出包里这格的窗口，不落")
            continue
        c0 = v.get("ctx") or {}
        ok, why = _window_ok(c0.get("left", ""), c0.get("right", ""), *win[k])
        if not ok and k in win_old:
            ok, why = _window_ok(c0.get("left", ""), c0.get("right", ""), *win_old[k])
        if not ok:
            notes.append(f"{tag}与包里窗口对不上（{why}），不落")
            continue
        if gated is not None and gated(k, ch, v, f"按格文意裁定（{g}/{v.get('prompt_ver')}）"):
            continue
        out[bare(k)] = (ch, f"AI文意/{g}/按格")


def ai_exclude_file_cells(ws: str, vol: str) -> set[str]:
    """持久排除表 ``tools/dianjiao/ai_hold/AI不落格.tsv``（ws、册、格号〔无册前缀〕、原因）：书线核图后给的「AI 字不落」的格，
    每轮收单都生效（不靠某次命令的环境变量）。人裁照落。"""
    from .ai_hold import ai_no_land_cells, ai_no_land_us
    out = set(ai_no_land_cells(ws, vol))
    us = ai_no_land_us(ws, vol)
    if us:                                   # 第 5 列 u：按本机身份账翻成现行格号（补整列、换包平移后格号变了，u 没变）
        cells = local_ledger_cells(vol)
        if cells:
            out |= {cells[u] for u in us if u in cells}
    return out


def ai_exclude_cells(book: str) -> set[str]:
    """AI 路径不落的格（无册前缀）。环境变量 ``GUJI_AI_EXCLUDE`` 指向文本文件，每行 ``<册>:<页>:<列>:<格>``，``#`` 起注释。
    用在「某批 AI 裁定要等看图结果再落」的格（殿本 hardpair 与 GM3 看图批重合格，11-30）。"""
    p = os.environ.get("GUJI_AI_EXCLUDE")
    out: set[str] = set()
    if not p:
        return out
    try:
        for ln in Path(p).read_text(encoding="utf-8").splitlines():
            ln = ln.split("#", 1)[0].strip()
            parts = ln.split(":")
            if len(parts) == 4 and parts[0] == book:
                out.add(":".join(parts[1:]))
    except OSError:
        pass
    return out


def write_rekeys(book: str, rk: list, batch: str | None = None) -> int:
    """``ai_ruling_chars(rekey=…)`` 收的 (ask, 原裁定)：按 ask 的现行组、提示词版本、窗口另写一条（字、把握、模型照抄，
    why 前缀 rekey）。只追加裁定事件，随本册 ``db sync`` 推库。"""
    import inspect
    from ._cv import RulingStore
    from .u_stamp import u_of
    store = RulingStore()
    has_u = "u" in inspect.signature(store.put).parameters        # cv #1848 起 put 收 u（字格永久编号，T2）
    store._batch = batch or f"llm-rekey-collect-{book}-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d-%H%M')}"
    for q, v in rk:
        store.put(q["group"], q["ver"], q["l"], q["r"], char=v["char"], conf=v.get("conf"),
                  why=("rekey:" + (v.get("why") or ""))[:60], model=v.get("model") or "session", cell=q["cell"],
                  pending_reason=v.get("pending_reason"),
                  **({"u": u} if has_u and (u := u_of(q["cell"])) is not None else {}))
    return len(rk)


def live_open_cells(doc: dict) -> set[str]:
    """线上单里还待审的格（``review`` 不是 human）。"""
    return {bare(c["cell"]) for c in doc.get("cells") or [] if c.get("cell") and c.get("review", "pending") != "human"}


# ───────────────────────── 状态 ─────────────────────────

RUN_KEY = "items"      # 状态目录键（原为整张单的 rev；整张单已撤，11-28）

def _load_state(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"done": {}}


def _save_state(p: Path, st: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


class Run:
    def __init__(self, sp: Path, fresh: bool, dry: bool = False):
        self.sp, self.dry = sp, dry
        self.st = {"done": {}} if fresh else _load_state(sp)
        self.t0 = time.time()

    def done(self, step: str) -> bool:
        return step in self.st["done"]

    def mark(self, step: str, info=None, t=None) -> None:
        self.st["done"][step] = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                 "s": round(time.time() - (t or self.t0), 1), **({"info": info} if info is not None else {})}
        if not self.dry:                         # 演练不留进度：真跑时照常拉库、重读票
            _save_state(self.sp, self.st)

    def skip(self, step: str) -> None:
        print(f"  · {step}：上次已做，跳过")


#: 上一条 ``_run`` 输出的末几行（失败时并进 why，原因落到册内哪格；ZM 11-21 vol78 BadRequest、vol21 旧格号票只见「失败」）
_TAIL: list[str] = []


def _run(cmd: list, env: dict, tries: int = 1) -> int:
    """跑一条 guji 命令。``tries``>1 只给幂等的步（拉库、读票、落票带幂等键、推库）：网络读超时（R2／中心库 SSL timeout、
    StaleBase、断连）在这一步里重试，不让整册重来（ZM 11-19 B 轮 vol14／18）。输出照常打出，另留末 40 行在 ``_TAIL``。"""
    import collections
    from . import dryguard
    dryguard.guard_cmd(cmd)
    rc = 1
    for i in range(tries):
        print("  $ " + " ".join(str(c) for c in cmd) + (f"   （第 {i + 1} 次）" if i else ""), flush=True)
        tail: collections.deque = collections.deque(maxlen=40)
        p = subprocess.Popen([str(c) for c in cmd], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace")
        for line in p.stdout:
            sys.stdout.write(line)
            tail.append(line.rstrip("\n"))
        rc = p.wait()
        _TAIL[:] = list(tail)
        sys.stdout.flush()
        if rc == 0:
            return 0
        if rc == 75:        # 写库锁被别人持着（db push/sync 的硬拦，临时失败）：不原地重试，由调用方按「跳过这册、票留游标」处理
            return 75
        if i < tries - 1:
            time.sleep(10 * (i + 1))
    return rc


#: 只追加台账：本机有未推改动时要推上去，不能 --force 丢
LEDGER_PREFIXES = ("feedback/consumed/", "feedback/events/")


def _pull(ws: str, env: dict, tries: int = 3) -> int:
    """``guji db pull``。被本机未推的改动挡住、而且**只有 ``output/glyph_store/`` 下的文件**不一致时（字形库以中心库为准；
    缺省不推字形库，本机这些改动是 sync 消费 glyph 事件的副产物，11-30 殿本服务器 v2.jsonl／vol01.jsonl 被挡），
    先把这些文件备份到数据目录旁的 ``glyph-bak-<时间>/`` 再 ``--force`` 重拉；别的文件也不一致就不动，原样失败。"""
    rc = _run([*GUJI, "db", "pull", "-w", ws], env, tries)
    if rc == 0:
        return 0
    try:
        from pathlib import Path as _P
        from .datastore.workcopy import data_dir, local_changes
        from .datastore.scope import GS
        changed = list(local_changes(_P(ws)))
        norm = [str(c).replace("\\", "/") for c in changed]
        if not norm:
            return rc
        ledgers = [c for c in norm if c.startswith(LEDGER_PREFIXES)]
        if ledgers and all(c.startswith(GS) or c.startswith(LEDGER_PREFIXES) for c in norm):
            # 12-18 脉经收单连挂：上一趟在 consumed／events 写了台账没推（半途断了），随缓存带进下一轮。
            # 追加台账是事实记录、不能丢：先 db sync（只追加台账按共同前缀＋库里新行＋本地新行合），再重拉。
            print(f"  ⚠ db pull 被本机未推台账挡住（{len(ledgers)} 个，如 {ledgers[:3]}）：先 guji db sync 推上去再拉", flush=True)
            if _run([*GUJI, "db", "sync", "-w", ws], env, 2) == 0:
                return _run([*GUJI, "db", "pull", "-w", ws], env, 1)
            print("  ⚠ 补推台账没成，按原失败返回（本机台账原样保留，没有 --force）", flush=True)
            return rc
        if any(not c.startswith(GS) for c in norm):
            return rc
        data = data_dir(_P(ws))
        bak = data.parent / f"glyph-bak-{data.name}-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d-%H%M%S')}"
        for c in changed:
            src = data / str(c)
            if src.is_file():
                (bak / str(c)).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, bak / str(c))
        print(f"  ⚠ db pull 被本机 glyph_store 改动挡住（{len(changed)} 个文件，只有字形库）：已备份到 {bak}，--force 重拉", flush=True)
        return _run([*GUJI, "db", "pull", "-w", ws, "--force"], env, 1)
    except Exception as e:  # noqa: BLE001
        print(f"  ⚠ glyph_store 自动处理没成（{type(e).__name__}: {str(e)[:150]}），按原失败返回", flush=True)
        return rc


def _why(msg: str) -> str:
    """失败原因带上命令输出里最后几行要紧的（报错行、带格号的行），没有就最后 3 行。"""
    keys = ("Error", "错误", "失败", "Exception", "BadRequest", "rev", "格", ":")
    hit = [ln.strip() for ln in _TAIL if ln.strip() and any(k in ln for k in keys)][-4:]
    hit = hit or [ln.strip() for ln in _TAIL if ln.strip()][-3:]
    return msg + ("｜" + "｜".join(x[:240] for x in hit) if hit else "")


# ───────────────────────── 各步 ─────────────────────────

def _pack_for(book: str) -> str | None:
    """出单版包：★main（没有整张单了，不再有 ``rev-<rev>`` 包）。取不到返回 None。"""
    try:
        from .datastore import packs as PK
        return PK.main_label(book, PK._client())
    except Exception as e:  # noqa: BLE001
        print(f"  ⓘ 取不到产物包信息：{e}")
        return None


def _box_problem_fn(book: str, products_root: str | None, cord_path: Path):
    """出单版包（或本机产物根）的 cell_shrink 对 book-text cord：对不上返回理由。"""
    from .feedback import web_votes as WV
    if products_root:
        try:                                     # 出单版包只含重跑过的页：缺的页退回本机主产物根（同 cellvotes draft）
            from ._cv import products_root as _pr
            main = os.environ.pop("GUJI_PRODUCTS_DIR", None)
            WV.MAIN_ROOT[0] = Path(main) if main and "_packs" not in main else _pr()
        except Exception:  # noqa: BLE001
            WV.MAIN_ROOT[0] = None
        os.environ["GUJI_PRODUCTS_DIR"] = products_root
    inner = WV.box_checker(book, cord_path, 8.0)
    if not products_root:
        return inner
    # 备选切法列（row_segment alt_cut，收尾 alt_cols）：包里这一列有主切法、备选两套格网，同号格不是同一格；
    # 人裁按框绑到的包格号换算成 book-text 格号会错位（脉经 1 册 p11 第12列：第 的人裁落到包里备选列的 2 号格，
    # book-text 的 12:2 是 虚；CV4 11-30 复现）。换算没修好前这类页的这一列一律不自动落，等重放（GM4 11-30）
    from .alt_cut import page_alt_cols
    _cache: dict[int, frozenset] = {}

    def box(a: str):
        try:
            pg, col = (int(x) for x in a.split(":")[:2])
        except ValueError:
            return inner(a)
        if pg not in _cache:
            try:
                _cache[pg] = page_alt_cols(Path(products_root) / book, pg)
            except Exception:  # noqa: BLE001
                _cache[pg] = frozenset()
        if col in _cache[pg]:
            return "备选切法列：包里这一列的格号与 book-text 不是同一套，不自动落"
        return inner(a)
    return box


def u_conflicts(book: str, cells, char: dict, rows: dict, events: dict) -> dict[str, str]:
    """要落的格里，绑到这一格的人裁事件带的永久格号 u 与 book-text 这一格的 u 不一致的：{格: 理由}。

    网站票的 key／u 是新 char 的、框却可能来自旧切分（脉经 11-27 20:35 一批旧票，CV4 11-30 查实）：框按绑定落进别的格，
    u 就对不上。这种格不落字，交待审（GM4 11-30）。``rows``＝``book_bindings`` 的 {事件 id: 绑定行}，``events``＝{事件 id: 事件}。"""
    cur = _cells(char)
    want = set(cells)
    out: dict[str, str] = {}
    for eid, r in rows.items():
        if not isinstance(r, dict) or r.get("status") not in ("valid", "rebound"):
            continue
        k = bare(r.get("bound") or "")
        if k not in want or k in out:
            continue
        e = events.get(eid)
        anc = getattr(getattr(e, "target", None), "anchor", None) if e is not None else None
        eu = anc.get("u") if isinstance(anc, dict) else None
        cu = (cur.get(k) or {}).get("u")
        if eu is not None and cu is not None and int(eu) != int(cu):
            out[k] = f"绑到本格的人裁事件 {eid}（{bare(e.target.key)}）u{eu} ≠ book-text 本格 u{cu}：票的 u 与框所在格不一致"
    return out


def current_human(book: str, products_root: str | None, pages: list[int] | None = None,
                  skipped: dict | None = None) -> dict[str, str]:
    """现行人裁 {格（无册前缀）: 字}：cv ``feedback.lookup.human_chars``（seed_admit 人裁通道同一口径），绑定按
    ``products_root``（出单版包）算。出错就抛，不退回按格号。

    给了 ``skipped``（空 dict）就把「人跳过」（v=skip，人判旧字不对又没给字）的格按现格号（无册前缀）记进去，
    只供 ``unlanded_notes`` 分类报告用，不影响落不落；cv 没有 ``skipped`` 参数就留空。"""
    if products_root:
        os.environ["GUJI_PRODUCTS_DIR"] = products_root
    from ._cv import human_chars
    # 按 u 绑格（by_u="prefer"，CV4 12-02、CV0 定）：与 `batch_cells` 的绑定同口径，否则批次里按 u 绑上的格这里取不到字
    # （殿本 210 格「图指纹对不上」人裁：batch_cells 绑上了、current_human 仍按框＋指纹判 review，落不上）。
    sk: dict = {}
    try:                    # 只重绑票涉及的页（全书重绑 QTW 004 要 30 多分钟）；旧版 cv 没有 pages／by_u 参数就退回
        try:
            raw = (human_chars(book, pages=pages, by_u="prefer", skipped=sk) if pages
                   else human_chars(book, by_u="prefer", skipped=sk))
        except TypeError:   # cv 没有 skipped 参数：照旧调，跳过的格不分类
            sk = {}
            raw = human_chars(book, pages=pages, by_u="prefer") if pages else human_chars(book, by_u="prefer")
    except TypeError:
        try:
            raw = human_chars(book, pages=pages) if pages else human_chars(book)
        except TypeError:
            raw = human_chars(book)
    if skipped is not None:
        skipped.update({bare(k): v for k, v in sk.items() if str(k).startswith(f"{book}:")})
    return {bare(k): c for k, c in raw.items() if c and k.startswith(f"{book}:")}


def human_lacuna_cells(book: str, cells: dict, hc: dict) -> dict[str, tuple[str, str]]:
    """现行人裁是 □ 的格里，**最新生效的那条是 level=human 的 confirm □** 的 → ``{格: ("□", "<来源>·人裁阙文")}``。
    AI／机器给的 □ 不在内（仍当占位不落）；〓／▣ 口径未定，也不在内。用 ``web_votes.latest_human``（按 u 现格、取最新一条钉）认事件。"""
    ks = [k for k in cells if hc.get(k) == "□"]
    if not ks:
        return {}
    from ._cv import EventLog, feedback_root
    from .feedback.levels import event_level
    from .feedback.web_votes import latest_human
    last = latest_human(EventLog(feedback_root()).iter_all())
    out = {}
    for k in ks:
        e = last.get(f"{book}:{k}")
        if e is not None and (e.payload or {}).get("shape") == "□" and event_level(e) == "human":
            out[k] = ("□", f"{cells[k]}·{LACUNA_SRC}")
    return out


def unlanded_notes(cells, want: dict, figs: dict, hc: dict, skipped: dict | None = None) -> list[str]:
    """本轮涉及、却没落的格（不在 ``want`` 也不在 ``figs``）按原因分开报（CV0 12-04，史記 15 册 9 格）：
    人跳过（v=skip，无字可落）／占位字人裁（□〓▣，collect 不落占位字）／其余（绑不上、rev 不符、撤库或作废）。
    只管说明文字，落不落照旧由调用方定。"""
    skipped = skipped or {}
    out = []
    for k in cells:
        if k in want or k in figs:
            continue
        if k in hc and hc[k] in PLACEHOLDERS:
            out.append(f"{k} 现行人裁是占位字「{hc[k]}」，collect 不落（level=human 的 □ 按阙文落；AI／机器给的 □、〓、▣ 不落；图片格另记 v=figure），不落")
        elif k in skipped:
            out.append(f"{k} 现行人裁是人跳过（v=skip，判旧字不对、没给字），无字可落，等重放退回待审，不落")
        else:
            out.append(f"{k} 现行没有生效的定字人裁（绑定不是 valid／rebound 到本格、rev 不符或撤库），不落")
    return out


def current_figures(book: str, products_root: str | None, pages: list[int] | None = None) -> dict[str, dict]:
    """现行无字人裁 {格（无册前缀）: {"v", "event", "unk"?}}：cv ``human_chars(nochar=…)``（按 u 绑到现格，同 seed_admit 口径；
    cv 早于 12-02 没有 ``nochar`` 就给空，collect 照旧不落图片格）。``unk`` 从事件 payload 取（无法识别字也是 v=figure）。"""
    if products_root:
        os.environ["GUJI_PRODUCTS_DIR"] = products_root
    from ._cv import human_chars
    nc: dict[str, dict] = {}
    try:
        human_chars(book, pages=pages, by_u="prefer", nochar=nc) if pages else human_chars(book, by_u="prefer", nochar=nc)
    except TypeError:
        return {}
    if not nc:
        return {}
    from ._cv import EventLog, feedback_root
    ids = {r.get("event") for r in nc.values()}
    from .feedback.levels import unk_of
    unk = {e.id: unk_of(e.payload or {}) for e in EventLog(feedback_root()).iter_all() if e.id in ids}
    out = {}
    for k, r in nc.items():
        if not str(k).startswith(f"{book}:"):
            continue
        row = {"v": r.get("v"), "event": r.get("event")}
        if unk.get(r.get("event")):
            row["unk"] = str(unk[r.get("event")])
        out[bare(k)] = row
    return out


H_PREFIX = "H-"
H_SKIP_PREFIX = "H-web-"      # 网站票的批次（本命令自己写的 H-web-<册>-<时间>）；GM4 12-04 起也自动带（见 auto_h_batches），GUJI_AUTO_H_SKIP_WEB=1 可关
#: 自动收单永不带的批次前缀（只列不落）：orphan 批里有误裁（殿本 vol05:139:5:21「士」，ZM 看图 12-03，book-text 的「十」才对）。
#: 另可用环境变量 ``GUJI_AUTO_H_EXCLUDE``（逗号分隔，批次名前缀；也可写完整批次名）加人工黑名单；要落这些批次就显式 ``--batch``。
H_AUTO_EXCLUDE = ("H-orphan-",)


def _h_excluded(b: str) -> bool:
    extra = tuple(x.strip() for x in os.environ.get("GUJI_AUTO_H_EXCLUDE", "").split(",") if x.strip())
    return b.startswith(H_AUTO_EXCLUDE + extra)


def auto_h_batches(book: str, events=None, skipped: list | None = None) -> list[str]:
    """本册里「H- 前缀的手写人裁批」：有格级 ``confirm``、`levels.event_level` 为 human 的事件所在的批次名（含 ``~u`` 等派生件原名）。
    **含**网站票批 ``H-web-``（GM4 12-04：写事件那一趟没落上的网站人裁会一直留在库里，史記 23 格、朱楓林集／脉经各十余格，
    环境变量 ``GUJI_AUTO_H_SKIP_WEB=1`` 可退回不带）；定时收单自动带手写人裁批（GM4 12-03，GM2 同意）；落点仍走 ``--batch`` 同一条路：过绑定表 by_u=prefer、
    每格取最新、更晚的其他人裁让位、绑不上的只列不落、本轮网站票优先）。命中 ``H_AUTO_EXCLUDE``／``GUJI_AUTO_H_EXCLUDE`` 的批次不带，
    给了 ``skipped`` 就把它们的批次名追加进去（调用方只列不落）。``events`` 给了就不读库（测试用）。"""
    from .feedback.levels import event_level
    if events is None:
        from ._cv import EventLog, feedback_root
        events = EventLog(feedback_root()).iter_all()
    pre = f"{book}:"
    out = set()
    for e in events:
        b = str(getattr(e, "batch", None) or "")
        if not b.startswith(H_PREFIX) or (b.startswith(H_SKIP_PREFIX) and os.environ.get("GUJI_AUTO_H_SKIP_WEB") == "1"):
            continue
        t = getattr(e, "target", None)
        if getattr(e, "kind", None) != "confirm" or getattr(t, "unit", None) != "cell" or not str(getattr(t, "key", "") or "").startswith(pre):
            continue
        if event_level(e) == "human":
            if _h_excluded(b):
                if skipped is not None and b not in skipped:
                    skipped.append(b)
                continue
            out.add(b)
    return sorted(out)


def batch_cells(book: str, batches: list[str], products_root: str | None) -> tuple[dict[str, str], list[str]]:
    """``--batch`` 点名的人裁批次 → {现行格（绑定后）: 批次}；字由调用方从 ``current_human`` 取（每格最新、生效的那条）。"""
    if products_root:
        os.environ["GUJI_PRODUCTS_DIR"] = products_root
    from ._cv import EventLog, feedback_root, book_bindings, bindings_usable
    from .feedback.levels import event_level
    evs = [e for e in EventLog(feedback_root()).iter_all() if getattr(e, "batch", None) in batches
           and e.kind == "confirm" and e.target.unit == "cell" and e.target.key.startswith(f"{book}:")
           and event_level(e) == "human"]                     # 只认人裁（level=human）；AI 钉不经 --batch 落
    if not evs:
        return {}, [f"批次 {','.join(batches)} 里没有 {book} 的格级人裁"]
    pages = sorted({int(bare(e.target.key).split(":")[0]) for e in evs})
    try:
        try:
            rows = book_bindings(book, pages=pages, by_u="prefer")
        except TypeError:                          # cv < 0.10.5 没有 by_u：退回老调法
            rows = book_bindings(book, pages=pages)
    except Exception as e:  # noqa: BLE001
        return {}, [f"绑定表算不出来（{type(e).__name__}: {e}），这些批次不落"]
    out, miss = {}, []
    for e in evs:
        cell = bindings_usable(rows.get(e.id), e.ts)
        if cell:
            out[bare(cell)] = e.batch
        else:
            miss.append(f"{bare(e.target.key)} 绑定 {(rows.get(e.id) or {}).get('status', '无')}，不落")
    return out, miss


def local_ledger_cells(book: str) -> dict[int, str] | None:
    """本机身份账（feedback/uid/<册>.jsonl）里现行的 u → 页:列:格（每页取最后一行、不算别名行）；读不到账返回 None（不核）。
    WYG 12-23：后汉书／汉书／三国志书文 u 与账有 1.4 万格错位，按 u 找格只信 book-text 会落到隔壁格，所以按 u 落字要两边对上。"""
    import json as _json
    from ._cv import feedback_root
    try:
        path = next((q for n in dict.fromkeys([str(book), str(book).zfill(2), str(book).lstrip("0").zfill(2)])
                     if (q := Path(feedback_root()) / "uid" / f"{n}.jsonl").exists()), None)
        if path is None:
            return None
        last: dict[int, dict] = {}
        for ln in path.read_text(encoding="utf-8").splitlines():
            try:
                d = _json.loads(ln)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("kind") == "uid_ledger" and not d.get("view") and int(d.get("page") or 0) > 0:
                last[int(d["page"])] = d
        out: dict[int, str] = {}
        for _, d in sorted(last.items()):
            for k, u in (d.get("map") or {}).items():
                out.setdefault(int(u), k.split(":", 1)[1] if ":" in k else k)
        return out or None
    except Exception:
        return None


def batch_u_cells(book: str, batches: list[str], char: dict) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """``--batch`` 里「只给 u 锚、没有页表锚」的人裁事件（target.anchor={"u":N}、page/col/slot 空）：
    绑定表按「页:列:格」认锚，这类事件判 unanchored 落不进去（11-27 全唐文寇/𡨥 213、市 98）。
    这里改按 u 直接在 book-text ``*.char.json`` 里查格（u 是册内永久格号，真源就在这份文件里）。
    每个 u 取批次内最新一条（replay_key，后到覆盖）；查不到或多于一格就不落并列出；返回 ({格号: (字, 批次)}, 说明)。"""
    from ._cv import EventLog, feedback_root, replay_key
    evs = [e for e in EventLog(feedback_root()).iter_all() if getattr(e, "batch", None) in batches
           and e.kind == "confirm" and e.target.unit == "cell" and e.target.key.startswith(f"{book}:")
           and isinstance(e.target.anchor, dict) and e.target.anchor.get("u") is not None
           and e.target.page is None and e.target.col is None and e.target.slot is None
           and e.payload.get("level", "human") == "human" and (e.payload.get("shape") or "").strip()]
    if not evs:
        return {}, []
    latest: dict[int, object] = {}
    for e in sorted(evs, key=replay_key):
        latest[int(e.target.anchor["u"])] = e
    index: dict[int, list[str]] = {}
    for pg in char.get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                if c.get("u") is not None:
                    index.setdefault(int(c["u"]), []).append(c["a"])
    out: dict[str, tuple[str, str]] = {}
    notes: list[str] = []
    led = local_ledger_cells(book)
    for u, e in latest.items():
        hit = index.get(u) or []
        if len(hit) != 1:
            notes.append(f"u={u}（事件 {bare(e.target.key)}）在 book-text 里查到 {len(hit)} 格，不落")
            continue
        if led is not None and led.get(u) is not None and led[u] != hit[0]:
            notes.append(f"u={u}（事件 {bare(e.target.key)}）身份账里在 {led[u]}、book-text 里在 {hit[0]}（账与文本格号不一致），不落")
            continue
        from .review.latest_human import effective_value        # 人裁带文意栏（混用字组）取文意栏：刻形「巳」文意「已」落「已」（唯一取法）
        out[hit[0]] = (effective_value(str(e.payload["shape"]).strip(), {"reading": e.payload.get("reading")}), e.batch)
    return out, notes


def ai_overrides_pin(data, vol: str, char: dict, ai: dict, same=None) -> dict[str, str]:
    """AI 要落的 ``ai={格: (字, 来源)}`` 里，按 u 查到现行人裁／已确认读者票、字与 AI 字不同的 → ``{格: 说明}``（进跳过清单）。
    （GM2 12-23，I2/B6）取裁定的函数就是 land-web 用的 ``human_follow.human_u_follow``（每个 u 取最新一条 level=human 的 confirm，
    或被会员确认的网站票；人裁＞读者票＞AI，不看谁后写），两条路径同一把尺，不另写一份。``vol`` 是册段（章名），``data`` 是工作区数据目录。
    字相同、查不到 u 的不拦；作废（u_void 表里的）人裁事件不算。中心库**硬删**的行（撤决定）增量 decision pull 取不到，
    本机旧行会留着，要 ``guji decision pull --full`` 才剔，这里认不出。"""
    from .human_follow import human_u_follow
    from .feedback.glyph_audit import voided_event_ids
    fu = human_u_follow(data, vol, char, same, exclude_ids=voided_event_ids())
    hum: dict[str, str] = {**{a: c for a, c in fu["follow"].items()}, **{a: h for a, h, _t in fu["diff"]}}
    eq = same or (lambda p, q: p == q)
    out: dict[str, str] = {}
    for k, v in ai.items():
        h = hum.get(k)
        if h and not eq(h, v[0]):
            out[k] = f"AI 裁定 {k}「{v[0]}」不落：现行人裁／读者票「{h}」压住（按 u 取最新，人裁＞读者票＞AI，不看先后），记跳过清单"
    return out


def human_u_sweep(book: str, char: dict, events=None) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """人裁扫落（GM4 12-10）：不管批次名，把库里这册**带 u 的人裁 confirm（带字）**按 u 落进 book-text，
    只落「book-text 现字是占位（□〓▣）」的格。用在绑定表不采信（页表 rev 对不上、11-13「~u」抄件批等）、``--batch`` 又没点名、
    定时收单不带的人裁——u 是册内永久格号，按 u 查格不依赖页表。每个 u 取最新一条人裁（replay_key）；作废的（u_void 表）不算；
    现字已是别的实字的格不动（只列进说明，覆盖已发布文本要用户点头）；查到 0 或多格不落。
    返回 ({格号: (字, 批次)}, 说明)。``events`` 给了就不读库（测试用）。"""
    from ._cv import EventLog, feedback_root, replay_key
    from .feedback.glyph_audit import is_human_shape_event, voided_event_ids
    if events is None:
        events = EventLog(feedback_root()).iter_all()
    voided = voided_event_ids()
    pre = f"{book}:"
    latest: dict[int, object] = {}
    evs = []
    for e in events:
        t = getattr(e, "target", None)
        if getattr(t, "unit", None) != "cell" or not str(getattr(t, "key", "") or "").startswith(pre):
            continue
        if e.id in voided or not is_human_shape_event(e) or getattr(e, "actor", None) == "model":
            continue
        by = str((e.payload or {}).get("by") or "")
        if by.startswith("anon:"):
            continue
        anc = getattr(t, "anchor", None)
        u = anc.get("u") if isinstance(anc, dict) else None
        if u is None:
            u = (e.payload or {}).get("u")
        if not isinstance(u, int):
            continue
        evs.append((u, e))
    for u, e in sorted(evs, key=lambda x: replay_key(x[1])):
        latest[u] = e
    index: dict[int, list[tuple[str, str]]] = {}
    for pg in char.get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                if c.get("u") is not None:
                    index.setdefault(int(c["u"]), []).append((c["a"], c.get("c") or ""))
    out: dict[str, tuple[str, str]] = {}
    notes: list[str] = []
    led = local_ledger_cells(book)
    for u, e in latest.items():
        ch = str(e.payload.get("shape") or "").strip()
        if ch and e.payload.get("reading"):          # 人裁带文意栏（混用字组）取文意栏，唯一取法 review.latest_human.effective_value
            from .review.latest_human import effective_value
            ch = effective_value(ch, {"reading": e.payload.get("reading")})
        if not ch or ch in PLACEHOLDERS or len(ch) != 1 and not ch.startswith(("[", "{")):
            continue
        hit = index.get(u) or []
        if len(hit) != 1:
            continue
        a_, cur = hit[0]
        if led is not None and led.get(u) is not None and led[u] != a_:
            notes.append(f"人裁扫落：u={u} 身份账里在 {led[u]}、book-text 里在 {a_}（账与文本格号不一致），不落")
            continue
        if cur == ch:
            continue
        if cur in PLACEHOLDERS:
            out[a_] = (ch, e.batch)
        else:
            notes.append(f"人裁扫落：u={u}（{a_}）人裁「{ch}」（{e.batch}）与 book-text 现字「{cur}」不同，改已有实字不自动落，留着要人看")
    return out, notes


def hand_cards_closable(ws: Path, text_id: str, chapter: str, cells, want: dict, char: dict, norm) -> dict[str, str]:
    """手挂卡（见 ``_is_hand_card``）里能由收单结案的格 {格: 说明}。口径同对账的「请选定卡」：开卡（这一段 open 的开出时刻）**之后**有人裁／读者票
    （非 AI 级），其字就是要落的人裁字，且书文现字＝它落进书文后的字（``codepoint_canon.text_matches_ruling``，不折叠异体）。开卡之前的旧裁定不能关
    （GM4 12-28；12-27 史記 34 的 97:6:20b／97:8:1a、殿本 6 张都是被开卡前的人裁关掉的）。读不到库＝一张也不关（卡留开，等对账）。"""
    from .codepoint_canon import text_matches_ruling, lands_as
    from .datastore.workcopy import data_dir
    from .review import pending_items as P, settle_sync as S
    data = data_dir(ws)
    store = P.ItemStore.open(data, text_id, chapter)
    hands = {}
    for a in cells:
        hit = [x for x in store.find(a) if x["state"] == "open"]
        if hit and _is_hand_card(hit[0]) and not _is_recheck(hit[0]) and hit[0].get("u") is not None:
            hands[a] = hit[0]
    if not hands:
        return {}
    try:
        from ._cv import central_marker
        from .datastore.connect import connect
        wsid = str((central_marker(ws) or {}).get("ws") or "")
        if not wsid:
            return {}
        events = S.load_events(connect(), wsid, sorted({int(it["u"]) for it in hands.values()}))
    except Exception as e:  # noqa: BLE001
        print(f"  ⚠ 手挂卡结案：读不到裁定（{type(e).__name__}），手挂卡都不由收单关（留给对账）")
        return {}
    aliases = S.alias_map_for(data)
    hist = S.read_histories(P.items_path(data, text_id, chapter)) if hasattr(P, "items_path") else {}
    cur = _cells(char)
    out: dict[str, str] = {}
    for a, it in hands.items():
        c = (want.get(a) or ("",))[0]
        if not c or not text_matches_ruling((cur.get(a) or {}).get("c"), c, norm, "human"):
            continue
        opened = S.open_run_start(hist.get(it["id"]) or [it]) or it.get("at") or ""
        evs = [e for e in events if int(e["u"]) == int(it["u"]) and S.key_is_cell(e.get("key"), chapter, a, aliases)
               and e.get("lv") in ("human", "reader") and e.get("shape")]
        later = [e for e in evs if str(e.get("voted_ts") or e.get("pick_ts") or e.get("ts") or "") > opened]
        if not later:
            continue
        last = max(later, key=S._ev_rank)
        if lands_as(last["shape"], norm, "human") == lands_as(c, norm, "human"):
            out[a] = f"手挂卡：开卡后（{opened}）有人裁 {last.get('id')}，字与书文一致"
    return out


def resolve_items(ws: Path, text_id: str, chapter: str, cells: dict[str, str], by: str, why: str, hand_ok=None) -> int:
    """这些格还开着的条目标已裁（只改条目，不再导整张单）。返回标了几条。手挂卡只有 ``hand_ok``（见 ``hand_cards_closable``）点名的才关。"""
    from .datastore.workcopy import data_dir
    from .review import pending_items as P
    data = data_dir(ws)
    store = P.ItemStore.open(data, text_id, chapter)
    n = 0
    skipped_recheck: list[str] = []
    from .review.settle_sync import named_close_filter                    # 点名关也走统一依据判断（GM4 #25）
    _want = [h["id"] for a_ in cells for h in store.find(a_) if h["state"] == "open"]
    _nf = named_close_filter(ws, data, text_id, chapter, store, _want) if _want else (set(), {})
    if _nf is None:
        print("⚠ 收单自动结案：依据读不到，本册不关任何条目", file=sys.stderr)
        return 0
    _ok_named, _refused = _nf
    if _refused:
        print(f"  收单自动结案：{len(_refused)} 格没有合格依据，不关：{'、'.join(sorted(set(_refused.values()))[:4])}")
    for a, ev in cells.items():
        hit = [x for x in store.find(a) if x["state"] in ("open", "withdrawn")]
        if hit and hit[0]["state"] == "open" and hit[0]["id"] not in _ok_named:
            continue
        if hit and hit[0]["state"] == "withdrawn":
            continue
        # 复审单（doc.recheck／pending_reason=recheck）是特意请人重看的，底下本来就有旧人裁：程序不替人关
        # （SJ 12-22：史記 01 u6904 被「早先人裁已落文本」关掉，by 还记成 sheldon）。只有重挂之后的新票才能关。
        if hit and (_is_recheck(hit[0]) or (_is_hand_card(hit[0]) and a not in (hand_ok or ()))):
            skipped_recheck.append(a)
            continue
        if hit:
            store.resolve(hit[0]["id"], by=by, event=ev or "", why=why)
            n += 1
    if skipped_recheck:
        print(f"  收单自动结案跳过复审单 {len(skipped_recheck)} 格：{'、'.join(skipped_recheck[:8])}{'…' if len(skipped_recheck) > 8 else ''}")
    if n:
        store.save()
    return n


def _is_hand_card(item: dict) -> bool:
    """人手／脚本挂的卡（src 以 human: 或 script: 开头，同 land.HAND_SRC）：是有人特意开来请人再选的，「早先人裁已落文本」不能替人关。
    12-27 09:38Z 史記 34 的 97:6:20b、97:8:1a（SJ 手挂，卡面写明 11 月人裁已过时，请选定）和殿本 6 张手挂卡就是这样被收单关掉的。"""
    return str(item.get("src") or "").startswith(("human:", "script:"))


def _is_recheck(item: dict) -> bool:
    doc = item.get("doc") or {}
    return bool(doc.get("recheck")) or doc.get("pending_reason") == "recheck"


def live_pending(text_id: str, chapter: str) -> dict | None:
    """读者侧待审（Worker /v1/web/pending-doc，由条目现拼，只含开着、没落定的格）。读失败返回 None（不当成没有待审）；没有待审返回 cells=[]。"""
    from .pending_doc import PendingDocError, fetch_pending_doc_n
    try:
        return fetch_pending_doc_n(text_id, int(chapter), timeout=30)
    except PendingDocError:
        return None


def collect_book(a, ws: Path, book: str) -> dict:
    """收一册；收完（不论要不要发站）把这册的出单版包解出来的目录删掉腾盘（``--keep-pack`` 留着），
    省得每册前手工 ``rm -rf _packs/*``（ZM 11-21）。

    ``--waive allow_lost_human_books=vol01,vol20 --ticket 号``：只对列出的册放行「丢人裁超上限」（等于这几册设
    ``GUJI_ALLOW_LOST_HUMAN=1``，用户 11-23 定 vol01／vol20 可以），别的册不受影响；定时任务用它。"""
    allow = {x.strip() for x in _waive.reason("allow_lost_human_books").split(",") if x.strip()}
    had = os.environ.get("GUJI_ALLOW_LOST_HUMAN")
    if book in allow:
        os.environ["GUJI_ALLOW_LOST_HUMAN"] = "1"
    try:
        return _collect_book_guarded(a, ws, book)
    finally:
        if book in allow:
            if had is None:
                os.environ.pop("GUJI_ALLOW_LOST_HUMAN", None)
            else:
                os.environ["GUJI_ALLOW_LOST_HUMAN"] = had


def _vol_never_published(vdir: Path, ch) -> bool:
    """这本书在书文仓里（有 index.json），但这一册一个文件都没有。书都找不到时返回 False（照旧挡住，别把取仓失败当未首发）。"""
    if not (vdir / "index.json").is_file():
        return False
    n = str(ch).lstrip("0")
    return not any(p.name.split(".", 1)[0].lstrip("0") == n for p in vdir.iterdir() if p.is_file())


def _collect_book_guarded(a, ws: Path, book: str) -> dict:
    try:
        res = _collect_book(a, ws, book)
    except Exception as e:  # noqa: BLE001 —— 并行时一册出错不拖垮别的册；原因落进结果
        import traceback
        traceback.print_exc()
        res = {"status": "blocked", "why": f"{type(e).__name__}: {str(e)[:400]}"}
    root = (getattr(a, "_pack_roots", None) or {}).get(book)
    if root and not getattr(a, "keep_pack", False) and res.get("status") in ("done", "synced", "to-publish", "to-sync"):
        d = Path(root) / book
        if "_packs" in Path(root).parts and d.is_dir():
            import shutil
            shutil.rmtree(d, ignore_errors=True)
            print(f"  已删本册出单版包解出的目录 {d}（--keep-pack 留）")
    return res


def _collect_book(a, ws: Path, book: str) -> dict:
    from .datastore.workcopy import data_dir
    from .online_lists import book_text_dir
    text_id, ch = a.text_id, chapter_of(book)
    os.environ["GUJI_WORKSPACE"] = str(ws)        # 本进程里取包、读事件、核格框也认这个工作区
    try:                                          # git 书：本机决定缓存要带齐中心库人裁，否则读者票会盖人裁（2027-01-01 康熙 03）
        from . import decisions_guard as _dg
        _dg.check(Path(ws), book, branch=os.environ.get("GUJI_DATA_BRANCH") or "main")
    except _dg.DecisionsStale as _e:
        return {"status": "blocked", "why": str(_e)}
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    env.setdefault("GUJI_ACTOR", "collect")
    print(f"\n== {book}（{text_id}/{ch}）")
    if getattr(a, "auto_h_batches", False):
        try:
            _skip_h: list[str] = []
            _auto = [b_ for b_ in auto_h_batches(book, skipped=_skip_h) if b_ not in (a.batch or [])]
            if _skip_h:
                print(f"  自动收单不带（黑名单，只列不落）：{'、'.join(sorted(_skip_h))}；要落请显式 --batch")
        except Exception as e:  # noqa: BLE001  读不到事件就当没有，不拖垮本册
            _auto = []
            print(f"  ⚠ 自动找 H- 手写人裁批失败（{type(e).__name__}: {str(e)[:200]}），这趟只落票")
        if _auto:
            import copy
            if not hasattr(a, "_pack_roots"):     # 副本与原对象共用同一个字典，收尾清包的 _collect_book_guarded 才看得到
                a._pack_roots = {}
            a = copy.copy(a)
            a.batch = [*(a.batch or []), *_auto]
            print(f"  自动带 H- 手写人裁批 {len(_auto)} 个：{'、'.join(_auto[:6])}{'…' if len(_auto) > 6 else ''}")

    # 1. 拉库（只一次）：条目、事件以库为准。没有整张单了：状态目录用固定键 RUN_KEY（一趟收完 verify 后旧进度留底、下趟从头）
    t = time.time()
    rev = RUN_KEY
    out = ws / "reports" / book / "_collect" / rev
    pre_state = out / "state.json"
    if not a.no_pull and not (not a.fresh and book not in (getattr(a, "_fresh_books", None) or ())
                               and "pull" in _load_state(pre_state).get("done", {})
                               and "sync" not in _load_state(pre_state)["done"]):
        if _pull(ws, env, 3):
            return {"status": "blocked", "why": _why("guji db pull 失败")}      # 拉不到就停：按 u 落字核「账 u→格号」用本机账，不拿旧账接着跑（GM2/GM4 12-23）
    elif a.no_pull:
        print("  ⚠ --no-pull：按 u 落字核身份账用的是本机已有的 feedback/uid，可能不是最新（误拦或漏拦）；真落字前先 guji db pull", flush=True)
    fresh = a.fresh or book in (getattr(a, "_fresh_books", None) or ())
    R = Run(out / "state.json", fresh or a.dry_run, a.dry_run)
    # 还没首发的册收到 sync 就结束（没有 verify），也算收完：不轮换的话下一趟 draft／write／book-text 全跳过，
    # 新票不落人裁却报 synced，首发后这册也不再落书文（CV0 来信 #234）
    unpub_done = R.done("sync") and bool(R.st["done"].get("book-text", {}).get("info", {}).get("unpublished"))
    if R.done("verify") or (R.done("sync") and R.st.get("no_publish")) or unpub_done:
        # 上一趟收完之后用户又投了票，这是新的一趟。旧进度留底，从头做
        if not a.dry_run:
            os.replace(out / "state.json", out / f"state-{time.strftime('%Y%m%dT%H%M%S')}.json")
        R = Run(out / "state.json", True, a.dry_run)
    R.st["no_publish"] = bool(a.no_publish)
    R.mark("pull", {}, t)

    # 2–3. 读票、落人裁
    draft = out / "draft"
    # 一册可能收好几趟：批次名带到分钟，免得撞名（ZM 以前手工加 b 后缀）
    batch = f"H-web-{book}-{dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d-%H%M')}"
    if R.done("draft"):
        R.skip("draft")
        pack, batch = R.st["done"]["draft"]["info"]["pack"], R.st["done"]["draft"]["info"]["batch"]
    else:
        t = time.time()
        pack = a.pack or _pack_for(book)
        # 旧单条目票并入前要核「页面显示字＝book-text 现格字」：先取最新 dev 的 char（ZM 11-23 vol01 职名页改号后落邻格）
        from .swap.booktext import _bt_dir, _worktree
        from .online_lists import book_text_dir as _btd
        _src = Path(a.book_text).resolve()
        _wt = Path(a.worktree or (str(_src) + "-collect")).resolve()
        _child = bool(getattr(a, "child", False))
        _worktree(_src, _wt, branch="collect-booktext" + (f"-{book}" if _child else ""),
                  sparse=(Path(_btd(".", text_id)).as_posix().lstrip("./"),), fetch=not _child)
        _cj = _bt_dir(_wt, text_id) / "default" / f"{ch}.char.json"
        cmd = [*GUJI, "cellvotes", "draft", book, "--site-book", text_id, "--chapter", ch, "--out", draft, "-w", ws,
               votes_from_flag(), "--items"]
        cmd += ["--pack", pack] if pack else ["--no-box-check"]
        if getattr(a, "policy", None):
            cmd += ["--policy", a.policy]
        if _cj.exists():
            cmd += ["--char-json", _cj]
        if a.batch or not getattr(a, "no_ai", False):
            cmd += ["--allow-empty"]          # 只落早先批次／AI 裁定时单上可能 0 票
        if _run(cmd, env, tries=3):
            return {"status": "blocked", "why": _why("cellvotes draft 失败（见上；0 票又没给 --batch 时也会停）"), "rev": rev}
        R.mark("draft", {"pack": pack, "batch": batch}, t)
    meta = json.loads((draft / "meta.json").read_text(encoding="utf-8")) if (draft / "meta.json").exists() else {}
    if not hasattr(a, "_pack_roots"):
        a._pack_roots = {}
    a._pack_roots[book] = meta.get("products_root")
    write_ledger(out, book, rev, meta)
    if a.dry_run:
        print(f"  --dry-run：不写人裁（可写 {meta.get('ready', 0)}、挂起 {meta.get('held', 0)}，见 {draft / 'report.md'}）")
    elif R.done("write"):
        R.skip("write")
    else:
        t = time.time()
        if meta.get("ready"):
            if _run([*GUJI, "cellvotes", "write", book, draft, "--batch", batch, "--reviewer", a.reviewer, "-w", ws], env, tries=3):
                return {"status": "blocked", "why": _why("cellvotes write 失败"), "rev": rev}
        R.mark("write", {"ready": meta.get("ready", 0), "held": meta.get("held", 0)}, t)

    # 4. 定字直接写 book-text
    from .swap.booktext import _bt_dir, _worktree, do_book
    src = Path(a.book_text).resolve()
    wt = Path(a.worktree or (str(src) + "-collect")).resolve()
    child = bool(getattr(a, "child", False))       # 多册并行的子进程：父进程已取过 dev，各册各用一个 worktree／分支
    landed: dict[str, str] = {}
    # 书文仓有这本书、但这一册从来没进过（还没首发）：没有书文可落，人裁已进账，首发时按账生成。照常往下推库。
    # 原来当「挡住」返回，库就没推，缓存里留着没推的改动，之后每轮拉库也失败（朱楓林集第 2 册从 12-25 卡到 12-29）。
    if not R.done("book-text") and not a.dry_run:
        t = time.time()
        _sp = (Path(book_text_dir(".", text_id)).as_posix().lstrip("./"),)
        _worktree(src, wt, branch="collect-booktext" + (f"-{book}" if child else ""), sparse=_sp, fetch=not child)
        if _vol_never_published(_bt_dir(wt, text_id) / "default", ch):
            print(f"  book-text：第 {ch} 册还没首发，只记账、不落书文")
            R.mark("book-text", {"landed": {}, "plan": {}, "unpublished": True}, t)
    if R.done("book-text") and not a.dry_run:
        R.skip("book-text")
        landed = R.st["done"]["book-text"]["info"].get("landed") or {}
    else:
        t = time.time()
        sp = (Path(book_text_dir(".", text_id)).as_posix().lstrip("./"),)
        _worktree(src, wt, branch="collect-booktext" + (f"-{book}" if child else ""), sparse=sp, fetch=not child)
        vdir = _bt_dir(wt, text_id) / "default"
        cf, cordf = vdir / f"{ch}.char.json", vdir / f"{ch}.cord.json"
        if not cf.exists() or not cordf.exists():
            return {"status": "blocked", "why": f"book-text dev 上没有 {cf.name}／{cordf.name}", "rev": rev}
        char = json.loads(cf.read_text(encoding="utf-8"))
        # 落什么字只认 seed_admit 同一口径的现行人裁（cv human_chars：过绑定表，valid／rebound 到现格才算，
        # 页表 rev 不符、撤库标记、被推翻的都不算），按绑定后的格号取。11-19 v0.4.66 按事件原格号取字，
        # ZM vol01 88:1:12a（rebound 到 13a）、18a（迁移锚，旧格网）会落错格。
        same_ids = consistent_cells(draft)
        votes_now = vote_chars(draft)
        fig_votes = vote_figures(draft)
        _ks = [str(c) for c in [*votes_now, *same_ids, *fig_votes]]
        # 格键是「页:列:格」才能取页；册启用 u 后键可能是 u（无冒号），取不出页就整册绑（慢但对）
        _pg = sorted({int(k.split(":")[0]) for k in _ks}) if all(k.split(":")[0].isdigit() and ":" in k for k in _ks) else None
        if a.batch:
            _pg = None
        got, miss, u_got, u_notes = {}, [], {}, []
        if a.batch:
            got, miss = batch_cells(book, a.batch, meta.get("products_root"))
            u_got, u_notes = batch_u_cells(book, a.batch, char)
        # 只落「只给 u 锚」的批次、没票、不落 AI：全书绑定表（QTW 004 要 30 多分钟）一格也用不上，不算
        _skip_hc = bool(a.batch and getattr(a, "no_ai", False) and not votes_now and not same_ids and not got and not fig_votes)
        hc_skip: dict = {}
        try:
            try:
                if _skip_hc:
                    print("  只有 u 锚批次事件、没票、--no-ai：不算全书绑定表")
                    hc = {}
                else:
                    hc = current_human(book, meta.get("products_root"), _pg, skipped=hc_skip)
            except RuntimeError as e:
                if "字块图拿不到" not in str(e):
                    raise
                # 新机器没有原图／字块缓存：自己补拉再算一遍（11-22 实测 source pull 4 s＋cache warm 1 s），不再停下来等人跑
                print(f"  缺字块图，自动 source pull＋cache warm {book} 后重算人裁")
                env_ = dict(os.environ)
                _run([*GUJI, "source", "pull", book, "-w", str(ws)], env_)
                _run([*GUJI, "cache", "warm", "--book", book, "-w", str(ws)], env_)
                hc_skip.clear()
                hc = current_human(book, meta.get("products_root"), _pg, skipped=hc_skip)
        except Exception as e:  # noqa: BLE001
            return {"status": "blocked", "rev": rev,
                    "why": f"现行人裁（human_chars）算不出来，不落 book-text：{type(e).__name__}: {str(e)[:300]}"}
        cells = {k: "票" for k in votes_now} | {k: "票与已有人裁一致" for k in same_ids if k not in votes_now}
        notes = []
        if a.batch:
            miss = [m for m in miss if not any(m.startswith(f"{k} 绑定") for k in u_got)]
            notes += miss + u_notes
            for k, v in got.items():
                cells.setdefault(k, v)
            for k, (_c, b_) in u_got.items():
                cells.setdefault(k, b_)
        want = {k: (hc[k], src) for k, src in cells.items() if k in hc and hc[k] not in PLACEHOLDERS}
        _lac = human_lacuna_cells(book, cells, hc)           # 人裁 confirm □（level=human）按阙文落；AI／机器的 □ 仍不落
        if _lac:
            want.update(_lac)
            print(f"  人裁阙文 □ 落 {len(_lac)} 格：{sorted(_lac, key=_key)[:8]}")
        # 图片格人裁（v=figure）：human_chars 不给字，按 nochar 绑到现格写 □（GM2 12-03，殿本 19 册 6 格）
        figs: dict[str, dict] = {}
        fcells = {k: "票" for k in fig_votes if k not in cells} | {k: v for k, v in cells.items() if k not in votes_now}
        if fcells:
            try:
                figs = current_figures(book, meta.get("products_root"), _pg)
            except Exception as e:  # noqa: BLE001
                figs = {}
                notes.append(f"图片格人裁算不出来（{type(e).__name__}: {str(e)[:200]}），这次不落")
            if a.dry_run:                          # 演练没写票：本轮图片格票按票算
                for k in fig_votes:
                    if k not in hc:
                        figs.setdefault(k, {"v": "figure"})
            fw, fnotes = figure_want(fcells, figs, hc)
            want.update(fw)
            notes += fnotes
            if fw:
                print(f"  图片格人裁落 □ {len(fw)} 格：{sorted(fw, key=_key)[:8]}")
        if a.batch:                                # 只给 u 锚的批次事件：按 u 直接查格（见 batch_u_cells）；绑定表认得的格以 human_chars 为准
            for k, (c_, b_) in u_got.items():
                if k not in want and c_ not in PLACEHOLDERS:
                    want[k] = (c_, b_)
        try:                                       # 人裁扫落：库里带 u 的人裁，book-text 现字是占位的，不管批次名都落（见 human_u_sweep）
            sw, sw_notes = human_u_sweep(book, char)
            n_sw = 0
            for k, v_ in sw.items():
                if k not in want and k not in cells:
                    want[k] = v_
                    n_sw += 1
            if n_sw:
                print(f"  人裁扫落（按 u，现字是占位）{n_sw} 格：{sorted(sw, key=_key)[:8]}")
            notes += sw_notes
        except Exception as e:  # noqa: BLE001
            notes.append(f"人裁扫落没做成（{type(e).__name__}: {str(e)[:120]}），这次不落")
        # 绑定表把别格的人裁绑到本格（脉经 11:12:2：第 的事件按格框绑到产物包的 2 号格，book-text 的 2 号格是 虚，
        # 11-30 每轮把虚写回第）：本轮票就落在这一格、现行人裁字却和票不同，且票的字不是占位，按本轮票（同格后到覆盖），
        # 不信绑定结果，并列进报告（GM4 11-30）
        from .charnorm import codepoints_of as _cp, load_norm as _ln
        try:
            _same = _ln(book, _cp(data_dir(ws), book)).same
        except Exception:  # noqa: BLE001
            _same = lambda p_, q_: p_ == q_  # noqa: E731
        for k, (c, _s) in votes_now.items():
            if k in want and c and c not in PLACEHOLDERS and not _same(want[k][0], c):
                notes.append(f"{k} 绑定给出的人裁字「{want[k][0]}」与本轮票「{c}」不同（疑似别格人裁按格框绑过来），按本轮票")
                want[k] = (c, "票（绑定与票不一致，按票）")
        if a.dry_run:                              # 演练没写票：这次新票按票上的字算（真跑时写完再从 human_chars 取）
            for k, (c, _) in votes_now.items():
                want[k] = (c, "票（未写）")
        # 旧 cv（<0.12.21）的放行名单让 AI 批次压人裁（12-23 已改）；留着按 u 复核，现行次序是
        # 用户本人裁定＞读者票＞AI（12-22 定，晚于 11-29 名单）。本轮票以外、由 human_chars 取来的字，按 u 再核一次最新人裁／读者票，
        # 字不同就不落（GM2 12-23 I2/B6，全唐文 021 u5570/u14646）。
        _hc_w = {k: v for k, v in want.items() if k in hc and k not in votes_now}
        if _hc_w:
            try:
                _hc_held = ai_overrides_pin(data_dir(ws), ch, char, _hc_w)
            except Exception as e:  # noqa: BLE001
                notes.append(f"人裁字按 u 复核失败（{type(e).__name__}: {str(e)[:150]}），human_chars 取来的 {len(_hc_w)} 格这次不落，下一趟再收")
                _hc_held = {k: "" for k in _hc_w}
            for k, m_ in _hc_held.items():
                if m_:
                    notes.append(m_.replace("AI 裁定", "human_chars 给的字（疑被 AI 放行批次压过人裁）"))
                want.pop(k, None)
        notes += unlanded_notes(cells, want, figs, hc, hc_skip)
        # AI 裁定（文意、终审看图）直接落，不等重放（用户 11-20 定）；真人票／现行人裁优先，AI 只补没人裁的格
        n_ai = 0
        ai_stats: dict = {}     # 收单留证：AI 落字各段数（GM3 恢复 AI 前要的 skip／拦挡数）
        rk: list = []
        if not getattr(a, "no_ai", False):
            pr = meta.get("products_root") or os.environ.get("GUJI_PRODUCTS_DIR")
            if not pr:
                notes.append("没有出单版产物根，AI 裁定这次不落")
            else:
                try:
                    from .charnorm import load_norm_strict as _lns
                    try:
                        _dd = data_dir(ws)
                    except SystemExit as _e:      # 读不到工作区会 SystemExit：改成可被下面 except 接住的错
                        from .charnorm import CodepointTableError as _CTE
                        raise _CTE(f"读不到工作区数据目录（{_e}）") from _e
                    _norm_ai = _lns(_dd, book)      # 读失败抛 CodepointTableError：下面 except 记「AI 裁定这次不落」，不当空表落旧码位（12-22）
                    _same_ai = _norm_ai.same
                    ai, ai_notes = ai_ruling_chars(pr, book, rekey=rk, same=_same_ai, norm=_norm_ai)
                except Exception as e:  # noqa: BLE001
                    ai, ai_notes = {}, [f"AI 裁定读不出来（{type(e).__name__}: {str(e)[:200]}），这次不落"]
                notes += ai_notes
                n_gate = sum(1 for x in ai_notes if "不过放行闸" in x and NO_NOTE_TAG not in x)
                n_nonote = sum(1 for x in ai_notes if NO_NOTE_TAG in x)
                n_vis = sum(1 for x in ai_notes if "不过放行闸" in x and " 看图裁定（" in x)
                ai_stats.update({"gate": n_gate, "gate_wenyi": n_gate - n_vis, "gate_vis": n_vis, "gate_nonote": n_nonote})
                if n_gate:
                    print(f"  AI 放行闸挡下 {n_gate} 格留待审（AI 字须等于机器首选或整理本字，己已巳、日曰例外）"
                          + f"：文意路 {n_gate - n_vis}、看图路 {n_vis}"
                          + (f"；其中 {n_nonote} 格{NO_NOTE_TAG}" if n_nonote else ""))
                skip_ai = ai_exclude_cells(book) | ai_exclude_file_cells(text_id, ch)
                def _ai_ts():       # 整本书一级缓存（GM4 12-25：别每章重读事件库）；读失败记空表，这一趟不再重试
                    if book not in _AI_TS_BOOK_CACHE:
                        try:
                            _AI_TS_BOOK_CACHE[book] = ai_ruling_ts(book)
                        except Exception:  # noqa: BLE001
                            _AI_TS_BOOK_CACHE[book] = {}
                    return _AI_TS_BOOK_CACHE[book]
                ai_stats.update({"cand": len(ai), "by_human": 0, "skip_person": 0, "excluded": 0})
                try:
                    _pin_held = ai_overrides_pin(data_dir(ws), ch, char, {k: v for k, v in ai.items() if k not in hc and k not in want and k not in cells})
                except Exception as e:  # noqa: BLE001
                    # 查不了就这批 AI 字全不落（人裁查不到就放行正是要防的事），下一趟再收
                    notes.append(f"AI 落字前查按 u 的人裁／读者票失败（{type(e).__name__}: {str(e)[:150]}），这批 AI 字全不落，下一趟再收")
                    _pin_held = {k: "" for k in ai}
                try:        # 用户切坏／认不出／残坏票之后没重切的格：AI 字不落（GM3 12-25，与 land-web 同一判断函数）
                    from .human_follow import nonchar_held_cells
                    _nc_held = nonchar_held_cells(data_dir(ws), ch, char, [k for k in ai if k not in _pin_held])
                except Exception as e:  # noqa: BLE001
                    notes.append(f"AI 落字前查用户非字票失败（{type(e).__name__}: {str(e)[:150]}），这批 AI 字全不落，下一趟再收")
                    _nc_held = {k: "" for k in ai}
                ai_stats["nc_held"] = len(_nc_held)
                _cd_held = ai_card_held(ai, char, ch, book, _ai_ts, skip=set(_pin_held) | set(_nc_held), data=data_dir(ws))
                ai_stats["card_held"] = len(_cd_held)
                ai_stats["pin_held"] = len(_pin_held)
                for k, v in ai.items():
                    if k in hc or k in want or k in cells:
                        ai_stats["by_human"] += 1
                        continue
                    if k in _pin_held:
                        if _pin_held[k]:
                            notes.append(_pin_held[k])
                        continue
                    if k in _nc_held:
                        if _nc_held[k]:
                            notes.append(f"AI 裁定 {k}：{_nc_held[k]}")
                        continue
                    if k in _cd_held:
                        if _cd_held[k]:
                            notes.append(f"AI 裁定 {k}：{_cd_held[k]}")
                        continue
                    if k in hc_skip and ai_blocked_by_skip(k, hc_skip, _ai_ts()):
                        ai_stats["skip_person"] += 1
                        notes.append(f"AI 裁定 {k} 这格现行人裁是人跳过（v=skip），AI 字不落，等重放退回待审")
                        continue
                    if k in hc_skip:
                        ai_stats["later_than_skip"] = ai_stats.get("later_than_skip", 0) + 1   # AI 裁定晚于人跳过：放行（单列给 GM3）
                    if k in skip_ai:
                        ai_stats["excluded"] += 1
                        notes.append(f"AI 裁定 {k} 在排除名单（GUJI_AI_EXCLUDE），不落")
                        continue
                    want[k] = v
                    n_ai += 1
            print(f"  AI 裁定可直接落 {n_ai} 格（人裁优先；--no-ai 关）")
        from .charnorm import load_norm, required_norm
        try:
            _dd = data_dir(ws)
        except SystemExit:
            _dd = None
        extra = required_norm(_dd, book).map if _dd is not None else {}     # 12-28：该有读不到抛 NormMissing，不退字面比
        same = load_norm(book, extra).same
        try:
            box = _box_problem_fn(book, meta.get("products_root"), cordf)
        except Exception as e:  # noqa: BLE001
            print(f"  ⚠ 核不了格框（{e}）：全部按「等重放」处理，不写 book-text")
            box = lambda _a: "核不了格框"  # noqa: E731
        if a.batch and u_got:                      # u 直接在 book-text 里查到的格，格号就是 book-text 自己的，不用产物核格框
            _box0 = box
            box = lambda _a: None if _a in u_got else _box0(_a)  # noqa: E731
        try:                                       # 票的 u 与框所在格的 u 不一致：不落，交待审（见 u_conflicts）
            from ._cv import EventLog, feedback_root, book_bindings
            _pgs = sorted({int(k.split(":")[0]) for k in want})
            try:
                _rows = book_bindings(book, pages=_pgs, by_u="prefer") if _pgs else {}
            except TypeError:                      # cv < 0.10.5 没有 by_u：退回老调法
                _rows = book_bindings(book, pages=_pgs) if _pgs else {}
            _evs = {e.id: e for e in EventLog(feedback_root()).iter_all() if e.target.key.startswith(f"{book}:")} if _rows else {}
            for k_, why_ in u_conflicts(book, want, char, _rows, _evs).items():
                notes.append(f"{k_} {why_}，不落")
                want.pop(k_, None)
        except Exception as e:  # noqa: BLE001
            notes.append(f"u 一致性核对没做成（{type(e).__name__}: {str(e)[:120]}），这次不挡")
        try:                                       # 0.8.110 前写进库的「切分档带字、字≠现字」旧人裁：跳过并列出（跳过表见 feedback/seg_shown.py）
            from .feedback.seg_shown import blocked as _seg_blocked
            _u_of = {c["a"]: c.get("u") for pg in char.get("pages") or [] for col in pg.get("columns") or [] for c in col.get("cells") or []}
            for k_ in list(want):
                why_ = _seg_blocked(book, _u_of.get(k_), str(want[k_][0]))
                if why_:
                    notes.append(f"{k_} {why_}，不落")
                    want.pop(k_, None)
        except Exception as e:  # noqa: BLE001
            notes.append(f"切分档旧人裁跳过表没读成（{type(e).__name__}: {str(e)[:120]}），这次不挡")
        try:                                       # 不落人裁格.tsv（land-web 早有）：collect 同口径，按 u 挡住的人裁字不落（全唐文 004 的 3 格人裁「別」，用户统一用「别」，GM2 12-24）
            from .ai_hold import blocked_human
            _uu = {c_["a"]: c_.get("u") for pg_ in char.get("pages") or [] for col_ in pg_.get("columns") or [] for c_ in col_.get("cells") or []}
            for k_ in list(want):
                if isinstance(_uu.get(k_), int) and blocked_human(text_id, ch, _uu[k_]):
                    notes.append(f"{k_} 在不落人裁格.tsv，人裁字不落")
                    want.pop(k_, None)
        except Exception as e:  # noqa: BLE001
            notes.append(f"不落人裁格核对没做成（{type(e).__name__}: {str(e)[:120]}），这次不挡")
        try:                                       # 页闸（12-24 GM2）：账与书文这页有真错位格就整页不落，其余页照常；跳过的不写事件、页对上后下一趟补落
            from . import page_gate as _pgt
            _bad_pg, _gn = _pgt.gate_vol(book, _pgt.load_local_ledger(book), char)
        except Exception as e:  # noqa: BLE001
            _bad_pg, _gn = None, f"{book}：页闸读账失败（{type(e).__name__}: {str(e)[:120]}），整册不落"
        if _gn:
            notes.append(_gn)
        if _bad_pg is None:
            notes.append(f"页闸：{book} 整册这次不落（{len(want)} 格晚落）")
            want = {}
        elif _bad_pg:
            want, _held_pg = _pgt.apply_to_cells(want, _bad_pg)
            for _p, _ks in sorted(_held_pg.items()):
                _usr = [k_ for k_ in _ks if k_ in votes_now]
                notes.append(f"页闸跳过：册{book} 页{_p} 账与书文错位 {_bad_pg[_p]['n']} 格（{dict(_bad_pg[_p]['classes'])}），这次晚落 {len(_ks)} 格"
                             + (f"；其中本轮票 {len(_usr)} 格（含用户本人票须单看）：{_usr[:6]}" if _usr else ""))
        try:                                       # 页／u 停落名单（GM4 12-24，land_stop；GUJI_LAND_STOP=list 才生效）：任何来源、任何级别都不落，名单读不出这四本整本不落
            from . import land_stop as _lst
            if _lst.active() and _lst.known(text_id):       # 书性质表登记的、或名单／登记表里出现过的书都过（不只四本；换图页清单可能含别的书，CV0 12-25）
                _uu2 = {c_["a"]: c_.get("u") for pg_ in char.get("pages") or [] for col_ in pg_.get("columns") or [] for c_ in col_.get("cells") or []}
                want, _held_st = _lst.filter_cells(text_id, book, want, _uu2)
                from .retired_env import reject as _reject_env
                _reject_env("GUJI_LAND_STOP_COLLECT", "不用设：这四本收单路一律不落，走 land-web 逐格比框落")
                if want and text_id in _lst.COVERED:        # 第二道（CV0 12-24）：收单这条路没有「投票时的框」可比，比不了就当对不上；四本改走 land-web 逐格比框（GUJI_LAND_STOP_COLLECT=1 才放收单落字）
                    notes.append(f"停落名单第二道：册{book} 收单路没有投票时的框，比不了，{len(want)} 格不落（走 land-web 逐格比框落）：{sorted(want)[:8]}")
                    want = {}
                if _held_st:
                    notes.append(f"停落名单跳过：册{book} {len(_held_st)} 格（{sorted(set(_held_st.values()))[:2]}），不写事件、不标已消费，名单行撤掉后下一趟补落：{sorted(_held_st)[:8]}")
        except Exception as e:  # noqa: BLE001
            if _covered_or_unreadable(text_id) and os.environ.get("GUJI_LAND_STOP", "").strip().lower() == "list":
                notes.append(f"停落名单核对没做成（{type(e).__name__}: {str(e)[:120]}），这四本整本不落")
                want = {}
        from . import text_pack_gate as _tpg      # 书文没跟上现行 main 包（对不上／未检）：这册本轮不落，对上了下一趟自动补收（GM2 12-28）
        try:
            from .datastore.workcopy import data_dir as _dd_
            _tp_data = _dd_(ws)
        except BaseException:  # noqa: BLE001 —— SystemExit 也算读不到
            _tp_data = None
        want = _tpg.gate_want(text_id, book, vdir, want, notes, wsdir=ws, char_doc=char, datadir=_tp_data)
        want = _tpg.gate_cells(text_id, book, vdir, _tp_data, want, notes, wsdir=ws, char_doc=char)
        from .feedback.lenient_events import hold_bad_cells      # 决定行读不出的格：不放也不盖（CV0 来信 #236）
        want, _bad_held = hold_bad_cells(ch, want, char, notes)
        same_ids = {k: v for k, v in same_ids.items() if k not in _bad_held}
        plan = plan_edits(char, want, box, same, book=book)
        plan["later_edit"] = []
        if plan["apply"]:          # 裁定之后书文又改过的格不落（旧批每轮重放会把改对的字改回去；全唐文 028／045，12-29）
            try:
                _L = importlib.import_module("guji_manager.land_web")          # 晚绑定：免得 collect 与 land_web 成环
                from .swap.booktext import _bt_dir as _btdir
                _hist = _L.partial_clone(Path(tempfile.gettempdir()) / f"guji-bt-history-{text_id}-{ch}",
                                         _git_out(wt, "remote", "get-url", "origin"))
                _u = {c_["a"]: c_.get("u") for pg_ in char.get("pages") or [] for col_ in pg_.get("columns") or [] for c_ in col_.get("cells") or []}
                _ai_t = {}
                if any(str(x[3]).startswith("AI") for x in plan["apply"]):
                    _ai_t = ai_ruling_ts(book)
                plan["apply"], plan["later_edit"] = _L.hold_reverts(
                    _hist, f"{_btdir(wt, text_id).relative_to(wt).as_posix()}/default/{ch}.char.json", ch, plan["apply"], _u,
                    text_id=text_id, vote_ts=_vote_times(draft), ai_ts=_ai_t, same=same)
            except Exception as e:  # noqa: BLE001 —— 查不成：改已有字的格这次都不落，下一趟再查
                _why_h = f"裁定后改没改查不成（{type(e).__name__}: {str(e)[:120]}）"
                _keep = [x for x in plan["apply"] if x[1] in ("", "□", "〓")]
                plan["later_edit"] = [(*x[:4], _why_h) for x in plan["apply"] if x not in _keep]
                plan["apply"] = _keep
            if plan["later_edit"]:
                notes.append(f"裁定后书文改过或查不清，{len(plan['later_edit'])} 格不落（累积清单见 ops/ruling_unlanded 每日出单；要落请用户重新裁一次）："
                             + "；".join(f"{x[0]} {x[1]}→{x[2]} {x[4]}" for x in plan["later_edit"][:6]))
        if a.dry_run:                              # 演练多报 AI 段：会落／留现字／同义异体／与整理本不同（只读；真跑不走这里）
            try:
                _head, _rows = ai_dryrun_report(text_id, book, char, plan, ai_stats, notes, same, ai if not getattr(a, 'no_ai', False) else None)
                print("  " + _head, flush=True)
                _dd_dir = out / "draft"
                _dd_dir.mkdir(parents=True, exist_ok=True)
                (_dd_dir / "ai_dryrun.tsv").write_text("格\tu\t类\t现字\tAI字\t整理本字\t依据\t说明\n" + "".join("\t".join(map(str, r)) + "\n" for r in _rows), encoding="utf-8")
                (_dd_dir / "ai_dryrun.md").write_text(_head + "\n", encoding="utf-8")
            except Exception as e:  # noqa: BLE001
                print(f"  ⚠ AI 段演练报告没做成（{type(e).__name__}: {str(e)[:200]}）", flush=True)
        if plan["ai_keep"]:                        # 疑刻本异文单列表（收单路径没有载荷，库首位项留空）
            from .cand_gate import suspect_log
            suspect_log([(book, x[0], "", x[1], x[2], "收单", "", "", "") for x in plan["ai_keep"]])
        rep = {k: [list(x) for x in v] for k, v in plan.items()}
        (out / "落文本.json").write_text(json.dumps({"plan": rep, "notes": notes}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  定字 {len(want)} 格：要写 {len(plan['apply'])}、已一致 {len(plan['already'])}、格框对不上等重放 "
              f"{len(plan['layout'])}、以图代字格 {len(plan['fig'])}、book-text 无此格 {len(plan['missing'])}")
        for x in plan["layout"][:8]:
            print(f"    等重放 {x[0]}「{x[2]}」：{x[4]}")
        for m in notes[:8]:
            print(f"    {m}")
        info = {"landed": {}, "plan": {k: len(v) for k, v in plan.items()}}
        write_ledger(out, book, rev, meta, plan={k: len(v) for k, v in plan.items()}, want=len(want), n_ai=n_ai, ai_stats=ai_stats,
                     apply_cells=[[x[0], x[1], x[2], x[3]] for x in plan["apply"]], ai_notes=[n for n in notes if str(n).startswith("AI ")][:300])
        cef = vdir / f"{ch}.char-edits.json"
        ce_doc = json.loads(cef.read_text(encoding="utf-8")) if cef.exists() else None
        ce_new, plan["apply"], ce_notes, ce_changed = reconcile_char_edits(ce_doc, plan["apply"], f"collect {rev}")
        for m in ce_notes:
            print(f"    {m}")
        notes += ce_notes
        if plan["apply"]:
            if ce_changed:                         # 与落字同一提交（do_book 出错会 checkout 回去）
                if ce_new is None:
                    cef.unlink()
                else:
                    cef.write_text(json.dumps(ce_new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            new_char = apply_edits(char, plan["apply"])
            exp = out / "export"
            exp.mkdir(parents=True, exist_ok=True)
            from .formats.guji_char_cord import dumps
            new_char["version"] = char.get("version", new_char.get("version"))
            (exp / f"{ch}.char.json").write_text(dumps(new_char), encoding="utf-8", newline="\n")
            (exp / f"{ch}.cord.json").write_bytes(cordf.read_bytes())
            srcs = sorted({x[3].split("/")[0] for x in plan["apply"]})
            n_ai_apply = sum(1 for x in plan["apply"] if x[3].startswith("AI"))
            # 版本记录要带出处号（book-text check_cell_provenance：evt_／cr:i:／op_／rNNN／GUJI-n）：手写人裁批名（H-…）前加 evt_，
            # 事件号形如 evt_<批>_000001，批名前缀就是出处（SJ 12-22 04 册 3718b2e91e「缺出处」）
            srcs_p = [("evt_" + x if x.startswith("H-") else x) for x in srcs]
            note = (f"{book} 收单 {rev}：人裁定字直接落 {len(plan['apply'])} 格（{'、'.join(srcs_p)}"
                    + (f"，其中 AI 裁定 {n_ai_apply} 格" if n_ai_apply else "") + "），不重放"
                    + (f"；批次 {batch}" if meta.get("ready") else ""))
            title = (f"{book}：收单 {rev} 人裁定字 {len(plan['apply']) - n_ai_apply} 格"
                     + (f"＋AI 裁定 {n_ai_apply} 格" if n_ai_apply else "") + "直接落文本（patch）")
            r = do_book(wt, ws, book, text_id, exp, note=note, push=not (a.no_push or a.dry_run), pending={}, out_dir=out / "book-text",
                        merge=False, title=title, store_lineage=False, source="collect",
                        detail=[f"人裁定字 {len(plan['apply'])} 格：" + "、".join(f"{x[0]} {x[1] or '□'}→{x[2]}" for x in plan["apply"][:40])
                                + ("…" if len(plan["apply"]) > 40 else ""),
                                f"来源：{'、'.join(srcs)}；已一致 {len(plan['already'])} 格，格框对不上等重放 {len(plan['layout'])} 格"])
            print(f"  book-text：{r['status']} {r.get('why', '')} {r.get('pr', '')}")
            if r["status"] not in ("pushed", "committed", "pr-opened", "pr-needed"):
                (out / "book-text-问题.txt").write_text(str(r.get("why")) + "\n" + "\n".join(r.get("problems") or []), encoding="utf-8")
                return {"status": "book-text-" + r["status"], "why": r.get("why"), "rev": rev}
            info.update(status=r["status"], commit=r.get("commit"), pr=r.get("pr"), branch=r.get("branch"))
            try:                                   # C9：落后读回，只报不挡（报在输出、落文本读回.json 和 info["readback"]）
                rbk = collect_readback(vdir, ch, plan, want, same)
                info["readback"] = rbk
                (out / "落文本读回.json").write_text(json.dumps(rbk, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"  读回：定字 {rbk['want']} 格，账{'平' if rbk['balanced'] else '不平（差 %d）' % rbk['unaccounted']}；"
                      f"重读 book-text {rbk['text']['ok']}/{rbk['text']['n']} 格与要落的字一致"
                      + ("" if not rbk["text"]["bad"] else f"，不一致 {len(rbk['text']['bad'])} 格：{rbk['text']['bad'][:3]}"))
            except Exception as e:  # noqa: BLE001
                print(f"  读回没做成（不影响落字）：{type(e).__name__}: {str(e)[:100]}")
            if r.get("needs_review"):
                info["needs_review"] = r["needs_review"]
                (out / "needs_review.tsv").write_text("说明\n" + "\n".join(r["needs_review"]) + "\n", encoding="utf-8")
            info["landed"] = {x[0]: x[2] for x in plan["apply"]}
            info["ai_landed"] = {x[0]: x[3] for x in plan["apply"] if x[3].startswith("AI")}
        landed = info["landed"]
        # 提示词改版／字组改名、窗口没变的文意裁定：按现行组／版本补写一条（下次重放即命中，不用另跑 rulings-hits --rekey）
        hit = {x[0] for x in plan["apply"] + plan["already"]}
        rk = [(q, v) for q, v in rk if bare(q["cell"]) in hit]
        if rk and not a.dry_run:
            info["rekeyed"] = write_rekeys(book, rk)
            print(f"  提示词改版、窗口没变的文意裁定按现行版本补键 {info['rekeyed']} 条")
        elif rk:
            print(f"  --dry-run：提示词改版、窗口没变的文意裁定 {len(rk)} 条，真跑时补键")
        # AI 落的格不在单上结案：用户之后投票仍以票为准（下一轮重放后这格自然不再待审）
        from .charnorm import load_norm_strict            # 结案比「落进书文后的字」，归一表读不到就停这一册（不当空表，GM4 12-28）
        _norm_c = load_norm_strict(data_dir(ws), book)
        info["batch_cells"] = batch_close_cells(plan, same_ids, want, char, norm=_norm_c)
        info["hand_ok"] = hand_cards_closable(ws, text_id, ch, info["batch_cells"], want, char, _norm_c) if not a.dry_run else {}
        if a.dry_run:
            print(f"  --dry-run 到此为止：book-text 改动提交在 {wt}（没推），计划见 {out / '落文本.json'}")
            return {"status": "dry-run", "rev": rev, "plan": info["plan"], "worktree": str(wt)}
        R.mark("book-text", info, t)

    # 5. --batch 落的格：单上还开着的条目结案（票的条目 write 已结）
    if R.done("resolve"):
        R.skip("resolve")
    else:
        t = time.time()
        bc = R.st["done"]["book-text"]["info"].get("batch_cells") or {}
        n = resolve_items(ws, text_id, ch, {a_: "" for a_ in bc}, by="收单程序", why=f"收单 {rev}：早先人裁已落文本",
                          hand_ok=set(R.st["done"]["book-text"]["info"].get("hand_ok") or {})) if bc else 0
        R.mark("resolve", {"n": n}, t)

    # 6. 推库（只一次）；并行子进程不推，父进程等各册都到这一步统一推一次
    if child and not R.done("sync"):
        return {"status": "to-sync", "rev": rev, "landed": len(landed)}
    if R.done("sync"):
        R.skip("sync")
    else:
        t = time.time()
        rc_sync = _run([*GUJI, "db", "sync", "-w", ws], env, tries=4)
        if rc_sync == 75:   # 写库锁被别人持着（0.8.111 起 db sync 硬拦）：不算失败、不重试整册，票留游标下轮再推
            return {"status": "locked", "why": _why("写库锁被别人持着，这册没推库；票留游标，下轮再推"), "rev": rev}
        if rc_sync:
            return {"status": "blocked", "why": _why("guji db sync 四次都失败，原命令再跑会从推库接着做"), "rev": rev}
        R.mark("sync", None, t)

    # 7. 只发这一章，核线上单（多册时由 cmd_collect 最后一起发一次，见 publish_and_verify）
    if R.st["done"].get("book-text", {}).get("info", {}).get("unpublished"):
        n_wait = int((R.st["done"].get("write", {}).get("info") or {}).get("ready") or 0)
        print(f"  第 {ch} 册还没首发：本趟人裁 {n_wait} 条已记账，书文待首发时落；不触发网站发布")
        return {"status": "synced", "rev": rev, "landed": 0, "unpublished": True, "wait_first_publish": n_wait}
    if a.no_publish:
        print("  --no-publish：不触发网站发布（每日 proofing-sync 兜底）")
        return {"status": "synced", "rev": rev, "landed": len(landed)}
    if getattr(a, "_defer_publish", False):
        return {"status": "to-publish", "rev": rev, "landed": len(landed)}
    return publish_and_verify(a, ws, [book])[book]


# ───────────────────────── 对账表（票 → 事件 → book-text） ─────────────────────────

LEDGER_COLS = (("votes", "收件箱票"), ("valid", "有效票"), ("old_landed", "旧单并入"), ("old_blocked", "旧单挡下"),
               ("stale_votes", "票早于人裁"), ("waiting", "等多人"), ("ready", "写人裁"), ("held", "挂起"), ("skipped", "跳过"),
               ("apply", "写book-text"), ("already", "已一致"), ("layout", "等重放"), ("fig", "以图代字"), ("missing", "无此格"))


def ledger_of(book: str, rev: str, meta: dict, plan: dict | None = None, want: int | None = None, n_ai: int | None = None,
              ai_stats: dict | None = None, apply_cells: list | None = None, ai_notes: list | None = None) -> dict:
    """一册一趟的票账：收件箱票 → 有效 → 策略（等多人）→ 分流（写人裁／挂起／跳过）→ book-text（写／已一致／等重放…）。
    票按「人×格」计，之后按格计；两段口径不同，不强求相加，但每一段都有数。"""
    sk = meta.get("skipped")
    return {"book": book, "rev": rev, "votes": meta.get("n_raw", 0), "valid": meta.get("n_votes", 0),
            "old_landed": meta.get("old_landed", 0), "old_blocked": meta.get("old_sheet", 0),
            "waiting": meta.get("waiting", 0), "stale_votes": meta.get("stale_votes", 0), "ready": meta.get("ready", 0), "held": meta.get("held", 0),
            "skipped": len(sk) if isinstance(sk, list) else (sk or 0), "policy": meta.get("policy", "auto"),
            **({"want": want, "ai": n_ai, **{k: (plan or {}).get(k, 0) for k in ("apply", "already", "layout", "fig", "missing")},
                **({"ai_stats": ai_stats} if ai_stats else {}),
                **({"apply_cells": apply_cells} if apply_cells else {}), **({"ai_notes": ai_notes} if ai_notes else {})}
               if plan is not None else {})}


def write_ledger(out: Path, book: str, rev: str, meta: dict, **kw) -> None:
    try:
        out.mkdir(parents=True, exist_ok=True)
        p = out / "ledger.json"
        new = ledger_of(book, rev, meta, **kw)
        if "apply" not in new and p.exists():          # 续跑跳过了落文本那步：保留上次已记的 book-text 各段
            try:
                old = json.loads(p.read_text(encoding="utf-8"))
                new = {**{k: v for k, v in old.items() if k in ("want", "ai", "ai_stats", "apply_cells", "ai_notes", "apply", "already", "layout", "fig", "missing")}, **new}
            except (OSError, ValueError):
                pass
        p.write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def render_ledger(rows: list[dict], status: dict[str, str] | None = None) -> str:
    """每册一行的 TSV（也直接打印）。``status`` 是各册本趟结果。"""
    head = ["册", "单版", *[t for _, t in LEDGER_COLS], "状态"]
    L = ["\t".join(head)]
    tot = {k: 0 for k, _ in LEDGER_COLS}
    for r in rows:
        L.append("\t".join([r["book"], str(r["rev"]), *[str(r.get(k, "-")) for k, _ in LEDGER_COLS], (status or {}).get(r["book"], "")]))
        for k in tot:
            tot[k] += int(r.get(k) or 0)
    L.append("\t".join(["合计", "", *[str(tot[k]) for k, _ in LEDGER_COLS], ""]))
    return "\n".join(L)


def print_ledger(ws: Path, res: dict, run_log: Path) -> None:
    rows = []
    for b, v in res.items():
        p = ws / "reports" / b / "_collect" / str(v.get("rev") or "") / "ledger.json"
        if v.get("rev") and p.exists():
            rows.append(json.loads(p.read_text(encoding="utf-8")))
    if not rows:
        return
    txt = render_ledger(rows, {b: v.get("status", "") for b, v in res.items()})
    print("\n== 票账（每册：票→事件→book-text 各段数量；票按人×格、后段按格）\n" + txt)
    try:
        run_log.with_suffix(".ledger.tsv").write_text(txt + "\n", encoding="utf-8")
    except OSError:
        pass


def needs_review_of(ws: Path, res: dict) -> dict[str, list[str]]:
    """各册本趟要交项目确认的格（要看图或前后文的，总管不定）：落文本时账不平的格（``needs_review.tsv``）、
    旧单被挡的票（``old_sheet.tsv``：图变了／撤下）、被人裁让位的旧票（``stale_votes.tsv``）。"""
    out: dict[str, list[str]] = {}
    for b, v in res.items():
        d = ws / "reports" / b / "_collect" / str(v.get("rev") or "")
        if not v.get("rev"):
            continue
        rows: list[str] = []
        for fn, tag in (("needs_review.tsv", "落字≠人裁／手改"), ("draft/old_sheet.tsv", "旧单票挡下"), ("draft/stale_votes.tsv", "票早于人裁，让位")):
            p = d / fn
            if p.exists():
                rows += [f"{tag}：" + ln.replace("\t", " | ") for ln in p.read_text(encoding="utf-8").splitlines()[1:] if ln.strip()]
        if rows:
            out[b] = rows
    return out


HANDOFF_HEAD = ["类别", "格号", "票", "读者当时看到的字", "book-text 现字", "票时间", "说明"]


def handoff_rows(ws: Path, book: str, rev: str) -> list[list[str]]:
    """一册的「交项目确认」清单转成 tsv 行（列见 ``HANDOFF_HEAD``），项目拿到就能按格看图，不用去执行机找文件。"""
    import re
    d = ws / "reports" / book / "_collect" / rev
    rows: list[list[str]] = []

    def lines(fn):
        p = d / fn
        return [ln.split("\t") for ln in p.read_text(encoding="utf-8").splitlines()[1:] if ln.strip()] if p.exists() else []
    for c in lines("needs_review.tsv"):
        rows.append(["落字≠人裁／手改", c[0], "", "", "", "", " | ".join(c[1:])])
    for c in lines("draft/old_sheet.tsv"):          # 现格 投票时格 投票时单 票 当年人裁 挡下原因
        c += [""] * (6 - len(c))
        m = re.search(r"页面显示字「(.*?)」.*?现格字「(.*?)」", c[5])
        day = re.search(r"(\d{4}-\d\d-\d\d)", c[4])
        rows.append(["旧单票挡下", c[0], c[3], m.group(1) if m else "", m.group(2) if m else "", day.group(1) if day else "",
                     f"{c[5]}（投票时格 {c[1]}，单 {c[2]}，批次事件 {c[4]}）"])
    for c in lines("draft/stale_votes.tsv"):        # 格位 票 票时间(ms) 现行人裁 人裁时间
        c += [""] * (5 - len(c))
        try:
            ts = dt.datetime.fromtimestamp(int(c[2]) / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            ts = c[2]
        rows.append(["票早于人裁，让位", c[0], c[1], "", "", ts, f"现行人裁 {c[3]}（{c[4]}），按新的判定走，票未写"])
    return rows


def write_handoff(ws: Path, res: dict, outdir: Path) -> list[Path]:
    """每册写 ``<册>-交项目确认.tsv``（覆盖更新）到 outdir；返回写了的文件。没有待确认项的册，已有的旧文件删掉。"""
    outdir.mkdir(parents=True, exist_ok=True)
    out = []
    for b, v in res.items():
        if not v.get("rev"):
            continue
        rows = handoff_rows(ws, b, str(v["rev"]))
        p = outdir / f"{b}-交项目确认.tsv"
        if not rows:
            p.unlink(missing_ok=True)
            continue
        p.write_text("\n".join("\t".join(r) for r in [HANDOFF_HEAD, *rows]) + "\n", encoding="utf-8")
        out.append(p)
    return out


def push_handoff(outdir: Path, files: list[Path]) -> str:
    """outdir 在一个 git 检出（ai-team）里：提交、rebase、推 main。失败只报不拦。"""
    from . import dryguard
    dryguard.guard("交项目确认清单 git push")
    def g(*args):
        return subprocess.run(["git", "-C", str(outdir), *args], capture_output=True, text=True)
    g("add", "-A", ".")
    if not g("status", "--porcelain", "--", ".").stdout.strip():
        return "无变化"
    g("commit", "-q", "-m", "交项目确认清单更新（收单自动）：" + "、".join(p.stem.split("-")[0] for p in files))
    for i in range(4):
        g("pull", "-q", "--rebase", "origin", "main")
        r = g("push", "-q", "origin", "HEAD:main")
        if r.returncode == 0:
            return "已推 main"
        time.sleep(2 ** i)
    return "推送失败：" + r.stderr.strip()[-200:]


def sweep_unconsumed(ws: Path, a) -> dict:
    """端到端票账的最后一段：人裁事件已写、路由表要它去消费者、却还没记账的（漏 route，或缺产物包）。
    GM4 管线写的批次（``H-web-*``）自动补 ``guji events route <批次>``，补完 ``guji db sync`` 推库；
    别的线的批次（ZM-、H-ZM-、H-quick- 等）不替他们跑，只列清单交书线。返回 {"routed": [批次], "remaining": {(批次, 消费者): 条数}}。"""
    from .feedback.unconsumed import unconsumed_report
    out = {"routed": [], "remaining": {}, "errors": []}
    try:
        rep = unconsumed_report(ws)
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"读不了消费账：{type(e).__name__}: {e}")
        return out
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    # glyphdb_admit 要原图字块缓存，云端没有，route 了也消费不掉（每趟白跑）：只补有别的消费者没记账的批次，
    # glyphdb_admit 留给有产物的机器 db sync／CV3 扫尾，列进「事件未消费.tsv」
    mine = sorted({b for (b, c) in rep if b.startswith("H-web-") and c != "glyphdb_admit"})
    if mine and not a.dry_run:
        for b in mine:
            if _run([*GUJI, "events", "route", b, "-w", ws], env, tries=1):
                out["errors"].append(f"events route {b} 失败")
            else:
                out["routed"].append(b)
        if out["routed"] and not a.no_push:
            if _run([*GUJI, "db", "sync", "-w", ws], env, tries=3):
                out["errors"].append("补 route 后 guji db sync 失败，原命令再跑会续推")
        try:
            rep = unconsumed_report(ws)
        except Exception:  # noqa: BLE001
            pass
    out["remaining"] = rep
    if out["routed"] or rep or out["errors"]:
        print(f"\n== 事件未消费：本趟补 route {len(out['routed'])} 批（H-web-*）；仍未消费 {len(rep)} 组"
              f"（多为缺产物包或别的线手写批次，见交项目确认 tsv「事件未消费.tsv」）" + "".join(f"\n  ⚠ {e}" for e in out["errors"]))
    return out


def write_unconsumed(outdir: Path, remaining: dict) -> Path | None:
    import re
    p = outdir / "事件未消费.tsv"
    if not remaining:
        p.unlink(missing_ok=True)
        return None
    rows = ["\t".join(["批次", "消费者", "条数", "册", "怎么补"])]
    for (b, c), n in sorted(remaining.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        m = re.search(r"vol(\d+)", b)
        vol = f"vol{m.group(1)}" if m else ""
        rows.append("\t".join([b, c, str(n), vol, ("缺原图字块缓存，云端消费不了：到有产物包的机器 guji db sync，或交 CV3 扫尾" if c == "glyphdb_admit" else
                                          f"缺产物包先 guji products pack fetch {vol or '<册>'}，再 guji events route {b}；手写批次请对应书线补 route")]))
    p.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return p


def print_needs_review(ws: Path, res: dict, unc: dict | None = None) -> None:
    nr = needs_review_of(ws, res)
    hd = os.environ.get("GUJI_HANDOFF_DIR")
    if hd:
        try:
            files = write_handoff(ws, res, Path(hd))
            if unc is not None:
                uf = write_unconsumed(Path(hd), unc.get("remaining") or {})
                if uf:
                    files.append(uf)
            print(f"\n== 交项目确认清单已写 tsv：{'、'.join(p.name for p in files) or '（无）'}（{push_handoff(Path(hd), files)}）；"
                  f"发给项目的消息只带 {hd} 下的路径")
        except Exception as e:  # noqa: BLE001 —— 写清单失败不拦收单
            print(f"⚠ 交项目确认 tsv 没写成：{type(e).__name__}: {e}")
    if not nr:
        return
    print("\n== 交项目确认（要看图或前后文；总管不逐个定，反馈给该书项目）")
    for b, rows in nr.items():
        print(f"  {b}：{len(rows)} 项")
        for r in rows[:30]:
            print(f"    {r}")


def _state_of(ws: Path, text_id: str, book: str) -> tuple[None, "Run", Path]:
    """这册收单的断点状态（目录固定键 RUN_KEY，不再依赖整张单的 rev）。第一项恒为 None（旧版是整张单路径，保留三元组形状）。"""
    d = ws / "reports" / book / "_collect" / RUN_KEY
    return None, Run(d / "state.json", False), d


def verify_book(a, ws: Path, book: str, R: "Run", sheet_p=None) -> dict:
    """网站 ``/api/pending``（只含开着的格）里，本趟 book-text 已落定的格不该还在。"""
    text_id, ch = a.text_id, chapter_of(book)
    t = time.time()
    rev = RUN_KEY
    landed = ((R.st["done"].get("book-text") or {}).get("info") or {}).get("landed") or {}
    live = live_pending(text_id, ch)
    if live is None:
        return {"status": "verify-fail", "why": "读不到网站待审", "rev": rev}
    got_open = live_open_cells(live)
    bad = sorted((got_open & {bare(c) for c in landed}), key=_key)
    if bad:
        return {"status": "verify-fail", "rev": rev,
                "why": f"网站仍待审而本地已落定 {len(bad)} 格 {bad[:8]}（发站慢就过几分钟原命令再跑一次）"}
    R.mark("verify", {"open": len(got_open)}, t)
    total = round(sum(v.get("s", 0) for v in R.st["done"].values()), 1)
    print(f"  ✓ {book}：book-text 落 {len(landed)} 格，网站待审还剩 {len(got_open)} 格；计时 {total} s")
    return {"status": "done", "rev": rev, "landed": len(landed), "open": len(got_open), "seconds": total}


def publish_and_verify(a, ws: Path, books: list[str]) -> dict:
    """这些册一起触发一次 proofing-sync（``only=`` 多章；分开触发会互相取消），等跑完逐册核线上单。
    发布没成不算失败：单子已在中心库，每日定时发布兜底；云端 gh 没鉴权时 trigger-fail（ZM 11-19）。"""
    from .swap import last_publish_age_hours, publish_batch
    st = {b: _state_of(ws, a.text_id, b) for b in books}
    todo = [b for b in books if st[b] and not st[b][1].done("publish")]
    if todo:
        t = time.time()
        minh = _res.get("PUBLISH_MIN_HOURS")
        age = last_publish_age_hours() if minh > 0 else None
        if age is not None and age < minh:
            print(f"  网站发布节流：上次 proofing-sync 在 {age:.1f} 小时前（不足 {minh:g} 小时，CDN purge 每日配额有限）；"
                  f"本趟不发，已在中心库，下一趟有新写入时或每日定时发布会带上")
            return {b: {"status": "synced", "publish": f"throttled({age:.1f}h)", "rev": st[b][2].name if st[b] else None} for b in books}
        concl = publish_batch(todo, a.text_id)
        if concl != "success":
            only = ",".join(f"{a.text_id}/{chapter_of(b)}" for b in todo)
            print(f"⚠ 网站发布没成（{concl}）：手动触发 kaiyuanguji-web proofing-sync.yml（target=production、parts=publish、"
                  f"only={only}），再原命令跑一次核线上；不管它，每日定时发布也会带上")
            return {b: {"status": "synced", "publish": str(concl), "rev": st[b][2].name if st[b] else None} for b in books}
        for b in todo:
            st[b][1].mark("publish", {"conclusion": concl}, t)
    out = {}
    for b in books:
        _, R, _ = st[b]
        out[b] = verify_book(a, ws, b, R)
    _site_probe(a.text_id, books)
    return out


def _site_probe(text_id: str, books: list[str]) -> None:
    """站点探测（12-24，GM4/Web）：逐章核内容走 Worker，另每次发站只抽一章读网站 /api/pending，和 Worker 比 cells；
    不一致或读不到只告警，不拦收单。"""
    if not books:
        return
    from .pending_doc import fetch_pending_doc_n, probe_site
    b = books[0]
    try:
        doc = fetch_pending_doc_n(text_id, int(chapter_of(b)), script="guji-collect-probe", timeout=30)
        msg = probe_site(text_id, doc.get("vol") or (doc.get("tried") or ["%03d" % int(chapter_of(b))])[0], doc)
    except Exception as e:  # noqa: BLE001
        msg = f"站点探测 {text_id}/{b} 没做成（只告警）：{type(e).__name__}: {str(e)[:120]}"
    if msg:
        print(f"  ⚠ {msg}", file=sys.stderr)


def books_with_votes(votes: list[dict], open_of) -> list[str]:
    """网站条目票 → 有票落在还开着的条目上的册（``open_of(章)`` 给这一章开着的条目 id 集合）。按册序。"""
    chaps = sorted({str(v.get("vol") or "").zfill(3) for v in votes if v.get("vol") and v.get("item")})
    out = []
    for ch in chaps:
        live = open_of(ch)
        if any(v.get("item") in live for v in votes if str(v.get("vol") or "").zfill(3) == ch):
            out.append(f"vol{int(ch):02d}")
    return out


def votes_from_flag() -> str:
    """收单读网站票的来源：中心库 web_inbox（``--from-inbox``，D1 是网站票真源）。网站 KV 已不再写入，
    ``GUJI_VOTES_FROM=kv`` 2026-11-29 退役：设了就报错，不悄悄读别的来源。"""
    v = (os.environ.get("GUJI_VOTES_FROM") or "inbox").strip().lower()
    if v != "inbox":
        raise SystemExit(f"GUJI_VOTES_FROM 只能是 inbox（kv 已退役，网站不再写 KV）：{v}")
    return "--from-inbox"


#: 读票游标（``--new-votes-only``，GM4 12-02 提速）：``reports/_collect/inbox_cursor/<书ID>.json``
#: ``{"seq": 已全收完的最大 seq, "pending": [没收完的册], "held": 已挑过册的最大 seq（有欠收时才有）,
#: "fresh": [pending 里被 --max-books 推到下趟、还没开做的册（下趟从头做）], "at": 时间}``
#: CV0 12-02：``seq`` 只在一整趟全收完（没有欠收的册）后才前移；读票／拉库失败、整趟中途退出都不动游标。
#: 有册没收完时 ``seq`` 不动，另记 ``held``＝这趟挑册读到的最大 seq：下趟只挑 ``held`` 之后有新票的册（从头做）
#: 再并上欠收的册（接着做），收完的册不重做。
CURSOR_DIR = ("reports", "_collect", "inbox_cursor")


def cursor_path(ws: Path, text_id: str) -> Path:
    return Path(ws).joinpath(*CURSOR_DIR) / f"{text_id}.json"


def load_cursor(ws: Path, text_id: str) -> dict | None:
    """读游标；没有、读坏、字段不对（缓存半截）都返回 None＝回全量。"""
    try:
        c = json.loads(cursor_path(ws, text_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(c, dict) or not isinstance(c.get("seq"), int) or c["seq"] < 0 \
            or not isinstance(c.get("pending", []), list):
        return None
    h = c.get("held")
    if h is not None and (not isinstance(h, int) or h < c["seq"]):
        return None
    if not isinstance(c.get("fresh", []), list):
        return None
    return c


def save_cursor(ws: Path, text_id: str, seq: int, pending: list[str], held: int | None = None,
                fresh: list[str] | None = None) -> None:
    from . import dryguard
    dryguard.guard("收单游标")
    p = cursor_path(ws, text_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"seq": int(seq), "pending": sorted(set(pending)),
                               **({"held": int(held)} if held is not None and pending else {}),
                               **({"fresh": sorted(set(fresh) & set(pending))} if fresh and pending else {}),
                               "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def sweep_books(ws: Path, text_id: str, have: set[str], stem_of) -> list[str]:
    """清扫册（GM4 12-10）：哪些册有「开着的待审条目，库里却已有人裁／AI 文意裁定」——这类格不靠新票，只靠收单把裁定落进 book-text，
    没有票的册定时收单不会碰它们（全唐文 12 格人裁停在□、AI 高把握格 400 余格没落，都是册没被挑中）。
    用本地已拉的事件与裁定按（册,u）对条目 u；返回册 id 列表（按 ``stem_of`` 归一成工作区册名）。读不出来返回空。"""
    from .datastore.workcopy import data_dir
    from .review import pending_items as P
    from ._cv import EventLog, feedback_root
    from .feedback.glyph_audit import is_human_shape_event, voided_event_ids

    def _vn(v: str) -> str:                   # 册号归一：vol94／094／94 → 94
        v = v[3:] if v.startswith("vol") else v
        return v.lstrip("0") or "0"
    try:
        voided = voided_event_ids()
        have_u: set[tuple[str, int]] = set()
        for e in EventLog(feedback_root()).iter_all():
            t = getattr(e, "target", None)
            if getattr(t, "unit", None) != "cell":
                continue
            human = e.kind == "confirm" and e.id not in voided and is_human_shape_event(e)
            if not human:
                continue
            anc = getattr(t, "anchor", None)
            u = anc.get("u") if isinstance(anc, dict) else None
            if u is None:
                u = (e.payload or {}).get("u")
            vol = str(getattr(t, "key", "") or "").split(":")[0]
            if isinstance(u, int) and vol:
                have_u.add((_vn(vol), u))
        try:                                   # AI 文意／看图裁定在 rulings 流（RulingStore），不在 EventLog 里：只算高把握且（看图路）admit_ok 的，中低把握有意留人审，不拉册
            from ._cv import RulingStore, RULING_KIND
            for e in RulingStore().log.iter_all(raw=True):
                if e.kind != RULING_KIND:
                    continue
                p_ = e.payload or {}
                if p_.get("conf") != "high" or p_.get("other") or not p_.get("char"):
                    continue
                if p_.get("group") == "O" and not p_.get("admit_ok"):
                    continue
                u = p_.get("u")
                if u is None:
                    anc = getattr(getattr(e, "target", None), "anchor", None)
                    u = anc.get("u") if isinstance(anc, dict) else None
                cell = str(p_.get("cell") or getattr(getattr(e, "target", None), "key", "") or "")
                if isinstance(u, int) and cell:
                    have_u.add((_vn(cell.split(":")[0]), u))
        except Exception as e:  # noqa: BLE001
            print(f"  ⓘ 清扫册读不了 AI 裁定库（{type(e).__name__}: {str(e)[:100]}）")
        data = data_dir(ws)
        out = []
        for stem in sorted(have):
            st = P.ItemStore.open(data, text_id, stem)
            if any((_vn(stem), r.get("u")) in have_u for r in st.by_state("open") if isinstance(r.get("u"), int)):
                out.append(stem)
        return out
    except Exception as e:  # noqa: BLE001
        print(f"  ⓘ 清扫册没算出来（{type(e).__name__}: {str(e)[:120]}）")
        return []


def registry_held_vols(text_id: str, books: list[str], hold=None) -> dict[str, str]:
    """账校准登记表 collect_hold 登记停收的册 → 原因（整册在收票之前跳过：不拉票、不写事件、不消费票）。登记表读不出＝按未检停，全部册都在返回里。"""
    try:
        if hold is None:
            from .text_pack_gate import registry_hold as hold
        got = {b_: hold(text_id, b_) for b_ in books}
        return {b_: w_ for b_, w_ in got.items() if w_}
    except (Exception, SystemExit) as e:  # noqa: BLE001
        return {b_: f"登记表读不出（{type(e).__name__}: {str(e)[:80]}），未检停" for b_ in books}


def auto_books(ws: Path, text_id: str, cursor: dict | None = None, info: dict | None = None) -> list[str]:
    """``--books auto``：读一遍网站条目票（中心库 web_inbox），挑出有票落在还开着的条目上的册（ZM 11-19：不知道哪些册有新票，
    只能全拉自己比）。先拉库，条目以库为准。

    ``cursor``（``--new-votes-only``）给了：只读游标 seq 之后的票（同键改票换新 seq，也算新），挑这些票落在开着的条目上的册，
    再并上游标里上趟没收完的册（``pending``）；没有新票也没有欠的册就是空列表。``info`` 收本次读到的最大 seq（``seq``）。"""
    from .datastore.workcopy import data_dir
    from .review import pending_items as P
    from .feedback import web_inbox as WI
    votes_from_flag()                                 # GUJI_VOTES_FROM=kv 已退役：设了就报错
    after = int(cursor.get("held", cursor["seq"])) if cursor else 0
    rows, top = WI.fetch("cellreview", text_id, after=after)
    if info is not None:
        info["seq"] = max(int(top), after)
    votes = WI.item_votes(rows, text_id)
    data = data_dir(ws)

    def open_of(ch: str) -> set[str]:
        st = P.ItemStore.open(data, text_id, ch)
        return {r["id"] for r in st.by_state("open", "withdrawn")}
    books = books_with_votes(votes, open_of)
    # 册 id 以工作区实有的 books/<册>.yaml 为准（史记叫 01 不叫 vol01；殿本叫 vol01）：不改名会白跑一趟 draft 报「没有 books/vol01.yaml」
    have = {q.stem for q in (data / "books").glob("*.yaml")}
    def stem_of(b: str) -> str:               # vol04 → 04（史记）／004（全唐文，三位）／vol04（殿本）；都对不上就原样
        if b in have:
            return b
        d = b[3:] if b.startswith("vol") else b
        for c in (d, d.zfill(2), d.zfill(3), str(int(d)) if d.isdigit() else d):
            if c in have:
                return c
        return b
    books = [stem_of(b) for b in books]
    if cursor is None or os.environ.get("GUJI_COLLECT_SWEEP") == "1":       # 全量档／手动：并上「开着条目已有裁定」的册（见 sweep_books）
        extra = [b for b in sweep_books(ws, text_id, have, stem_of) if b not in books]
        if extra:
            print(f"清扫册（开着的待审条目已有人裁／AI 文意裁定，只差落进 book-text）：{'、'.join(extra)}")
            books += extra
    if info is not None:
        info["new"] = list(books)
    if cursor:
        owed = [b for b in (cursor.get("pending") or []) if b not in books]
        print(f"游标 seq {after} 之后的新票 {len(votes)} 条，落在开着的条目上的册：{'、'.join(books) or '没有'}"
              + (f"；上趟没收完的册 {'、'.join(owed)}" if owed else ""))
        return books + owed
    print(f"网站条目票 {len(votes)} 条；有票落在开着的条目上的册：{'、'.join(books) or '没有'}")
    return books


def no_pack_vols(books: list[str], main_label_of=None) -> dict[str, str]:
    """没有 ★main 产物包的册 → 原因。取包信息出错（网络、权限）的册**不算**无包，照常收（只有查到「确实没有」才跳）。
    ``main_label_of``（测试注入）：册 → ★main 标签或 None；缺省查中心库产物包指针。
    12-25：朱楓林集册 3、4 在 R2 里没有包，整本书 collect 失败，册 2 的票也漏收了 2 小时。"""
    if main_label_of is None:
        from .datastore import packs as PK
        src = PK._client()
        main_label_of = lambda b: PK.main_label(b, src)      # noqa: E731
    out: dict[str, str] = {}
    for b in books:
        try:
            if not main_label_of(b):
                out[b] = f"册 {b} 无产物包（★main 没标过），跳过"
        except Exception as e:  # noqa: BLE001 —— 查不到包信息≠没有包：不跳，交原流程判
            print(f"  ⓘ 查册 {b} 的产物包出错（{type(e).__name__}: {str(e)[:100]}），不当无包册跳过", flush=True)
    return out


def default_text_id(ws: Path) -> str:
    """没给 --text-id 时按工作区取书 ID：workspace.yaml 的 text_id → 工作区目录名前缀（``995ejelvk0-quan-tang-wen``）→ 殿本（仅当工作区明确是殿本；否则报错要求 --text-id）。
    （QTW 11-26：在全唐文工作区不带 --text-id 会按殿本收，收不到。）"""
    import re
    cfg = None
    try:
        import yaml
        cfg = yaml.safe_load((Path(ws) / "workspace.yaml").read_text(encoding="utf-8")) or {}
        if isinstance(cfg, dict) and cfg.get("text_id"):
            from .textid import require_text_id
            return require_text_id(str(cfg["text_id"]), what="workspace.yaml 的 text_id")
    except Exception:  # noqa: BLE001
        pass
    m = re.match(r"([0-9a-z]{10})-", Path(ws).name)
    if m:
        return m.group(1)
    # 以前取不到就悄悄按殿本，非殿本书报「没有 text_version」像是书没入库（Book 反馈清单 A2，12-06）：现在只有明确是殿本才缺省
    wid = ""
    try:
        wid = str((cfg or {}).get("id") or "")
    except Exception:  # noqa: BLE001
        pass
    if wid in ("siku-zongmu", DIANBEN_ID) or "siku" in Path(ws).name:
        return DIANBEN_ID
    raise SystemExit(f"✗ 工作区 {Path(ws).name} 取不到书 ID（workspace.yaml 没有 text_id，目录名也不带书 id，也不是殿本）：请给 --text-id")


def cmd_collect(a) -> int:
    from . import dryguard
    with dryguard.scope(bool(getattr(a, "dry_run", False))):      # 演练严格只读：块内任何外写出口直接报错（子进程继承环境变量），出块还原
        return _cmd_collect(a)


def _cmd_collect(a) -> int:
    ws = Path(a.workspace).resolve()
    if not a.text_id:
        a.text_id = default_text_id(ws)
        print(f"（未给 --text-id，按工作区取书 ID：{a.text_id}）")
    from .textid import require_text_id
    a.text_id = require_text_id(a.text_id, what="--text-id")
    os.environ["GUJI_WORKSPACE"] = str(ws)
    run_log = ws / "reports" / "_collect" / "runs" / f"{time.strftime('%Y%m%dT%H%M%S')}.json"
    # 坏事件跳过（GM4 12-01）：读事件遇不合 Event 模型的行跳过、记报告，不让整册停；子进程（cellvotes、并行子册）继承
    from .feedback import lenient_events as LE
    if not getattr(a, "child", False) or not os.environ.get(LE.REPORT_ENV):
        os.environ.setdefault(LE.SKIP_ENV, "1")
        os.environ.setdefault(LE.REPORT_ENV, str(run_log.with_suffix(".skipped_events.jsonl")))
    LE.install()
    a._inbox = None                            # 读票游标：auto 模式且不是演练／子进程时，趟末记下
    if a.books == "auto":
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        cursor = None
        if getattr(a, "new_votes_only", False):
            cursor = load_cursor(ws, a.text_id)
            if cursor is None:
                print("（读票游标没有或读坏了：这趟按全量挑册，收完记下游标）")
            elif not cursor.get("pending"):
                # 先只看游标之后有没有新票：没有就不拉库、秒结束（GM4 12-02：每 30 分钟一轮，多数轮没新票）
                from .feedback import web_inbox as WI
                votes_from_flag()
                rows, top = WI.fetch("cellreview", a.text_id, after=int(cursor.get("held", cursor["seq"])))
                if not rows:
                    print(f"游标 seq {cursor['seq']} 之后没有新票、没有欠收的册：这趟不用收")
                    return 0
        if not a.no_pull and _pull(ws, env, 3):
            raise SystemExit("guji db pull 失败")
        a.no_pull = True                       # 各册不再各拉一次
        info: dict = {}
        books = auto_books(ws, a.text_id, cursor, info)
        skip = {v.strip() for it in os.environ.get("GUJI_COLLECT_SKIP_VOLS", "").split(";") if ":" in it
                for t, vs in [it.split(":", 1)] if t.strip() == a.text_id for v in vs.split(",") if v.strip()}
        if skip and any(b_ in skip for b_ in books):   # 册级临时排除（环境变量 书ID:册,册;书ID:册）；只在 auto 模式生效
            print(f"（临时排除册 {sorted(b_ for b_ in books if b_ in skip)}：GUJI_COLLECT_SKIP_VOLS）")
            books = [b_ for b_ in books if b_ not in skip]
        _held: dict[str, str] = {}
        if books:       # 账校准登记表 collect_hold：整册在收票之前就跳过（不拉票、不写事件、不消费票；票留在游标欠收里，登记撤了照常收）（GM4 干跑 52352807386，0.8.209）
            _held = registry_held_vols(a.text_id, books)
            if _held:
                for b_, w_ in sorted(_held.items()):
                    print(f"  ⏸ 册{b_} {w_}：整册不拉票、不写事件、不消费票", flush=True)
                books = [b_ for b_ in books if b_ not in _held]
        nopack: dict[str, str] = {}
        from .retired_env import reject as _reject_env
        _reject_env("GUJI_COLLECT_NOPACK_SKIP", "不用设：没有 ★main 产物包的册一律跳过（其余册照收）")
        if books:       # 无包册跳过（12-25）：其余册照收；票留在游标欠收里，包有了自然收
            try:
                nopack = no_pack_vols(books)
            except (Exception, SystemExit) as e:  # noqa: BLE001 —— 没令牌等也不跳册
                print(f"  ⓘ 无包册检查没做成（{type(e).__name__}: {str(e)[:100]}），不跳册", flush=True)
            if nopack:
                for b_, why_ in nopack.items():
                    print(f"  ⏸ {why_}", flush=True)
                books = [b_ for b_ in books if b_ not in nopack]
        a._nopack = {**nopack, **_held}          # 登记停收册也记进结果、算欠收（票留在游标里，登记撤了下一趟照收）
        if not a.dry_run and not getattr(a, "child", False):
            a._inbox = {"seq": info.get("seq", 0), "cursor": cursor}
        new = set(info.get("new") or ())
        prev_fresh = set((cursor or {}).get("fresh") or ())
        if cursor is not None:
            # 有新票的册从头做（旧进度可能停在新票之前，草稿里没有新票）；只是上趟欠收的册接着上趟的进度；
            # 上趟被 --max-books 推过来、还没开做的册也从头做
            a._fresh_books = new | prev_fresh
        mx = int(getattr(a, "max_books", 0) or 0)
        if mx > 0 and len(books) > mx:
            # 按册分批（GM2 12-05，大书定时收单 runner 被杀 143）：一趟最多收 mx 册，先收欠的再收新的；
            # 余下的记进游标 pending（下趟接着收），游标 seq 不前移，票不会丢
            order = [b_ for b_ in books if b_ not in new] + [b_ for b_ in books if b_ in new]
            books, deferred = order[:mx], order[mx:]
            a._deferred = {"vols": deferred,
                           "fresh": [b_ for b_ in deferred if a.fresh or cursor is None or b_ in new or b_ in prev_fresh]}
            print(f"（--max-books {mx}：这趟收 {'、'.join(books)}；推到下趟 {len(deferred)} 册：{'、'.join(deferred)}）")
        if not books:
            if a._inbox is not None:
                if a._nopack:      # 只剩无包册／登记停收册：游标不前移、记欠收，包有了或登记撤了下趟收
                    save_cursor(ws, a.text_id, int((cursor or {}).get("seq", 0)), sorted(a._nopack), held=int(a._inbox["seq"]))
                else:
                    save_cursor(ws, a.text_id, a._inbox["seq"], [])
            print("没有要收的册" + (f"（{len(nopack)} 册无产物包已跳过：{'、'.join(sorted(nopack))}）" if nopack else ""))
            return 0
    else:
        books = parse_books(a.books)
        if len(books) > 1 and not a.no_pull and not getattr(a, "child", False):
            # 多册只拉一次库（GM4 11-23：原先每册各拉一次，8 册拉 8 次）
            env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
            if _pull(ws, env, 2):
                # 上一趟被打断、本地有没推的改动：拉不了，交各册自己判（续跑的册跳过拉库），不在这里整趟停下
                print("⚠ 整趟拉库没成，各册按各自进度处理（续跑的册不用再拉；不然先 guji db sync）")
            else:
                a.no_pull = True
    a._defer_publish = len(books) > 1 and not a.dry_run
    if getattr(a, "child", False):
        res = {b: collect_book(a, ws, b) for b in books}
        rp = os.environ.get("GUJI_COLLECT_RESULT")
        if rp:
            Path(rp).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    if (a.jobs or 1) > 1 and len(books) > 1 and not a.dry_run:
        res = run_parallel(a, ws, books, run_log)
    else:
        res = {}
        print(f"== 本趟收 {len(books)} 册：{'、'.join(books)}")
        gate = os.environ.get("GUJI_COLLECT_VOL_GATE", "").strip()   # 逐册闸（殿本写库锁，GM4 12-05）：命令 <书ID> <册>，非 0＝这册跳过
        for b in books:
            if gate and not a.dry_run:
                import shlex
                if subprocess.run(shlex.split(gate) + [a.text_id, b]).returncode:
                    res[b] = {"status": "skipped", "why": "逐册闸未放行（写库锁／窗口），票留在游标欠收里"}
                    print(f"  ⏸ {b} 逐册闸未放行，跳过", flush=True)
                    _save_run(run_log, res)
                    continue
            try:
                res[b] = collect_book(a, ws, b)
            except SystemExit as e:        # 某册的子步骤 SystemExit 不能把后面几册一起静默带走（GM2 11-23：--books 006,007,008 只跑了 006）
                res[b] = {"status": "blocked", "why": f"{b} 中途退出：{str(e)[:300]}"}
            except Exception as e:  # noqa: BLE001
                res[b] = {"status": "blocked", "why": f"{b} 出错 {type(e).__name__}：{str(e)[:300]}"}
                print(f"  ✗ {b} 出错 {type(e).__name__}: {e}")
            _save_run(run_log, res)
    for b_, why_ in (getattr(a, "_nopack", None) or {}).items():       # 无包册：记进结果（报告里一行），算欠收（票留在游标里）
        res[b_] = {"status": "skipped", "why": why_}
    _save_run(run_log, res)
    ready = [b for b, v in res.items() if v["status"] == "to-publish"]
    if ready:
        print(f"\n== 发站：{'、'.join(ready)} 一起发一次，再逐册核线上单")
        for b, nv in publish_and_verify(a, ws, ready).items():
            res[b] = {**res[b], **nv}              # 保留 rev 等：票账、交项目确认清单要靠 rev 找各册的账
    _save_run(run_log, res)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    unc = sweep_unconsumed(ws, a)
    print_ledger(ws, res, run_log)
    print_needs_review(ws, res, unc)
    print_skipped_events(os.environ.get(LE.REPORT_ENV))
    if a._inbox is not None:                   # 全收完才把游标推到这趟读到的最大 seq；有册没收完 seq 不动，记欠收与 held
        unfinished = [b for b, v in res.items() if v.get("status") not in ("done", "synced", "dry-run")]
        dfr = getattr(a, "_deferred", None) or {}
        unfinished += [b for b in dfr.get("vols") or () if b not in unfinished]   # --max-books 推到下趟的册也算欠收
        if unfinished:
            old = int((a._inbox["cursor"] or {}).get("seq", 0))
            save_cursor(ws, a.text_id, old, unfinished, held=a._inbox["seq"], fresh=dfr.get("fresh"))
            print(f"读票游标不前移（停在 seq {old}）：欠收 {'、'.join(unfinished)}；已挑册到 seq {a._inbox['seq']}")
        else:
            save_cursor(ws, a.text_id, a._inbox["seq"], [])
            print(f"读票游标 → seq {a._inbox['seq']}")
    bad = {b: v for b, v in res.items() if v["status"] not in ("done", "synced", "dry-run", "skipped")}
    if bad:
        print(f"\n没收完 {len(bad)} 册（原命令再跑，做过的步跳过）：")
        for b, v in bad.items():
            print(f"  {b} {v['status']}：{str(v.get('why') or '')[:300]}")
    print(f"本趟结果：{run_log}")
    return 0 if not bad else 2


def print_skipped_events(report) -> int:
    """趟末汇总读事件时跳过的坏行（``feedback.lenient_events``）：醒目打出、另存同名 .tsv。返回条数（不改退出码）。"""
    from .feedback import lenient_events as LE
    if not report:
        return 0
    rows = LE.load_report(report)
    if not rows:
        return 0
    tsv = Path(report).with_suffix(".tsv")
    try:
        tsv.write_text(LE.render(rows) + "\n", encoding="utf-8")
    except OSError:
        pass
    print("\n" + "!" * 60)
    print(f"!! 读事件时跳过 {len(rows)} 条不合 Event 模型的坏事件（下游当它不存在：不落 book-text、不算落定）")
    for r in rows[:30]:
        print(f"!!   {r.get('batch')}  {r.get('key') or ''}{'' if r.get('u') is None else ' u=' + str(r['u'])}  "
              f"{r.get('id') or ''}  {Path(str(r.get('file'))).name}:{r.get('line')}  {r.get('why')}")
    if len(rows) > 30:
        print(f"!!   …（共 {len(rows)} 条）")
    print(f"!! 清单：{tsv}（原始 {report}）；坏事件请写的那条线改正，别在库里顺手改")
    print("!" * 60)
    return len(rows)


def _save_run(p: Path, res: dict) -> None:
    """每收完一册就记一笔本趟结果（后台跑被重启杀掉时看得到收到哪册；各册进度另在各自 state.json）。"""
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def run_parallel(a, ws: Path, books: list[str], run_log: Path) -> dict:
    """多册并行（``--jobs N``，ZM 11-21：串行 1.5 分钟/册，大头是取包解包）：拉库、取 book-text dev 各在父进程做一次；
    每册一个子进程（``guji collect --child``），各用 ``<book-text>-collect-<册>`` worktree，做到落 book-text、结案为止；
    全部回来后父进程统一 ``db sync`` 一次、给各册记上推库，再由调用方一起发站核线上。各册日志在
    ``reports/_collect/runs/<本趟>/<册>.log``。"""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from .swap.booktext import DEV_REFSPEC, _git
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    env.setdefault("GUJI_ACTOR", "collect")
    if not a.no_pull and _pull(ws, env, 3):
        raise SystemExit(_why("guji db pull 失败"))
    src = Path(a.book_text).resolve()
    _git(src, "fetch", "-q", "origin", DEV_REFSPEC)
    logs = run_log.with_suffix("")
    logs.mkdir(parents=True, exist_ok=True)

    def one(b: str) -> tuple[str, dict]:
        cmd = [*GUJI, "collect", "--books", b, "-w", ws, "--book-text", src, "--worktree", f"{src}-collect-{b}",
               "--text-id", a.text_id, "--reviewer", a.reviewer, "--no-pull", "--child"]
        for x in a.batch or []:
            cmd += ["--batch", x]
        if getattr(a, "auto_h_batches", False):
            cmd += ["--auto-h-batches"]
        if getattr(a, "policy", None):
            cmd += ["--policy", a.policy]
        cmd += [f for f, on in (("--no-push", a.no_push), ("--no-ai", getattr(a, "no_ai", False)), ("--fresh", a.fresh or b in (getattr(a, "_fresh_books", None) or ())),
                                ("--keep-pack", getattr(a, "keep_pack", False))) if on]
        rp = logs / f"{b}.result.json"
        rp.unlink(missing_ok=True)
        with open(logs / f"{b}.log", "w", encoding="utf-8") as lf:
            rc = subprocess.run([str(c) for c in cmd], env={**env, "GUJI_COLLECT_RESULT": str(rp)},
                                stdout=lf, stderr=subprocess.STDOUT).returncode
        try:
            return b, json.loads(rp.read_text(encoding="utf-8"))[b]
        except (OSError, ValueError, KeyError):
            tail = (logs / f"{b}.log").read_text(encoding="utf-8", errors="replace").strip().splitlines()[-3:]
            return b, {"status": "blocked", "why": f"子进程退出 {rc}，没给结果：{'｜'.join(tail)[:400]}（日志 {logs / (b + '.log')}）"}

    res: dict[str, dict] = {}
    t0 = time.time()
    print(f"\n== 并行收 {len(books)} 册（{a.jobs} 路），日志 {logs}/")
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for f in as_completed([ex.submit(one, b) for b in books]):
            b, r = f.result()
            res[b] = r
            _save_run(run_log, res)
            print(f"  {b}：{r['status']} {str(r.get('why') or '')[:200]}（{len(res)}/{len(books)}，{time.time() - t0:.0f} s）", flush=True)
    todo = [b for b in books if res[b]["status"] == "to-sync"]
    if todo:
        t = time.time()
        rc_sync = _run([*GUJI, "db", "sync", "-w", ws], env, tries=4)
        if rc_sync:
            for b in todo:
                if rc_sync == 75:   # 写库锁被别人持着：不算失败，票留游标下轮再推
                    res[b] = {**res[b], "status": "locked", "why": _why("写库锁被别人持着，这册没推库；票留游标，下轮再推")}
                else:
                    res[b] = {**res[b], "status": "blocked", "why": _why("guji db sync 四次都失败，原命令再跑会从推库接着做")}
            return res
        for b in todo:
            st = _state_of(ws, a.text_id, b)
            if st:
                st[1].mark("sync", {"shared": len(todo)}, t)
            res[b] = {**res[b], "status": "synced" if a.no_publish else "to-publish"}
    return res


def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("collect", help="收单快路：读票→写人裁→定字直接落 book-text（不重放）→KV 结案→pull/sync 各一次→发站核对（断点续跑）")
    p.add_argument("--books", default="auto", help="如 vol20 或 vol20-vol25（逐册做）；auto（缺省）＝读网站条目票，挑有票落在开着的条目上的册")
    p.add_argument("-w", "--workspace", required=True)
    p.add_argument("--book-text", required=True, help="book-text 检出（在它旁边建 <检出>-collect worktree，每册重置到 origin/dev）")
    p.add_argument("--worktree", default=None, help="book-text worktree 路径（缺省 <book-text>-collect）")
    p.add_argument("--text-id", default=None, help="book-text 书 ID（缺省按工作区：workspace.yaml 的 text_id、目录名前缀，都没有才是殿本）")
    p.add_argument("--reviewer", default=os.environ.get("GUJI_REVIEWER", "sheldon"), help="裁决人（网站投票的人；缺省 sheldon）")
    p.add_argument("--batch", action="append", default=None,
                   help="另把早先写进库、还没进 book-text 的人裁批次也落了（可重复；只认人裁，过绑定表、每格取最新）")
    p.add_argument("--auto-h-batches", action="store_true",
                   help="每册自动把 H- 前缀的手写人裁批（只认 level=human，不含网站票 H-web-）并进 --batch；落法同 --batch（GM4 12-03，定时收单用）")
    p.add_argument("--pack", default=None, help="出单版产物包标签（缺省 rev-<rev>，没有就 ★main）")
    p.add_argument("--policy", default=None,
                   help="落票策略：auto（缺省，有票就落；用户 11-23 定，现只有本人在审）｜quorum:N（高等级审阅人一票即定，其余要 N 人同一结论；"
                        "rules[:规则文件]（按会员等级与负责的书判：editor 以上、本书负责人一票即落，匿名票不直接落地）；没到门槛的格不落、不结案；也读 GUJI_LANDING_POLICY。详见 feedback/landing_policy.py")
    p.add_argument("--no-pull", action="store_true", help="不先拉库（刚拉过）")
    p.add_argument("--no-push", action="store_true", help="book-text 只提交在 worktree，不推")
    p.add_argument("--no-publish", action="store_true", help="推库后不触发网站发布、不核线上")
    p.add_argument("--fresh", action="store_true", help="不认上次的进度，从头做")
    p.add_argument("--new-votes-only", action="store_true",
                   help="（--books auto）只收读票游标之后有新票的册，加上上趟没收完的册；没有新票不拉库、秒结束。游标存 "
                        "reports/_collect/inbox_cursor/<书ID>.json，没有或读坏回全量；定时收单用（GM4 12-02）")
    p.add_argument("--no-ai", action="store_true",
                   help="不落 AI 裁定（缺省会把出单版包里仍待审、裁定库按窗口命中的高把握文意裁定和可放行的终审看图裁定一起直接写 book-text；人裁优先）")
    p.add_argument("--max-books", type=int, default=0,
                   help="（--books auto）一趟最多收几册，先收上趟欠的再收新的；余下的记进读票游标，下趟接着收（票不丢）。"
                        "大书定时收单用，免得一趟太大 runner 被杀（GM2 12-05）；缺省 0＝不限")
    p.add_argument("-j", "--jobs", type=int, default=1,
                   help="多册并行路数（4–8；各册各用 <book-text>-collect-<册> worktree，拉库／推库／发站各一次）；缺省 1＝逐册")
    p.add_argument("--keep-pack", action="store_true", help="收完不删本册出单版包解出的目录（缺省删，腾盘）")
    p.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--dry-run", action="store_true", help="只拉库、读票出草稿、算要落哪些格并在 worktree 里提交 book-text（不推）；不写人裁、不推库、不发站")


def cmd(args) -> None:
    raise SystemExit(cmd_collect(args))


COMMANDS = {"collect": (add_parser, cmd)}

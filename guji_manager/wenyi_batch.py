"""`guji text wenyi-batch`：小批待审格按文意判字（3a，书线自判）的一条龙（QTW 12-13 试跑后补，Sheldon 令）。

两个动作，AI 盲判那一步仍由对话里的两个子会话做（本命令不调模型）：

  prep    <目录> --cells cells.json --book-text <书目录> --cand 己已巳
          cells.json＝[{"vol","cell","u","machine","ref"}]（u 用 `guji uid show <册> --cell <格> --json`）；
          出 ctx.json、blindA.txt（原序）、blindB.txt（打乱序）。两路材料里没有机器字、整理本字。
  gate    <目录>
          读 outA.json／outB.json（子会话写的 JSON 数组：idx、char、conf、both、isname、why），汇总成 gate.json；
          同字、都 high、都不是「两读皆通」「人名」才算过闸。
  finish  <目录> --batch <批名> --subclass A --model <名> --products <产物根>
          读 gate.json：①过闸格写 ctx_ruling（两路文意，--wenyi-2lu）②写 confirm（单字决定，落 decisions/pending）
          ③全部格写 ai_notes（放行与不放行都写）。缺省只演练；`--apply` 才写；`--sync` 写完 `guji db sync --only`（要 GUJI_DATA_TOKEN 写令牌）。
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

CM = {"high": "高", "mid": "中", "low": "低"}


def _prompt(n: int) -> str:
    # 12-19 Sheldon 令：AI 判字只在「形近组」里选，不再开放填字。每条自带候选字（该格所属混用字组），只能在其中选；
    # 不在任何登记字组里的格（如字形库缺字、参校缺字）一律不判，留网站人审。
    return (f"任务：古籍整理。下面每条是一处文字，该处原字辨认不清。每条在「候选」列给出该处只可能的几个字（形近字组）。"
            f"已把该处遮成【？】，前后各 {n} 字为上下文。\n\n"
            "请只依据上下文文意（词义、语法、对句、干支、典故、固定搭配），独立判断该处是候选中的哪一个字。要求：\n"
            "- char 只能是该条候选里的字，或「無字」（候选都说不通时）；绝不可答候选以外的字，即使你认为文意上另有更通顺的字。\n"
            "- 不联网、不看别的文件、不猜测别人怎么判；每条独立判断。\n"
            "- 在人名、字号、地名、书名里，isname 记 1；两读都说得通，both 记 1。\n"
            "- conf：high（文意几乎唯一）／mid／low。why：一句白话，必须引用上下文里的原词。\n\n"
            '只输出 JSON 数组，每项 {"idx":编号,"char":"候选字|無字","conf":"high|mid|low","both":0或1,"isname":0或1,"why":"…"}，不要别的文字。\n\n')



import re as _re

#: 发给判字方的文本里不许出现的字段名／标签（只查提示词和每条的「编号、候选」，不查书文上下文 L／R——书文里正常出现的词不误伤）
_LEAK = _re.compile(r"(?<![A-Za-z_])(?:ref|ref_coord|machine|lib_top|lib1|top)(?![A-Za-z_])|整理本|机器首选|机器字|参校字")


def check_outbound(prompt: str, items) -> list[str]:
    """拒发检查（GM4 12-27，0.8.200）：判字方只该看到「候选＋前后文」。提示词、编号或候选里出现 ref／machine／lib_top 这类字段名，
    或「整理本」「机器首选」字样，就返回问题清单（含格号），调用方拒发。候选组里本来有的字（形近字）不算；L／R 书文不查。
    ``items``：[(编号, {"cand","L","R",["vol","cell"]})]。"""
    bad = []
    m = _LEAK.search(prompt or "")
    if m:
        bad.append(f"提示词里有「{m.group(0)}」")
    for k, o in items:
        for part, v in (("编号", str(k)), ("候选", str(o.get("cand") or ""))):
            m = _LEAK.search(v)
            if m:
                bad.append(f"{o.get('vol', '?')}:{o.get('cell', '?')} 的{part}里有「{m.group(0)}」")
    return bad

def _noref_cell(a, c: dict, prods) -> bool:
    """这格在登记了的无参校页吗（ref_coverage.json）。没登记／过期／取不到书 id＝False，维持现状（不能为过闸而登记，也不因没登记换口径）。"""
    from .collect import registered_no_ref_page
    book = getattr(a, "ws", None) or getattr(a, "book_id", None) or c.get("book_id") or ""
    cid = str(c["cell"])
    if cid.count(":") == 2 and c.get("vol") is not None:      # 格号不带册：补上
        cid = f"{c['vol']}:{cid}"
    return registered_no_ref_page(book, cid)


def _cell_cand(c: dict, default: str) -> str:
    """该格的候选字串：cells.json 里每格可带 cand（所属混用字组），缺省用 --cand。都没有＝不是形近组里的格，不判。"""
    return "".join(dict.fromkeys(c.get("cand") or default or ""))


def merge_extra_cand(base: str, c: dict) -> str:
    """12-23 判字材料补选项（KX：康熙 7 格里 3 格与图相反，真字遫／閨不在候选里；汉书 52 册「予」被钉成「子」同因）：
    候选＝近字组 ∪ 字库候选前 3 ∪ near_shape.pair ∪ 图识别首位（cells.json 每格可带 lib_top／near_pair／img_top，字串或列表）。
    只当候选并入，不标哪个是机器选的（保持盲判）；「都不是」＝既有的「無字」选项。并入后只剩 1 个字不判（调用方 <2 即跳过）。"""
    extra = []
    for k in ("lib_top", "near_pair", "img_top"):
        v = c.get(k)
        if not v:
            continue
        extra += list(v[:3] if k == "lib_top" else v) if isinstance(v, (str, list, tuple)) else []
    # 12-24 CV3 D 方案：整理本字也并入（CV3 查出汉书 46 格「参校字不在候选里」三票一致投错）；库首位已在 lib_top 前 3 里。不展开整个近形组。
    ref = c.get("ref")
    # 开关 GUJI_CAND_D=1 才并入整理本字（CV0 12-24：补候选重判数字待 CV3 重核，确认补后错字不比原来多再启用；缺省关）
    d_on = os.environ.get("GUJI_CAND_D") == "1" and isinstance(ref, str) and len(ref) == 1
    if d_on:
        extra.append(ref)
    out = "".join(dict.fromkeys(base + "".join(x for x in extra if isinstance(x, str) and len(x) == 1 and x not in "□〓▣")))
    if d_on and len(out) > 1:
        # 整理本字追加在末尾＝位置线索（GM3 12-24 CV0 令）：开 D 时候选随机排序；种子由格号＋盐定（可复现），记进 c["cand_seed"]，不标来源
        import hashlib, random
        seed = int(hashlib.sha256(f"{c.get('book') or ''}|{c.get('vol') or ''}|{c.get('u') or c.get('a') or c.get('key') or ''}|{out}|{os.environ.get('GUJI_CAND_SEED', '')}".encode()).hexdigest()[:12], 16)
        chars = list(out)
        random.Random(seed).shuffle(chars)
        out = "".join(chars)
        c["cand_seed"] = seed
    return out


def _cand_src(c: dict) -> dict[str, list[str]]:
    """候选字的来路（批记录用）：{字: [来源…]}。来源：组（该格所属登记字组／批给的候选）、库前3、近形对、图首位、整理本字。"""
    src: dict[str, list[str]] = {}
    for ch in c.get("cand") or "":
        src.setdefault(ch, [])
    def tag(ch, t):
        if isinstance(ch, str) and len(ch) == 1 and ch in src and t not in src[ch]:
            src[ch].append(t)
    for ch in c.get("cand") or "":
        tag(ch, "组或批候选")
    lt = c.get("lib_top")
    for i, ch in enumerate(list(lt)[:3] if lt else []):
        tag(ch, f"库第{i + 1}")
    for ch in (c.get("near_pair") or ""):
        tag(ch, "近形对")
    for ch in (c.get("img_top") or ""):
        tag(ch, "图首位")
    tag(c.get("ref"), "整理本字")
    return src


def _canon_of(a, vol, cache):
    """本书码位表归一函数（比对 u／账现格前用）：给了 workspace 读本书表，读不到用空表（只认通用归一）。"""
    key = ("canon", vol)
    if key not in cache:
        try:
            from .codepoint_canon import canon_release
            norm = norm_for_write(getattr(a, "workspace", None), vol, apply=False)
            cache[key] = lambda ch: canon_release(ch, norm, level="ai")
        except Exception:  # noqa: BLE001
            cache[key] = None
    return cache[key]


def _u_cell_report(skipped: list[dict], path) -> None:
    """按页出 u／账现格不对的清单给 CV4：同页命中多、连串差一位的排前面。"""
    import re
    rows = [x for x in skipped if x.get("kind") == "u_cell"]
    bypage: dict = collections.defaultdict(list)
    for x in rows:
        p = ":".join(str(x["cell"]).split(":")[:2])
        bypage[p].append(x)
    def run_len(xs):         # 同列连续格号的最长连串
        best = 0
        cols = collections.defaultdict(list)
        for x in xs:
            m = re.match(r"(\d+):(\d+):(\d+):(\d+)", str(x["cell"]))
            if m:
                cols[m.group(3)].append(int(m.group(4)))
        for ns in cols.values():
            ns.sort(); cur = 1
            for i in range(1, len(ns)):
                cur = cur + 1 if ns[i] == ns[i - 1] + 1 else 1
                best = max(best, cur)
            best = max(best, cur if ns else 0)
        return best
    out = sorted(((run_len(v), len(v), k, v) for k, v in bypage.items()), key=lambda t: (-t[0], -t[1], t[2]))
    with open(path, "w", encoding="utf-8") as f:
        f.write("页\t最长连串\t命中格数\t格号\t原因\n")
        for rl, n, k, v in out:
            f.write(f"{k}\t{rl}\t{n}\t{' '.join(str(x['cell']) for x in v)}\t{v[0]['why']}\n")


def _load_groups(a) -> list[str]:
    """登记的文意字组（cv wenyi.json 真源，读口 review_pages.wenyi.groups；--wenyi-json 可直接指文件）。返回各组成员字串。"""
    p = getattr(a, "wenyi_json", None)
    if p:
        gs = json.loads(Path(p).read_text(encoding="utf-8")).get("groups", {})
        return ["".join(dict.fromkeys(g["chars"])) for g in gs.values()]
    from .review_pages import wenyi as _w
    return ["".join(g) for g in _w.groups().values()]


def _auto_cand(c: dict, groups: list[str]) -> str:
    """cells.json 没给候选时：看该格机器首选／参校字／现字落在哪个登记字组，候选＝该组。不在任何组＝空（不判）。"""
    for k in ("machine", "ref"):
        ch = c.get(k)
        hit = [g for g in groups if ch and ch in g]
        if len(hit) == 1:
            return hit[0]
    return ""


def expand_to_group(cand: str, groups: list[str]) -> str:
    """候选只给了登记三字组里的两个字（如 已巳、己已）时补全整组（12-29 文意补判：己已巳 1,019 格只给两字，文意要第三字时只能硬选或答無字）。
    只补「恰好一个登记组包含全部候选、且组不超过 3 字」的情形；多组并集不展开（GM3 12-22 祇祗放揚：混组格要按本格字对判）。"""
    cs = set(cand or "")
    if len(cs) < 2:
        return cand
    hit = [g for g in groups if cs <= set(g) and len(set(g)) <= 3]
    if len(hit) != 1:
        return cand
    return "".join(dict.fromkeys(hit[0] + cand))        # 按登记组的字序排，不让补进来的字总在末尾（位置线索）


def _resolve_vol(bt: Path, v) -> str:
    """cells.json 的册号写 `8` 而书文本是 `08.char.json`（或反过来）：按 volkey 的口径找到真实文件名，找不到抛 SystemExit。

    先试原样，再试补零的册键，最后按数值比（`vol8`／`08`／`008`）扫目录——不再因 `/8` 找不到文件。"""
    from . import volkey
    v = str(v)
    if (bt / f"{v}.char.json").exists():
        return v
    try:
        cands = [volkey.r2_key(v), volkey.r2_key(v, 3)]
    except ValueError:
        cands = []
    for c in cands:
        if (bt / f"{c}.char.json").exists():
            return c
    for f in sorted(bt.glob("*.char.json")):
        stem = f.name[:-len(".char.json")]
        if volkey.label_key(stem) == volkey.label_key(v):
            return stem
    raise SystemExit(f"书文本里找不到册 {v!r} 的 {v}.char.json（试过 {cands}）")


class _NbrMask:
    """盲判上下文里「换包填进 □、待审卡还开着」的邻格按 □ 给（CV0 12-25）。
    缺省读 manager 仓的换包填字清单 ``guji_manager/data/fill_first_choice/<书 id>/fill_first_choice_volNN.tsv``（``swap.booktext.read_fill_list``，GM2 12-25，
    换包提交后自动并入）：清单里的格，**按卡号现查**卡还开着、或查不到（读不到库也算）、或卡已关但这格没有人裁／AI 的 confirm（只是流程关卡，字没定）→ 按 □；
    卡已关且有人裁／AI 的 confirm 定了字的才照给。清单里的「卡状态」是出清单时的，不信。
    这册没有清单文件：书目录在（别的册填过）＝这册没填过，放行并提示；这本书还没有目录＝明显提示后放行（GM2 补目录前不卡书线）；只有清单根目录整个缺失、表头不对才停。
    ``fill_list``（--fill-list，可多个文件逗号隔开／通配符，表头 书／册／u 即可，可带「卡状态」列）只在手工给时用，覆盖缺省，不现查卡。
    手工 --fill-list 才不读缺省清单；替代条件（卡开着且书文现字＝包里机器首选）已不再用。"""

    def __init__(self, ws: str, fill_list: str | None = None, book: str | None = None):
        self.ws = ws
        self.db = None
        self._open: dict = {}
        self.fill: dict[str, set] | None = None          # 手工清单：{册: {u}}
        self._aionly: dict[str, tuple] = {}
        self._auto: dict[str, set] = {}                  # 缺省清单按册缓存：{册: {要按 □ 的 u}}
        self.stat = {"邻格总数": 0, "卡开着": 0, "换成□": 0}
        if fill_list:
            import csv
            import glob
            self.fill = {}
            files = [f for pat in str(fill_list).split(",") if pat.strip() for f in (sorted(glob.glob(pat.strip())) or [pat.strip()])]
            for f in files:
                for r in csv.DictReader(open(f, encoding="utf-8"), delimiter="\t"):
                    if book and r.get("书") and r["书"] != book:
                        continue
                    st = str(r.get("卡状态") or "")
                    if st and not any(k in st for k in ("开", "撤")):
                        continue                                  # 明写已关（定字了）：照给
                    vol = str(r.get("册") or "").lstrip("0") or "0"
                    self.fill.setdefault(vol, set()).add(int(r["u"]))
            if not any(self.fill.values()):
                raise SystemExit(f"✗ 填字清单 {fill_list} 里没有（{book or '任何书'}）要按 □ 的格：确认 --fill-book 写对（书名同清单「书」列）")

    def _ai_only(self, vol: str) -> tuple[set, set]:
        """这册 AI 级 confirm 里「没有人裁、也没有已确认的读者票」的格：(u 集, 格号集)。无参校页的上下文闸里这样的邻格不算可信（GM2/GM4 12-28）。
        读者票只有「已确认」（confirmed）的才算核过，没确认的读者票不抬高可信度；只有机器字加读者票的格不在这个集合里，按有没有开着的待审卡算。
        只读登记页所在的册：每册、每个级别只读一遍，串行（先 ai、再 human、再 reader），读不到就报错，不当没有。"""
        v = str(vol).lstrip("0") or "0"
        if v in self._aionly:
            return self._aionly[v]
        from .decisions_client import DecisionsClient, book_spellings
        dc = DecisionsClient()

        def rows(level):
            out, seen = [], set()
            for sp in book_spellings(v):                      # 1／01／001 各读一遍（库里写法不一）
                cur = 0
                while True:
                    page, nxt, more = dc.rows_page(self.ws, since_seq=cur, level=level, book=sp)
                    for r in page:
                        if r.get("id") not in seen:
                            seen.add(r.get("id")); out.append(r)
                    if not more:
                        break
                    if nxt <= cur:
                        raise SystemExit(f"✗ 读 {self.ws} 册 {v} {level} 级裁定翻页不前进（{cur}）")
                    cur = nxt
            return out

        def pick(rs, kinds=("confirm",), need_confirmed=False):
            us, keys = set(), set()
            for r in rs:
                if kinds and r.get("kind") not in kinds:
                    continue
                if need_confirmed and not r.get("confirmed"):
                    continue
                if r.get("u") not in (None, ""):
                    us.add(int(r["u"]))
                if r.get("cell_key"):
                    keys.add(str(r["cell_key"]))
            return us, keys
        au, ak = pick(rows("ai"))
        hu, hk = pick(rows("human"))
        ru, rk = pick(rows("reader"), kinds=None, need_confirmed=True)
        self._aionly[v] = (au - hu - ru, ak - hk - rk)
        return self._aionly[v]

    def untrusted(self, vol: str, seq: list, i: int, w: int) -> set:
        """窗口里（相对位置 j）不可信的邻格：开着待审卡的，加只有 AI 级落定没人核的。"""
        nb = {j: seq[i + j] for j in range(-w, w + 1) if j and 0 <= i + j < len(seq)}
        us = [x["u"] for x in nb.values() if x.get("u") is not None]
        opn = self._open_us(vol, us) if us else set()
        au, ak = self._ai_only(vol)
        out = set()
        for j, x in nb.items():
            a = str(x.get("a") or "")
            if x.get("u") in opn or x.get("u") in au or (a and (a in ak or any(k.endswith(":" + a) for k in ak if a.count(":") == 2))):
                out.add(j)
        return out

    def _db(self):
        if self.db is None:
            from .land_web import _d1
            self.db = _d1()
        return self.db

    def _card_states(self, items: list) -> dict | None:
        """{卡号: state}；读不到库＝None（调用方按卡开着处理）。"""
        try:
            from .land_web import q, chunks
            out = {}
            for ch in chunks(sorted({i for i in items if i}), 90):
                for r in q(self._db(), "SELECT item_id, state FROM pending_live WHERE ws = ? AND item_id IN (SELECT value FROM json_each(?))", [self.ws, json.dumps(ch)]):
                    out[r["item_id"]] = r["state"]
            return out
        except Exception as e:  # noqa: BLE001
            print(f"⚠ 读不到中心库开卡表（{e}）：填字清单里的格一律按卡开着处理（给 □）", file=sys.stderr)
            return None

    def _settled(self, vol: str, u: int) -> bool:
        """这格有没有人裁／AI 的 confirm 定了字。读不到＝False。"""
        try:
            from .decisions_client import DecisionsClient
            rows, _ = DecisionsClient().list_page(self.ws, book=vol, u=int(u))
            return any(r.get("kind") == "confirm" and r.get("level") in ("human", "ai") for r in rows)
        except Exception:  # noqa: BLE001
            return False

    def _auto_us(self, vol: str) -> set | None:
        """缺省清单：这册要按 □ 的 u；None＝没有清单也没有书目录（走替代条件）。"""
        v = str(vol).lstrip("0") or "0"
        if v in self._auto:
            return self._auto[v]
        from .swap.booktext import read_fill_list, fill_list_path
        try:
            rows = read_fill_list(self.ws, v)
        except FileNotFoundError:
            d = fill_list_path(self.ws, v).parent
            if d.is_dir():
                print(f"ℹ 册 {v}：manager 填字清单里没有这册（别的册填过），按没填过处理", file=sys.stderr)
            elif d.parent.is_dir():
                print(f"⚠⚠ 书 {self.ws}：manager 填字清单（data/fill_first_choice）里还没有这本书的目录——"
                      f"不知道这本书换包时填没填过首选字，本次按「没填过」放行；请找 GM2 确认并补目录或放空目录", file=sys.stderr)
            else:
                raise SystemExit(f"✗ manager 里没有填字清单根目录 {d.parent}（版本不带 data/fill_first_choice？）：升到带它的版本再 prep")
            self._auto[v] = set()
            return self._auto[v]
        except ValueError as e:
            raise SystemExit(f"✗ 填字清单读不了（{e}）；不默默照旧，请找 GM2")
        states = self._card_states([r["卡号"] for r in rows]) if rows else {}
        out = set()
        for r in rows:
            st = None if states is None else states.get(r["卡号"])
            if st == "open" or st is None or not self._settled(v, int(r["u"])):
                out.add(int(r["u"]))
        self._auto[v] = out
        return out

    def _open_us(self, vol: str, us: list) -> set:
        from .land_web import open_cards, _vnorm
        if self.db is None:
            try:
                from .land_web import _d1
                self.db = _d1()
            except Exception as e:  # noqa: BLE001
                raise SystemExit(f"✗ 读不到中心库开卡表（{e}），不能判哪些邻格卡还开着；不默默照旧，请先连库（或设 GUJI_ 令牌）再 prep")
        need = [u for u in us if (vol, u) not in self._open]
        if need:
            try:
                got = open_cards(self.db, self.ws, need)
            except Exception as e:  # noqa: BLE001
                raise SystemExit(f"✗ 读开卡表失败（{e}），不默默照旧")
            for u in need:
                self._open[(vol, u)] = (_vnorm(vol), u) in got
        return {u for u in us if self._open[(vol, u)]}

    def mask_for(self, vol: str, seq: list, u, width: int) -> set:
        i = next((k for k, x in enumerate(seq) if x.get("u") == u), None)
        if i is None:
            return set()
        nb = [x for x in seq[max(0, i - width):i + width + 1] if x.get("u") is not None and x.get("u") != u]
        self.stat["邻格总数"] += len(nb)
        mine = self.fill.get(str(vol).lstrip("0") or "0", set()) if self.fill is not None else self._auto_us(vol)
        if mine is not None:
            out = {x["u"] for x in nb if x["u"] in mine}
            self.stat["卡开着"] += len(out)
            self.stat["换成□"] += len(out)
            return out
        op = self._open_us(vol, [x["u"] for x in nb])
        self.stat["卡开着"] += len(op)
        out = set()
        from . import ai_hold as H
        for x in nb:
            if x["u"] not in op:
                continue
            cid = (x.get("a") or "")
            m = H.pack_machine_char(self.ws, vol, cid, x["u"]) if cid else None
            if m and x.get("c") == m:
                out.add(x["u"])
        self.stat["换成□"] += len(out)
        return out


class _PreLaunchNbrMask:
    """未上站新册（3a 在 3d v0.1 之前，D1 尚无 pending_live 开卡表，也未发生过换包填字）的邻格遮罩。

    - staging `char.json` 里所有机器未放行格本身已是 `□`，`mask_for` 返回空集（不查 D1 `pending_live` 或 `fill_first_choice`）；
    - 无参校页的 `untrusted` 把占位字（□／〓／▣／空）、产物包里 `admit=False` 的格、以及（有 `--ws` 时）仅 AI 级确认没人核的格记为不可信。"""

    def __init__(self, ws: str | None = None, products: str | Path | None = None):
        self.ws = ws
        self.products = Path(products) if products else None
        self.fill = {}
        self.stat = {"邻格总数": 0, "卡开着": 0, "换成□": 0}
        self._pack_pending: dict[str, set[str]] = {}
        self._has_d1 = bool(os.environ.get("GUJI_DATA_TOKEN") or os.environ.get("GUJI_DATA_TOKEN_READ"))
        self._ai_helper = _NbrMask(ws) if (ws and self._has_d1) else None

    def _pending_cells(self, vol: str) -> set[str]:
        if vol in self._pack_pending:
            return self._pack_pending[vol]
        out: set[str] = set()
        if self.products is not None:
            try:
                from .feedback.pending_cells import machine_pending
                rows, _, _ = machine_pending(self.products, vol)
                out = {str(r["cell"]) for r in rows}
            except Exception:  # noqa: BLE001
                out = set()
        self._pack_pending[vol] = out
        return out

    def mask_for(self, vol: str, seq: list, u, width: int) -> set:
        i = next((k for k, x in enumerate(seq) if x.get("u") == u), None)
        if i is None:
            return set()
        nb = [x for x in seq[max(0, i - width):i + width + 1] if x.get("u") is not None and x.get("u") != u]
        self.stat["邻格总数"] += len(nb)
        return set()

    def untrusted(self, vol: str, seq: list, i: int, w: int) -> set:
        nb = {j: seq[i + j] for j in range(-w, w + 1) if j and 0 <= i + j < len(seq)}
        pend = self._pending_cells(vol)
        au, ak = self._ai_helper._ai_only(vol) if self._ai_helper is not None else (set(), set())
        out = set()
        for j, x in nb.items():
            a = str(x.get("a") or "")
            c = str(x.get("c") or "")
            if (not c or c in ("□", "〓", "▣") or a in pend or x.get("u") in au
                    or (a and (a in ak or any(k.endswith(":" + a) for k in ak if a.count(":") == 2)))):
                out.add(j)
        return out


def prep(a) -> int:
    d = Path(a.dir); d.mkdir(parents=True, exist_ok=True)
    bt = Path(getattr(a, "staging", None) or a.book_text)
    is_pre_launch = bool(getattr(a, "pre_launch", False) or getattr(a, "staging", None) or (bt / "_staging_meta.json").exists())
    cells = json.loads(Path(a.cells).read_text(encoding="utf-8"))
    cache, res, skipped = {}, [], []
    _ucache: dict = {}
    from . import cand_gate
    prods = getattr(a, "products", None)
    nbr_mask = None
    if is_pre_launch:
        nbr_mask = _PreLaunchNbrMask(getattr(a, "ws", None), products=prods)
    elif getattr(a, "ws", None):
        nbr_mask = _NbrMask(a.ws, getattr(a, "fill_list", None), getattr(a, "fill_book", None))
    elif not getattr(a, "no_nbr_mask", False):
        raise SystemExit("✗ prep 要 --ws（读开卡表，把「换包填进 □、卡还开着」的邻格按 □ 给盲判；CV0 12-25）；未上站新册请用 --staging／--pre-launch；确实不需要才加 --no-nbr-mask（会照旧把现字当上下文）")
    streams = None
    if prods:
        from .final_review import pack as _pack
        streams = cand_gate.RefStreams(prods, pack=_pack)     # 12-24 对位闸：要产物根才能取整理本读序；没给就只认 cells.json 里带的 nbr
    try:
        groups = _load_groups(a)
    except Exception as e:  # cv 读口／文件读不到：只认显式 cand
        print(f"⚠ 读不到登记字组（{e}），只认 cells.json／--cand 给的候选", file=sys.stderr); groups = []
    for c in cells:
        v = c["vol"] = _resolve_vol(bt, c["vol"])
        # cell 要「册:页:列:格」（pending-stats 的 cells.tsv 只有「页:列:格」，2026-12-14 全唐文汩汨试跑踩坑）
        n_colon = str(c["cell"]).count(":")
        if n_colon == 2:
            c["cell"] = f"{v}:{c['cell']}"
        elif n_colon != 3:
            raise SystemExit(f"cell {c['cell']!r} 不是「页:列:格」或「册:页:列:格」")
        if v not in cache:
            doc = json.loads((bt / f"{v}.char.json").read_text(encoding="utf-8"))
            cache[v] = [ce for p in doc["pages"] for col in p["columns"] for ce in col["cells"]]
        seq = cache[v]
        from .ctx_window import window
        _m = nbr_mask.mask_for(v, seq, c["u"], a.width) if nbr_mask else None
        w, why = window(seq, u=c["u"], cell=c["cell"], width=a.width, mask_us=_m)       # 按 u 取，核 u 与格号一致；上下文太少不送判（QTW 12-22 086:21:9:4a）
        if w is None:
            print("SKIP 不送判（退回待审）：", c["u"], c["cell"], why, file=sys.stderr); skipped.append({"u": c["u"], "cell": c["cell"], "why": why}); continue
        i = w["idx"]
        if str(c["cell"]).count(":") == 2:       # 待审单上的格号不带册前缀（页:列:格）；后面写裁定／confirm 要 册:页:列:格
            c["cell"] = f"{v}:{c['cell']}"
        c["cand"] = expand_to_group(_cell_cand(c, a.cand) or _auto_cand(c, groups), groups)
        if c["cand"]:                                   # 有近字组候选才补选项（组外格仍不判）
            c["cand"] = merge_extra_cand(c["cand"], c)
        if len(c["cand"]) < 2:
            print("SKIP 不在登记的形近组里（无候选字），不交 AI 判，留网站人审：", c["u"], c["cell"], file=sys.stderr); continue
        c["cur"] = seq[i]["c"]
        c["L"], c["R"] = w["L"], w["R"]
        c["cand_src"] = _cand_src(c)
        # 12-24 邻格／窗口两道对位闸（CV4）：书文窗口与整理本窗口对不上就不送判（原因码 neighbor_shift）；邻格整理本字记进格里，gate／写入再核
        if streams is not None:
            c["ref_given"] = c.get("ref")                      # cells.json 原给的整理本字；以公共读法（chars→coord→备选切）为准，记来源
            from .ai_hold import pack_id_for
            _pid = pack_id_for(str(c["cell"]).split(":")[0], c["cell"], c.get("u"), Path(prods) / str(c["cell"]).split(":")[0]) if prods else c["cell"]
            if _pid is None:      # 备选列或账里取不到这个 u：整理本字／邻格都不取，按读不到报（CV0 12-25）
                c["ref"], c["ref_src"], nb = "", "read_error", None
            else:
                c["ref"], c["ref_src"] = streams.ref_of(_pid)
                c["ref"] = c["ref"] or ""
                nb = streams.neighbors(_pid)
            if _pid is not None and _noref_cell(a, c, prods):
                # 无参校页（登记的 no_ref／没登记的册页从严）：整理本字是坐标猜的，不是证据，不用；上下文可信度改看邻字是不是真字（ctx_doubt_noref）
                c["ref"], c["ref_src"] = "", "no_ref_seg"
                tw = {j: (seq[i + j].get("c") if 0 <= i + j < len(seq) else None) for j in range(-cand_gate.WIN_W, cand_gate.WIN_W + 1) if j}
                if nbr_mask is None:
                    raise SystemExit("✗ 登记的无参校页上 --no-nbr-mask 不生效（用户 12-27：安全检查不留临时关闭口）：去掉这个参数再跑；邻格要按开着的待审卡、AI 级没人核的判不可信，不能照旧把现字当上下文")
                unt = nbr_mask.untrusted(v, seq, i, cand_gate.WIN_W)      # 开着卡的、只有 AI 级落定没人核的邻格不算可信（GM2 12-28）
                cd = cand_gate.ctx_doubt_noref(tw, untrusted=unt)
                c["ctx_same_rate"], c["ctx_doubt_pos"], c["no_ref_seg"], c["ctx_n"], c["ctx_untrusted"] = cd["rate"], cd["bad"], True, cd["n"], sorted(unt)
                if cd["hold"]:
                    print(f"SKIP 不送判（退回待审，{cand_gate.CTX_DOUBT}）：", c["u"], c["cell"], "无参校页，邻字多为占位／待审", f"真字占比 {cd['rate']}", file=sys.stderr)
                    skipped.append({"u": c["u"], "cell": c["cell"], "code": cand_gate.CTX_DOUBT, "kind": "no_ref_seg", "why": f"无参校页：邻字真字占比 {cd['rate']}（占位／待审位置 {cd['bad']}），上下文靠不住"})
                    continue
            elif nb is not None:
                c["nbr"] = {str(k): v for k, v in nb.items()}
                refs, n0 = streams.locate(_pid)
                tw = {j: (seq[i + j].get("c") if 0 <= i + j < len(seq) else None) for j in range(-cand_gate.WIN_W, cand_gate.WIN_W + 1) if j}
                ws = cand_gate.window_shift(tw, refs, n0)
                c["win_rate"] = {str(k): (None if v is None else round(v, 2)) for k, v in ws["rate"].items()}
                if "related" not in _ucache:
                    _ucache["related"] = cand_gate.make_related()
                cd = cand_gate.ctx_doubt(tw, refs, n0, related=_ucache["related"])          # 邻字也读错＝在错读上读文意（史記 r62-ctx2d）：相同率低于阈值不送判，留待审；缺省开，GUJI_CTX_DOUBT_RATE=0 关
                c["ctx_same_rate"], c["ctx_doubt_pos"] = cd["rate"], cd["bad"]
                if cd["hold"]:
                    print(f"SKIP 不送判（退回待审，{cand_gate.CTX_DOUBT}）：", c["u"], c["cell"], cand_gate.CTX_DOUBT_NOTE, f"相同率 {cd['rate']}", file=sys.stderr)
                    skipped.append({"u": c["u"], "cell": c["cell"], "code": cand_gate.CTX_DOUBT, "why": f"{cand_gate.CTX_DOUBT_NOTE}（邻字相同率 {cd['rate']}，存疑位置 {cd['bad']}）"})
                    continue
                if ws["hold"] and cand_gate.neighbor_gate_on():
                    print(f"SKIP 不送判（退回待审，{cand_gate.NEIGHBOR_SHIFT}）：", c["u"], c["cell"], cand_gate.MISALIGN_NOTE, f"偏{ws['shift']:+d}格", file=sys.stderr)
                    skipped.append({"u": c["u"], "cell": c["cell"], "code": cand_gate.NEIGHBOR_SHIFT, "why": f"{cand_gate.MISALIGN_NOTE}（偏 {ws['shift']:+d} 格，相同率 {c['win_rate']}）"})
                    continue
            else:
                c["nbr_missing"] = streams.missing.get(c["vol"], "格不在整理本读序里")
        if cand_gate.u_gate_on():       # 出题前核 u 与账现格（CV4 654；CV0 12-24 同意单独缺省开，GUJI_U_CELL_GATE=0 关）：书文字与账现格整理本字／库首位对不上＝u 挂在别的格上，不送判
            _lt = c.get("lib_top")
            if "related" not in _ucache:
                _ucache["related"] = cand_gate.make_related()
            why_u = cand_gate.u_cell_mismatch(c["cur"], c.get("ref"), (_lt[0] if _lt else None) or c.get("machine"), _ucache["related"],
                                              canon=_canon_of(a, c["vol"], _ucache))
            if why_u:
                print("SKIP 不送判（退回待审，neighbor_shift）：", c["u"], c["cell"], why_u, file=sys.stderr)
                skipped.append({"u": c["u"], "cell": c["cell"], "code": cand_gate.NEIGHBOR_SHIFT, "kind": "u_cell", "why": why_u})
                continue
        res.append(c)
    if streams is None:
        print("⚠ 没带 --products：窗口闸／邻格闸没生效，整理本字也没按公共读法（chars→coord→备选切）重读（只用 cells.json 给的 ref，来源记 unknown）", file=sys.stderr)
    if streams is not None and streams.read_errors:
        print(f"⚠ 整理本读口出错的页（这些格按 read_error 进待审，不当没有字）：{dict(list(streams.read_errors.items())[:5])}", file=sys.stderr)
    if streams is not None and streams.missing:
        print(f"⚠ 产物读不到，这些册没做对位比对（不拦不放，记进批记录）：{streams.missing}", file=sys.stderr)
    import hashlib
    _st_tid = None
    if (bt / "_staging_meta.json").is_file():
        try:
            _st_tid = json.loads((bt / "_staging_meta.json").read_text(encoding="utf-8")).get("text_id")
        except (OSError, ValueError):
            _st_tid = None
    _prep_ws = getattr(a, "ws", None) or _st_tid
    _prep_bid = getattr(a, "book_id", None) or _st_tid
    for c in res:
        if _prep_bid and not c.get("book_id"):
            c["book_id"] = _prep_bid
    meta = {"ws": _prep_ws, "book_id": _prep_bid, "pre_launch": is_pre_launch, "prompt_sha16": hashlib.sha256(_prompt(a.width).encode("utf-8")).hexdigest()[:16], "width": a.width, "align_checked": streams is not None,
            "align_missing": getattr(streams, "missing", {}), "ref_read_errors": getattr(streams, "read_errors", {}), "window_gate_effective": streams is not None and cand_gate.neighbor_gate_on(), "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    _u_cell_report(skipped, d / "u_cell_pages.tsv")
    (d / "skipped.json").write_text(json.dumps(skipped, ensure_ascii=False, indent=0), encoding="utf-8")
    (d / "ctx.json").write_text(json.dumps(res, ensure_ascii=False, indent=0), encoding="utf-8")
    blk = lambda it: _prompt(a.width) + "\n".join(f"{k}\t候选:{o['cand']}\t{o['L']}【？】{o['R']}" for k, o in it)
    idx = list(enumerate(res))
    leak = check_outbound(_prompt(a.width), idx)
    if leak:
        raise SystemExit("✗ 发给判字方的文本里有机器首选／整理本类内容，拒发：" + "；".join(leak[:8]))
    (d / "blindA.txt").write_text(blk(idx), encoding="utf-8")
    r = idx[:]; random.Random(7).shuffle(r); (d / "blindB.txt").write_text(blk(r), encoding="utf-8")
    if nbr_mask:
        mode_lbl = "未上站本地暂存" if is_pre_launch else ("填字清单" if nbr_mask.fill is not None else "替代条件：卡开着且现字＝机器首选")
        print(f"邻格按 □：窗口邻格 {nbr_mask.stat['邻格总数']}，卡开着 {nbr_mask.stat['卡开着']}，换成 □ {nbr_mask.stat['换成□']}（{mode_lbl}）；送判 {len(res)} 格", file=sys.stderr)
        meta["nbr_mask"] = nbr_mask.stat; (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print(f"{len(res)} 格 → {d}。下一步：两个独立子会话各只读 blindA.txt／blindB.txt，各写 outA.json／outB.json，再 `guji text wenyi-batch gate {d}`")
    return 0


def gate(a) -> int:  # 不再用 --cand 过滤：候选随格（ctx.json 的 cand）
    d = Path(a.dir)
    L = json.loads((d / "ctx.json").read_text(encoding="utf-8"))
    A = {x["idx"]: x for x in json.loads((d / "outA.json").read_text(encoding="utf-8"))}
    B = {x["idx"]: x for x in json.loads((d / "outB.json").read_text(encoding="utf-8"))}
    miss = [k for k in range(len(L)) if k not in A or k not in B]
    if miss:
        print(f"✗ 两路结果缺 idx {miss[:10]}…（共 {len(miss)}）：串位或漏判的格重跑", file=sys.stderr); return 2
    rows = []
    from . import cand_gate
    related = cand_gate.make_related()
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8")) if (d / "meta.json").exists() else {}
    unchecked = 0
    ctx_unchecked = 0
    _ws = getattr(a, "ws", None) or meta.get("ws")
    from .near_pairs import form_variant_block, same_class_pairs
    _same_pairs = same_class_pairs()
    _gn: dict = {}

    def _gate_norm(vol):      # 本书码位表（别→别 已归一的对不算异体写法之争）；读不到＝None＝按拦
        if vol not in _gn:
            try:
                _gn[vol] = norm_for_write(_ws, vol, apply=False) if _ws else None
            except Exception:  # noqa: BLE001
                _gn[vol] = None
        return _gn[vol]
    from . import wenyi_reason_check as _wrc
    for _nm, _O in (("A", A), ("B", B)):       # 12-28 GM3（GM4【1679】）：理由雷同＝模板批量生成，整批停
        _bp = _wrc.batch_problem([_O[k].get("why", "") for k in range(len(L))])
        if _bp:
            print(f"✗ {_nm} 路原始输出整批停：{_bp}。请该路子会话逐条读上下文重判", file=sys.stderr); return 2
        _sp = _wrc.skeleton_problem([_wrc.skeleton(_O[k].get("why", ""), L[k].get("cand", ""), "") for k in range(len(L))])
        if _sp:
            print(f"✗ {_nm} 路原始输出整批停：{_sp}。请该路子会话逐条读上下文重判", file=sys.stderr); return 2
    for k, c in enumerate(L):
        x, y = A[k], B[k]
        same = (x["char"] == y["char"] and x["conf"] == y["conf"] == "high" and not (x["both"] or y["both"] or x["isname"] or y["isname"])
                and len(x["char"]) == 1 and x["char"] in c.get("cand", "")   # 必须在该格形近组候选内（无候选＝不放）
                and (not a.require_machine or x["char"] == c.get("machine")))
        cell = c["cell"] if str(c["cell"]).count(":") == 3 else f"{c['vol']}:{c['cell']}"
        # 12-24 候选与对位闸（只拦不放）：参校字不在候选里且放行字≠参校；放行字等于邻格整理本字
        lt = c.get("lib_top")
        lib1 = (lt[0] if lt else None) or c.get("machine")
        hold = cand_gate.check_cell(value=x["char"], ref=c.get("ref"), lib1=lib1, cand=c.get("cand", ""), nbr=c.get("nbr"), related=related,
                                    ref_src=c.get("ref_src"), policy=True, book_id=c.get("book_id"), cur=c.get("cur"),
                                    around=(c.get("L"), c.get("R")),
                                    ruled=(lambda c=c: cand_gate.ruled_cell(_ws, c.get("vol"), c.get("u"), x["char"]))) if same else None
        if same and cand_gate.neighbor_gate_on() and not c.get("nbr"):
            unchecked += 1
        ctx_un = cand_gate.ctx_model_unchecked(x["char"], (c.get("L"), c.get("R"))) if same and not hold else None
        ctx_log = (cand_gate.ctx_model_check(x["char"], c.get("L"), c.get("R"),
                                             ruled=(lambda c=c: cand_gate.ruled_cell(_ws, c.get("vol"), c.get("u"), x["char"])))[1]
                   if same and not hold else None)          # 只记日志的命中（没开放的字对），和真拦下的 hold 分开
        if ctx_un:
            ctx_unchecked += 1
        if same and not hold:      # 12-28 GM3：异体写法不走文意（FORM_FIRST_PAIRS／登记 class=same）；gate 与 finish 共用 near_pairs.form_variant_block
            hold = form_variant_block(x["char"], (c.get("ref"), c.get("cur"), c.get("machine")), same_pairs=_same_pairs, norm=_gate_norm(c.get("vol")), ws=_ws)
        if same and not hold:      # 12-28 GM3：两路理由的引文都要能在本格上下文里找到（只拦不放）
            for _nm, _q in (("A", x), ("B", y)):
                _qp = (_wrc.quote_problem(_q.get("why", ""), c.get("L") or "", c.get("R") or "", c.get("cand", ""), x["char"])
                       or _wrc.answer_quote_problem(_q.get("why", ""), c.get("L") or "", c.get("R") or "", c.get("cand", ""), x["char"]))
                if _qp:
                    hold = f"理由核：{_nm} 路{_qp}"
                    break
        if same and not hold and (_fq := _wrc.fanqie_problem(c.get("R") or "")):      # 12-28 GM3：音注反切位置的混用字不放
            hold = _fq
        if hold:
            same = False
        rows.append(dict(k=k, vol=c["vol"], cell=cell, u=c["u"], machine=c.get("machine"), ref=c.get("ref"), ai=x["char"], cand=c.get("cand", ""), same=same, a=x, b=y,
                         pending_reason=c.get("reason") or c.get("pending_reason") or "", hold_flag=c.get("hold_flag") or "",
                         L=(c.get("L") or "")[-8:], R=(c.get("R") or "")[:8],
                         **({"hold": hold} if hold else {}), **({"ctx_model": ctx_un} if ctx_un else {}), **({"ctx_model_log": ctx_log} if ctx_log else {}), cand_src=c.get("cand_src") or {}, nbr=c.get("nbr") or {}, lib1=lib1 or "",
                         ctx_full={"L": c.get("L") or "", "R": c.get("R") or ""}, prompt_sha16=meta.get("prompt_sha16", ""),
                         ref_src=c.get("ref_src") or "unknown", book_id=c.get("book_id") or "", cur=c.get("cur") or "",
                         from_ev=c.get("from_ev") or "",
                         **({"align_unchecked": c["nbr_missing"]} if c.get("nbr_missing") else {})))
    for _r, _c in zip(rows, L):      # 引文只碰一边上下文的路记旗（不拦：真批约 15% 的格只引一边，拦了会误伤）
        _sd = [f"{_n}路{_p}" for _n, _q in (("A", _r["a"]), ("B", _r["b"])) if (_p := _wrc.sides_problem(_q.get("why", ""), _c.get("L") or "", _c.get("R") or "", _c.get("cand", ""), _r["ai"]))]
        if _sd:
            _r["reason_side"] = "；".join(_sd)
    _msg = _wrc.write_sample(d, rows, d.name, writer=os.environ.get("GUJI_ACTOR", ""))      # 先写抽样表和 sha 进 rows，再落 gate.json
    (d / "gate.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print(_msg)
    ok = [r for r in rows if r["same"]]
    if unchecked:
        print(f"⚠ 未核邻格 {unchecked} 格（邻格闸已开但这些格没有邻格整理本字：prep 没带 --products 或格不在整理本读序里），没核不等于没问题")
    if ctx_unchecked:
        print(f"⚠ 语料上下文模型这道没核 {ctx_unchecked} 格（过闸格里无前后文，或装的 cv 没有模型／索引没取回；逐格见 gate.json 的 ctx_model 字段），没核不等于没问题")
    nh = [r for r in rows if r.get("hold")]
    if nh:
        print(f"候选／对位闸拦下 {len(nh)} 格：{dict(collections.Counter(r['hold'].split('：')[0] for r in nh))}")
    print(f"过闸 {len(ok)}／{len(rows)}；两路字不同 {sum(r['a']['char'] != r['b']['char'] for r in rows)}；"
          f"过闸格里 AI字＝机器首选 {sum(r['ai'] == r['machine'] for r in ok)}、＝整理本字 {sum(r['ai'] == r['ref'] for r in ok)}（后两项只报数，不是放行条件）")
    return 0


def confirm_payload(r: dict, norm, by: str, note_extra: str = "", model: str | None = None,
                    model_alias: bool = False, route_models: list | None = None) -> dict:
    """finish 写 confirm 事件的 payload（单独成函数供测试走整条路径）：写出的字过 canon；带 machine／ref／cand／pending_reason，
    一致闸的候选核对、刻形、异体、须看图与待审原因拦才不空转（12-22，CV4 审出）。"""
    from .codepoint_canon import canon_release
    payload = {"v": "confirm", "shape": canon_release(r["ai"], norm, level="ai") or r["ai"], "level": "ai", "by": by, "channel": "llm", "u": r["u"],
               "basis": "wenyi_2lu", "note": "按文意：两路独立文意同字且都高把握" + note_extra}
    payload.update({k: r[k] for k in ("machine", "ref", "cand", "hold_flag", "cur", "carved", "carved_src") if r.get(k)})
    if r.get("pending_reason"):
        payload["pending_reason"] = r["pending_reason"]
    # 12-24 批记录补全（CV3／CV4 令）：来路可查——候选及其来源、各路字／把握／理由、邻格整理本字（写入闸核邻格错位用）、提示词指纹
    for k in ("cand_src", "nbr", "lib1", "prompt_sha16", "ref_src", "book_id", "from_ev"):      # from_ev＝原事件号（从旧事件重判生成新事件时带，GM3 12-27）
        if r.get(k):
            payload[k] = r[k]
    routes = [{kk: q.get(kk) for kk in ("char", "conf", "both", "isname", "why") if q.get(kk) is not None} for q in (r.get("a"), r.get("b"), r.get("c")) if q]
    if routes and route_models:            # 每路各记型号：两路是否不同模型直接读 routes[i].model（GM3 12-27）
        for rt, m in zip(routes, route_models):
            rt["model"] = m
            if model_alias:
                rt["model_alias"] = True
    if routes:
        payload["routes"] = routes
        if len(routes) >= 2 and all(q.get("conf") == "high" and not q.get("both") and not q.get("isname") for q in routes):
            payload["basis_class"] = "文意"      # 两路以上独立文意同字、都高把握：依据类别写明（没有 basis_class 的事件首发／换包／land-web 都按无依据，GM3 12-27）
    if model or route_models:
        payload["model"] = model or ",".join(dict.fromkeys(route_models))          # 12-27：守卫要核（release_write_guard.wenyi_evidence_problem）
    if model_alias:
        payload["model_alias"] = True           # 别名（sonnet／opus／haiku），完整型号未核实
        payload["model_verified"] = False
    _cx = r.get("ctx_full") or {}
    payload["ctx"] = {"L": _cx.get("L") or r.get("L") or "", "R": _cx.get("R") or r.get("R") or ""}        # 判时的前后文：事后可查，闸也靠它拒空上下文放行（QTW 12-22）
    return payload


def _note_rows(rows: list[dict]) -> dict[str, list[dict]]:
    by = collections.defaultdict(list)
    for g in rows:
        x, y, z = g["a"], g["b"], g.get("c") or g["b"]      # near-wenyi 有第三路，备注也要算上
        if g["same"]:
            st, s, det = "released", f"两次文意都判{x['char']}，把握高：{x['why'][:20]}", f"两次独立文意判断都判「{x['char']}」，把握都高。{x['why']}；已放行。"
        else:
            st = "pending" if (x["char"] == y["char"] == z["char"] and x["char"] in g.get("cand", "") and not g.get("hold")) else "unsure"   # 候选外的字（含無字）不给倾向
            why = [t for t, f in (("两读皆通", x["both"] or y["both"] or z.get("both")), ("把握不够高", any(q["conf"] != "high" for q in (x, y, z))),
                                  ("各次判断不一致", not x["char"] == y["char"] == z["char"]), ("疑为人名地名", x["isname"] or y["isname"] or z.get("isname")), (g.get("hold"), bool(g.get("hold")))) if f]
            s = f"倾向{x['char'] if st == 'pending' else '难定'}；未放行：{'、'.join(why)}"[:40]
            det = (f"第一次判「{x['char']}」（把握{CM[x['conf']]}），第二次判「{y['char']}」（把握{CM[y['conf']]}）" + (f"，第三次判「{z['char']}」（把握{CM[z['conf']]}）" if g.get("c") else "") + "。"
                   f"未放行原因：{'、'.join(why) or '无'}。留网站待审，人审时看上下文。")
        by[g["vol"]].append({"册": g["vol"], "u": g["u"], "格号": g["cell"], "AI判": x["char"] if st != "unsure" else "",
                             "置信": "high" if g["same"] else ("mid" if st == "pending" else "low"), "状态": st, "一句话": s, "详情": det,
                             "检索": "", "出处": ""})
    return by


def _load_write_notes():
    from .write_notes_tool import load_write_notes
    return load_write_notes()


def norm_for_write(workspace, vol: str, *, apply: bool):
    """写 AI 级 confirm 前取本书码位表。真写（apply）：没给工作区／有表但读失败 → 抛 ``CodepointTableError`` 中止（不当「没有表」继续，
    否则非规范字形照样落进文本）；三张表都不存在＝这本书没有码位表，空表可继续。干跑只是看看：读不到就用空表。"""
    from .charnorm import load_norm, load_norm_strict
    try:
        return load_norm_strict(workspace, vol)
    except Exception:
        if apply:
            raise
        return load_norm(None)


def jiazhu_block(row: dict) -> str | None:
    """夹注半格（格号末位 a／b）finish 写入口直接过 §25（``ai_hold.jiazhu_ai_allowed``）：不过的不写（不只靠清单手工剔；GM4 复核 12-27：
    写入闸不拦、只在落字时拦，AI≠整理本字的夹注格写进去就成了落不了的 AI 事件）。正文格不管。→ 挡的原因或 None。"""
    key = str(row.get("cell") or "")
    if key.count(":") != 3 or key[-1:] not in "ab":
        return None
    routes = [{kk: q.get(kk) for kk in ("char", "conf", "both", "isname") if q.get(kk) is not None} for q in (row.get("a"), row.get("b"), row.get("c")) if q]
    cx = row.get("ctx_full") or {}
    pj = {"basis": "wenyi_2lu", "ref": row.get("ref") or "", "machine": row.get("machine") or "", "cand": row.get("cand") or "",
          "hold_flag": row.get("hold_flag") or "", "pending_reason": row.get("pending_reason") or "", "routes": routes,
          "ctx": {"L": cx.get("L") or row.get("L") or "", "R": cx.get("R") or row.get("R") or ""}}
    from .ai_hold import jiazhu_ai_allowed
    ok, why = jiazhu_ai_allowed(str(row.get("ai") or ""), pj)
    return None if ok else f"SKIP 夹注不过§25（{why}）"


def held_block(pin, row: dict) -> str | None:
    """finish 写 confirm 前：这格已有的钉要不要挡。→ 挡的原因（打印用），不挡＝None。
    人裁（level 不是 ai：human、reader、member…）一律挡；AI 钉照旧挡，只有「重判」让位：行带 ``from_ev``（wenyi-from-events 生成），
    且钉正是它指的原事件（或补依据事件 ``supplement_of`` 指向它）才不挡。没有钉＝不挡。（GM3 12-27：汉书 20 册重判 finish 全 SKIP 的根因是
    ``latest_human`` 把原 AI 事件也算「已有钉」；这里不改 latest_human，不加开关，也不绕开人裁检查。）"""
    if pin is None:
        return None
    from .feedback.levels import event_level
    if event_level(pin) != "ai":
        return "SKIP 有人裁"
    fe = str(row.get("from_ev") or "")
    pl = getattr(pin, "payload", None) or {}
    if fe and fe in (str(getattr(pin, "id", "")), str(pl.get("supplement_of") or "")):
        return None
    return "SKIP 已有 AI 钉"


def ever_ruled_block(ws: str, row: dict, check=None) -> str | None:
    """转 ``cand_gate.ever_ruled_block``（搬去 cand_gate 是为了 feedback.majority 也能用而不拉进 import 环）。"""
    from .cand_gate import ever_ruled_block as _f
    return _f(ws, row, check=check)


def finish(a) -> int:
    from .release_write_guard import real_model_problem
    _rm = [x.strip() for x in (getattr(a, "route_models", None) or "").split(",") if x.strip()]
    _al = bool(getattr(a, "model_alias", False))
    _bad = next((b for b in (real_model_problem(m, alias_ok=_al) for m in (_rm or [getattr(a, "model", None)])) if b), None)
    if _bad:
        raise SystemExit("✗ finish：" + _bad)
    d = Path(a.dir)
    rows = json.loads((d / "gate.json").read_text(encoding="utf-8"))
    rel = [r for r in rows if r["same"]]
    print(f"gate.json {len(rows)} 格，放行 {len(rel)}，留审 {len(rows) - len(rel)}；批 {a.batch}；{'真写' if a.apply else '演练（加 --apply 才写）'}")
    if a.workspace:
        os.environ["GUJI_WORKSPACE"] = str(Path(a.workspace).resolve())
    if a.apply:
        from .wenyi_reason_check import review_problem
        _rp = review_problem(d)
        if _rp:
            raise SystemExit("✗ finish --apply：" + _rp)
    from ._cv import EventLog, EventTarget, feedback_root, make_event
    from .feedback.majority import STEP
    from .feedback.web_votes import latest_human
    files = []
    # 写前过滤（任何时候有过人裁／读者票一律挡、夹注 §25）：ctx_ruling 的裁定和下面的 confirm 都只用过滤后的 rel，不会各写各的
    _meta = {}
    try:
        _meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        _meta = {}
    _pre_launch = bool(_meta.get("pre_launch"))
    _fws = getattr(a, "ws", None) or _meta.get("ws")
    if not _fws and a.workspace:
        try:
            import yaml
            _fws = str((yaml.safe_load((Path(a.workspace) / "workspace.yaml").read_text(encoding="utf-8")) or {}).get("id") or "") or None
        except Exception:  # noqa: BLE001
            _fws = None
    if a.apply and not _fws:
        raise SystemExit("✗ finish --apply 要知道工作区 ws（--ws 或 meta.json 的 ws）：写前要查每格有没有人裁／读者票，不知道 ws 不写")
    if rel:
        _offline_pre = _pre_launch and not os.environ.get("GUJI_DATA_TOKEN")
        _local_hr: set = set()
        if _offline_pre:
            _llog = EventLog(feedback_root())
            for _ev in _llog.iter_all():
                _pl = getattr(_ev, "payload", None) or {}
                if _pl.get("level") in ("human", "reader"):
                    _local_hr.add(getattr(_ev.target, "key", None))
                    if _pl.get("u") is not None:
                        _local_hr.add((str(getattr(_ev.target, "book", "")), int(_pl["u"])))
        _keep = []
        for r in rel:
            if _offline_pre:
                _hit = (r.get("cell") in _local_hr) or (r.get("u") is not None and (str(r.get("vol", "")), int(r["u"])) in _local_hr)
                _w = ("SKIP 本地事件日志已有这格人裁／读者票" if _hit else None) or jiazhu_block(r)
            else:
                _w = (ever_ruled_block(_fws, r) if _fws else None) or jiazhu_block(r)
            if _w:
                print(_w, r["cell"]); continue
            _keep.append(r)
        rel = _keep
    # ① ctx_ruling（只写放行格）
    if rel:
        tsv = d / "rel.tsv"
        tsv.write_text("".join(f"{r['cell']}\t{r['ai']}\thigh\t文意两路\t{r['b']['char']}\t{r['b']['conf']}\n" for r in rel), encoding="utf-8")
        from . import ctx_ruling
        ns = argparse.Namespace(cells=str(tsv), products=a.products, fetch=a.fetch, label=None, jobs=4, batch=a.batch, subclass=a.subclass,
                                model=(a.model or (_rm[0] if _rm else None)), model_alias=_al, human_by=None, require_second=False, wenyi_2lu=True, coord=None, no_auto_coord=False,
                                nochar=False, dry_run=not a.apply, workspace=a.workspace, ruling_dir=None)
        rc = ctx_ruling.cmd(ns)
        if rc:
            return rc
        files.append(f"feedback/rulings/{a.batch}.jsonl")
        # ② confirm（单字决定，cv 落 decisions/pending；manager 推送时补 ws）
        log = EventLog(feedback_root()); _all = list(log.iter_all()); held = latest_human(_all, include_seed=False); gt = log._rev_gate()
        evs, seq = [], 0
        from .ruling_anchor import page_sha_of
        _psc: dict = {}
        from .codepoint_canon import canon_release
        _norms: dict = {}

        def _norm_of(vol):      # 12-22 GM3：写 confirm 前按本书码位表落规范字（AI 级；人裁在 held 已跳过）
            if vol not in _norms:
                _norms[vol] = norm_for_write(a.workspace, vol, apply=a.apply)
            return _norms[vol]
        for r in rel:
            _why = held_block(held.get(r["cell"]), r)       # 人裁／读者票已在上面 ever_ruled_block 过滤掉；这里只剩 AI 钉的让位判断
            if _why:
                print(_why, r["cell"]); continue
            seq += 1
            anchor = {"u": r["u"], "v": 1}
            _ps = page_sha_of(a.products, r["cell"], _psc)
            if _ps:
                anchor["page_sha"] = _ps
            sr = gt.rev(r["vol"])
            if sr is not None:
                anchor["source_rev"] = sr
            payload = confirm_payload(r, _norm_of(r["vol"]), a.by, getattr(a, "note_extra", "") or "", model=getattr(a, "model", None),
                                    model_alias=bool(getattr(a, "model_alias", False)),
                                    route_models=[x.strip() for x in (getattr(a, "route_models", None) or "").split(",") if x.strip()] or None)
            evs.append(make_event(a.batch + "-confirm", seq, "confirm", EventTarget(step=STEP, unit="cell", key=r["cell"], book=r["vol"], anchor=anchor),
                                  payload, actor="model", ts=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
        if getattr(a, "products", None):      # 12-22 CV4：给了产物根却取不到本页状态戳的 AI 级写入不写；超过 20% 整批停
            nops = [e for e in evs if not (e.target.anchor or {}).get("page_sha")]
            if nops:
                print(f"✗ {len(nops)}/{len(evs)} 条取不到本页状态戳 page_sha（产物缺失或 cv 太旧），这些不写：" + "、".join(e.target.key for e in nops[:8]))
                if len(nops) * 5 > len(evs):
                    raise SystemExit("✗ 超过 20% 取不到页状态戳，整批不写：先查 --products 产物根和 cv 版本（要含 page_sha 函数）")
                evs = [e for e in evs if (e.target.anchor or {}).get("page_sha")]
        print(f"confirm {len(evs)} 条")
        if a.apply and evs:
            from .u_stamp import stamp_strict, u_of as _u_of
            stamp_strict(evs)
            from .release_write_guard import guard
            from .feedback.majority import final_hold, registry_variant_pairs
            from .collect import carve_pairs_env
            _cc: dict = {}
            _ok, refused = [], []
            from .feedback.majority import carved_char, carve_correct_on
            for e in evs:      # 异义字对按文意改正、原刻字记校记（用户 12-29）：文意字的刻形伙伴恰是机器首选／库首位 → 载荷记 carved
                _p = e.payload
                if _p.get("carved") or not carve_correct_on(_p.get("book_id") or _fws):
                    continue
                _v = str(e.target.book)
                _cv = carved_char(e.target.key, _v, _p.get("shape"), set(_p.get("cand") or "") | {_p.get("machine"), _p.get("ref")}, {},
                                  lambda v: _cc.setdefault(v, carve_pairs_env(book=None, vol=v)), registry_variant_pairs(),
                                  machine=_p.get("machine"), lib1=_p.get("lib1"))
                if _cv:
                    _p["carved"], _p["carved_src"] = _cv
            for _vol in dict.fromkeys(str(e.target.book) for e in evs):        # 码位表按册取，分册过闸
                _hold = final_hold(lambda v: _cc.setdefault(v, carve_pairs_env(book=None, vol=v)), registry_variant_pairs(), norm=_norm_of(_vol), ws=_fws)
                _o, _r = guard([e for e in evs if str(e.target.book) == _vol], norm=_norm_of(_vol), u_of=_u_of, hold=_hold)
                _ok += _o; refused += _r
            evs = _ok
            for e, why in refused:      # 写入一致闸（ILK-14）：不过的不写
                print(f"  ✗ 拒写 {e.target.key}「{e.payload.get('shape')}」：{why}")
            log.append(evs)
    # ③ ai_notes（全部格）
    wn = _load_write_notes()
    by = _note_rows(rows)
    nroot = Path(feedback_root()) / "notes"
    for v, R in sorted(by.items()):
        if a.apply:
            nroot.mkdir(parents=True, exist_ok=True)
            with open(nroot / f"{v}.jsonl", "a", encoding="utf-8") as o:
                for r in R:
                    o.write(json.dumps(wn.row_to_note({k: str(x) for k, x in r.items()}, "L2", a.model, a.batch, a.batch + "-confirm"), ensure_ascii=False) + "\n")
            files.append(f"feedback/notes/{v}.jsonl")
    print(f"notes {sum(map(len, by.values()))} 条／{len(by)} 册")
    if a.apply and a.sync:
        cmd = ["guji", "db", "sync", "--only", *files]
        print("→", " ".join(cmd)); return subprocess.call(cmd)
    if a.apply:
        print("下一步：GUJI_DATA_TOKEN=$GUJI_DATA_TOKEN_PROD guji db sync --dry-run --only " + " ".join(files) + "（看 local_changes、remote_changes 空，再去掉 --dry-run）")
    return 0


def add_parser(sub) -> None:
    p = sub.add_parser("wenyi-batch", help="小批待审格按文意判字一条龙：prep 出盲判材料／gate 汇总两路／finish 写裁定、confirm、ai_notes")
    p.add_argument("action", choices=["prep", "gate", "finish"])
    p.add_argument("dir", help="工作目录（放 ctx.json、blindA/B.txt、outA/B.json、gate.json）")
    p.add_argument("--cells", help="prep：cells.json")
    p.add_argument("--book-text", dest="book_text", help="prep：book-text 书目录（含 <册>.char.json，如 Book/v/k/0/<书id>/default）")
    p.add_argument("--staging", dest="staging", default=None, help="prep：本地 staging 书文目录（含 <册>.char.json，3a 在 3d 之前替代 --book-text，自动启用 --pre-launch）")
    p.add_argument("--pre-launch", dest="pre_launch", action="store_true", help="prep：未上站新册模式（不查 D1 pending_live／fill_first_choice，按 staging 的 □ 与包内未放行判邻格）")
    p.add_argument("--cand", default="", help="缺省候选字（该批全是同一形近组时用），如 己已巳；也可在 cells.json 每格带 cand。无候选的格不判（12-19：AI 只在形近组里选，不开放填字）")
    p.add_argument("--wenyi-json", dest="wenyi_json", default=None, help="prep：cv 的 near_groups/wenyi.json 路径（缺省走 cv 读口）。cells.json 没给 cand 时按机器首选／参校字自动找所属字组")
    p.add_argument("--require-machine", action="store_true", help="gate：两路文意字还须等于机器首选才放（开放填字的参校缺字格用：QTW 12-14 看图抽 28 格，AI字≠机器首选的错约三成，机器读的是刻形、文意给的是通行字）")
    p.add_argument("--book-id", dest="book_id", default=None, help="prep：书 id（coord 档按书定要用；cells.json 每格也可带 book_id）")
    p.add_argument("--width", type=int, default=25, help="prep：前后各取几字")
    p.add_argument("--ws", default=None, help="prep：库名（读开卡表，把换包填进 □、卡还开着的邻格按 □ 给盲判；CV0 12-25）")
    p.add_argument("--fill-list", dest="fill_list", default=None, help="prep：GM2 的填字清单 TSV（表头 书／册／u）；给了只换清单里且卡还开着的邻格，不给用「卡开着且现字＝包里机器首选」替代")
    p.add_argument("--fill-book", dest="fill_book", default=None, help="prep：填字清单里本书的「书」列写法（如 三国志、史記）；清单含多本书时必给")
    p.add_argument("--no-nbr-mask", dest="no_nbr_mask", action="store_true", help="prep：不做邻格按 □（照旧把现字当上下文，只在确认没有换包填字时用）")
    p.add_argument("--batch"); p.add_argument("--subclass", default="A"); p.add_argument("--model-alias", action="store_true", help="finish：--model／--route-models 写的是别名 sonnet／opus／haiku（别名，完整型号未核实），记 model_alias=true"); p.add_argument("--route-models", default=None, help="finish：每路各自的模型，逗号分隔，按 a,b(,c) 路顺序，如 sonnet,opus；各路型号写进 routes[i].model"); p.add_argument("--model", default=None, help="finish：真实模型名（必填，如 claude-sonnet-5-5；claude-session 等占位不认，0.8.200）")
    p.add_argument("--by", default="AI文意", help="confirm 的 by")
    p.add_argument("--products", help="finish：产物根（缺省 --fetch 到 <目录>/prod）")
    p.add_argument("--fetch", action="store_true", help="finish：先取各册 main 包的 seed_admit、align_ref")
    p.add_argument("-w", "--workspace", default=None)
    p.add_argument("--apply", action="store_true", help="finish：真写（缺省只演练 ctx_ruling）")
    p.add_argument("--sync", action="store_true", help="finish --apply 后接 `guji db sync --only`")


def _cmd(a) -> None:
    if a.action == "prep":
        if not (a.cells and (a.book_text or a.staging)):
            raise SystemExit("✗ prep 要 --cells --book-text（或 --staging）（候选字走 --cand 或 cells.json 每格的 cand；没有候选的格不判；缺省按机器首选／参校字自动取登记字组）")
        sys.exit(prep(a))
    if a.action == "gate":
        sys.exit(gate(a))
    if not (a.batch and a.products is not None or a.fetch):
        raise SystemExit("✗ finish 要 --batch 和 --products（或 --fetch）")
    a.products = a.products or str(Path(a.dir) / "prod")
    sys.exit(finish(a))


COMMANDS = {"wenyi-batch": (add_parser, _cmd)}

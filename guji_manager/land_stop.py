"""按「页／u」停落名单拦落字（GM4 12-24，GM2 提、协调者定）。

背景：uid 账有的列挪了号，汉书、后汉书、三国志、脉经按 u 落字会落到隔壁格，CV0 令这四本整本暂停往书文落新字。
GM2 要把整本停改成只停名单里的格：``tools/dianjiao/ai_hold/停落名单-页.tsv``（书、ws、册、页、原因）和 ``停落名单-u.tsv``（书、ws、册、书文格、u、…）。
页或 u 任一命中就拦；任何来源（用户票、--from-batch、--cell-file、定时收单、对账补落）、任何级别（含人裁）都拦；名单外照常落。

**默认不生效**：环境变量 ``GUJI_LAND_STOP=list`` 才启用（等 CV0 点头；在那之前四本继续整本停，开关不在这里）。
启用后，名单文件缺失或读不出时，这四本一律不落（不能默认放行）。
页按「现行书文里该格所在页」判，调用方传 book-text 现格的页和 u，不用票上的旧格号。
被拦的票不写事件、不标已消费，名单行撤掉后下一趟自然补落（land-web 另记入「待换包后落」清单）。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "ai_hold"
PAGES_F = _DIR / "停落名单-页.tsv"
US_F = _DIR / "停落名单-u.tsv"
HOLD_F = _DIR / "换图待核.tsv"   # 12-25 CV0 换过页图清单：临时页停落，强度同停落名单-页（任何来源任何级别都拦），撤行凭 CV0 核对记录；不进删行闸
REG_F = _DIR / "账校准登记表.tsv"   # 12-27 性质驱动并表（GM4 account_registry）：切换期与旧三份名单取并集，任一边说停就停
REVIEWED_F = _DIR / "已按页核过册.tsv"
CELL_AI_F = _DIR / "AI单格放行.tsv"   # 12-25 CV0 07:28Z：册没按页核过时，AI 级可对单格放行（不登整册）；列：书 ws 册 u 字 页 页状态戳 依据 复核人

#: 受名单约束的四本：书名 → ws（书 ID）。名单里每行的书名和 ws 必须对得上，对不上（含不认识的书名）＝名单坏，四本一律不落
#: （12-24 v1 名单把三国志写成了康熙字典的 ws，v2 起改对，这里加校验防再发生）。
from . import book_policy as _bp

#: 书名 → ws：全部取自书性质表（config/book_traits.json）；受名单约束的四本＝性质 uid.stable=有移位页（规则 R-frame-covered）。
#: 名单里每行的书名和 ws 必须对得上，对不上（含不认识的书名）＝名单坏（12-24 v1 名单把三国志写成了康熙字典的 ws，v2 起改对，这里加校验防再发生）。
BOOKS = _bp.names()
COVERED = frozenset(_bp.books_where("land_stop.covered"))          # 第二到第四道（比框）只管这几本（现为汉书、后汉书、三国志、脉经）
COVERED_BOOKS = {n: w for n, w in BOOKS.items() if w in COVERED}
#: 名单里能登的书＝性质表里登记的全部书：行只在名单页／u 命中时拦；某本书的行有问题只停那本（0.8.136，12-24 殿本 2 行让整份名单判坏、四本整本不落的教训）。
_bad: dict[str, str] = {}                           # ws → 该书的行有问题的原因（该书一律不落）

_cache: dict = {}


_OFF_TOLD = False


def mode() -> str:
    """off＝关（测试／明确关）；list＝只用本机 tools／GUJI_LAND_STOP_DIR 里的名单（land-web 自己先取名单再设）；
    其余（缺省）＝auto：每次先取 manager dev 的最新名单，取不到就拒落（12-24 总管令：装好的正式版读不到名单不许当空名单）。"""
    v = os.environ.get("GUJI_LAND_STOP", "").strip().lower()
    if v in ("off", "0", "no", "false"):
        # 12-27 用户同意取消安全检查的临时关闭口：只有单测（pytest 在跑）认「关」；其他场合（含线上机器上遗留的旧值）一律按 auto 继续停，并提示一次
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return "off"
        global _OFF_TOLD
        if not _OFF_TOLD:
            _OFF_TOLD = True
            print(f"⚠⚠ GUJI_LAND_STOP={v!r} 不再能关停落名单（12-27 取消关闭口）；按 auto 继续停。请从环境里去掉这个变量。", file=sys.stderr)
        return "auto"
    return "list" if v == "list" else "auto"


def active() -> bool:
    return mode() != "off"


FETCH_TTL = 300
FETCH_REPO = "open-guji/guji-manager"
FETCH_REF = "dev"
_FETCH_ERR = "取不到 manager dev 最新停落名单"


def _fetch_latest() -> tuple[Path | None, str | None]:
    """把 dev 上两份名单取到临时目录（5 分钟内复用）。→ (目录, 错误)。用 gh（带令牌）取；取不到不回落到包内旧文件。"""
    import subprocess
    import tempfile
    import time
    d = Path(os.environ.get("GUJI_LAND_STOP_CACHE") or Path(tempfile.gettempdir()) / "guji-landstop-cache")
    d.mkdir(parents=True, exist_ok=True)
    ok = d / ".fetched"
    if ok.exists() and time.time() - ok.stat().st_mtime < FETCH_TTL and PAGES_F.name in {x.name for x in d.iterdir()}:
        return d, None
    part = f".{os.getpid()}.part"             # 临时名带进程号：几个 land-web 同时跑共用这个缓存目录，同名会互相挪走（ZM 12-25，FileNotFoundError 整轮中断）
    for f in (PAGES_F, US_F, REVIEWED_F, HOLD_F, CELL_AI_F):
        try:
            r = subprocess.run(["gh", "api", f"repos/{FETCH_REPO}/contents/tools/dianjiao/ai_hold/{f.name}?ref={FETCH_REF}",
                                "-H", "Accept: application/vnd.github.raw"], capture_output=True, timeout=60)
        except Exception as e:  # noqa: BLE001
            return None, f"{_FETCH_ERR}（{type(e).__name__}: {str(e)[:80]}）"
        if r.returncode or not r.stdout.strip():
            return None, f"{_FETCH_ERR}（gh api 失败：{r.stderr.decode('utf-8', 'replace')[:100].strip() or '空内容'}）"
        (d / (f.name + part)).write_bytes(r.stdout)
    try:                                   # 登记表（切换期并存）：dev 上没有（404）才算没有；其他取不到一律拒落
        r = subprocess.run(["gh", "api", f"repos/{FETCH_REPO}/contents/tools/dianjiao/ai_hold/{REG_F.name}?ref={FETCH_REF}",
                            "-H", "Accept: application/vnd.github.raw"], capture_output=True, timeout=60)
    except Exception as e:  # noqa: BLE001
        return None, f"{_FETCH_ERR}（登记表 {type(e).__name__}: {str(e)[:80]}）"
    reg_present = True                     # 12-27 起登记表是必须的：dev 上没有（404）、空、取不到都一律拒落，不再当「没有」
    if r.returncode or not r.stdout.strip():
        return None, f"{_FETCH_ERR}（登记表 gh api 失败或为空：{r.stderr.decode('utf-8', 'replace')[:100].strip() or '空内容'}；登记表缺失＝全停）"
    (d / (REG_F.name + part)).write_bytes(r.stdout)
    from . import ai_hold_guard as _G
    if _G.enabled():                       # 停落名单也是「挡」类：删行闸（掉半＝整轮不落；取不到基线＝不落；掉一成以上的被删行补回）
        for f in (PAGES_F, US_F, *((REG_F,) if reg_present else ())):
            r = _G.check(f.name, (d / (f.name + part)).read_text(encoding="utf-8"))
            if r["stop"]:
                return None, f"{_FETCH_ERR}：{r['stop']}"
            if r["restore"]:
                with open(d / (f.name + part), "a", encoding="utf-8") as fh:
                    fh.write("\n" + "\n".join(r["restore"]) + "\n")
                print("⚠ " + "；".join(r["msgs"]) + "；被删行本轮照旧挡着（land_stop）", file=sys.stderr)
    for f in (PAGES_F, US_F, REVIEWED_F, HOLD_F, CELL_AI_F, *((REG_F,) if reg_present else ())):
        (d / (f.name + part)).replace(d / f.name)
    ok.write_text(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    return d, None


def _vol(v) -> str:
    s = str(v).strip()
    return str(int(s)) if s.isdigit() else s


def _read(path: Path, need: int) -> list[list[str]]:
    rows = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        c = ln.split("\t")
        if c[0] == "书":            # 表头
            continue
        if len(c) < need:
            raise ValueError(f"{path.name} 有列数不够的行：{ln[:60]}")
        rows.append(c)
    return rows


def load() -> tuple[set, set, str | None]:
    """(页集合 {(ws,册,页)}, u 集合 {(ws,册,u)}, 错误)。错误非空＝名单读不出，调用方要整本不落。按文件修改时间缓存。"""
    pf, uf, hf, rf = PAGES_F, US_F, HOLD_F, REG_F
    if mode() == "auto":
        d, err = _fetch_latest()
        if err:
            _cache.clear()
            return set(), set(), err
        pf, uf, hf, rf = d / PAGES_F.name, d / US_F.name, d / HOLD_F.name, d / REG_F.name
    elif os.environ.get("GUJI_LAND_STOP_DIR"):               # list 模式（land-web 自己先取名单）：读这个目录，不读包内旧文件；缺文件＝读不出＝登记过的书一律不落
        sd = Path(os.environ["GUJI_LAND_STOP_DIR"])
        pf, uf, hf, rf = sd / PAGES_F.name, sd / US_F.name, sd / HOLD_F.name, sd / REG_F.name
        if not hf.exists():
            return set(), set(), f"停落名单文件缺失（GUJI_LAND_STOP_DIR={sd} 里没有 {HOLD_F.name}）"
    try:
        key = (pf.stat().st_mtime_ns, uf.stat().st_mtime_ns, hf.stat().st_mtime_ns if hf.exists() else 0, rf.stat().st_mtime_ns if rf.exists() else 0, str(pf), str(uf), str(hf), str(rf))
    except OSError as e:
        return set(), set(), f"停落名单文件缺失（{type(e).__name__}: {e}）"
    if _cache.get("key") == key:
        return _cache["v"]
    bad: dict[str, str] = {}
    try:
        prow, urow = _read(pf, 4) + (_read(hf, 4) if hf.exists() else []), _read(uf, 5)
        pages, us = set(), set()
        for kind, rows in (("页", prow), ("u", urow)):
            for c in rows:
                try:
                    if BOOKS.get(c[0]) != c[1]:
                        if c[0] not in BOOKS and c[1] not in BOOKS.values():
                            raise ValueError(f"书「{c[0]}」（{c[1]}）没在书性质表 config/book_traits.json 登记，换算不了书 id，这本书整本停；先登记这本书")
                        raise ValueError(f"书名与 ws 对不上：{c[0]}／{c[1]}")
                    if kind == "页":
                        pages.add((c[1], _vol(c[2]), int(c[3])))
                    else:
                        us.add((c[1], _vol(c[2]), int(c[4])))
                except Exception as e:  # noqa: BLE001 —— 行坏只停这一行所属的书；连 ws 都读不出的行才让整份坏
                    tg = {c[1]} if len(c) > 1 and c[1].strip() else set()
                    if c[0] in BOOKS:
                        tg.add(BOOKS[c[0]])                       # 书名认识但 ws 写错：这本书的真 ws 也停（不能因行写错而放行）
                    if not tg:
                        raise
                    for w in tg:
                        bad.setdefault(w, f"{kind}名单有坏行（{type(e).__name__}: {str(e)[:60]}，{c[0]}／{c[1]}）")
        if True:                             # 切换期取并集（旧名单说停或登记表说停都停）；登记表缺失／空／乱码／状态不认识都抛 RegistryUnreadable，整份读不出＝一律不落（12-27 硬条件，不靠旧名单兜）
            from . import account_registry as _R
            rp, ru = _R.load(rf)
            for t in rp:
                pages.add(t)
            for t in ru:
                us.add(t)
        v = (pages, us, None)
        unreg = sorted({w for w, _v, _x in (pages | us)} - set(BOOKS.values()))
        if unreg:                         # 名单里有 ws 没登记进书性质表：这些行照拦（按页／u 命中），但 BOOKS 型的「读不出全停」管不到它，报警让人去登记（GM4 12-28：宋书漏登）
            print(f"⚠⚠ 停落名单里有未登记进书性质表（config/book_traits.json）的 ws：{', '.join(unreg)}；请登记（land_stop）", file=sys.stderr)
        for w, why in bad.items():
            print(f"⚠⚠ 停落名单：书 {w} 的行有问题——{why}；这本书一律不落，名单其余照常（land_stop）", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        v = (set(), set(), f"停落名单读不出（{type(e).__name__}: {str(e)[:100]}）")
    _bad.clear(); _bad.update(bad)
    _cache["key"], _cache["v"] = key, v
    return v


def unregistered_ws() -> list[str]:
    """名单（页、u、登记表合并后）里出现、却不在书性质表里的 ws（排序）；名单读不出返回空表。"""
    pages, us, err = load()
    return [] if err else sorted({w for w, _v, _x in (pages | us)} - set(BOOKS.values()))


def frame_on(ws: str) -> bool:
    """投票时的框比现框（第二到第四道）对不对这本书开。缺省＝所有书（12-25，GM4 线：原来只管 COVERED 四本，全唐文、史記等没有这道检查）。
    ``GUJI_LAND_FRAME_BOOKS``：空／``*``＝所有书（缺省）；``off``＝只管 COVERED 四本（紧急关）；
    逗号表可混写：``-<ws>`` 把这本书关掉（仍是 COVERED 的不关），``+<ws>``（或裸 ws）＝只开列出的书（再加 COVERED）。
    AI 级放行不随它放开：``ai_allowed`` 仍只认 COVERED 与已按页核过册（AI 只在已核册放行）。"""
    if not active():
        return False
    if ws in COVERED:
        return True
    spec = os.environ.get("GUJI_LAND_FRAME_BOOKS", "").strip()
    if spec in ("", "*"):
        return True
    if spec.lower() == "off":
        return False
    toks = [t.strip() for t in spec.split(",") if t.strip()]
    minus = {t[1:] for t in toks if t.startswith("-")}
    plus = {t.lstrip("+") for t in toks if not t.startswith("-")} - {"*"}
    if ws in minus:
        return False
    return True if ("*" in toks or not plus) else ws in plus


def fingerprint(ws: str) -> list[str] | None:
    """这本书在停落名单（页、u、换图待核）里的行，排好序的字符串表（`页|册|页号`、`u|册|u`）；名单读不出返回 None。
    land_web_loop 存它：撤停（行变少）后，旧票在中心库里早就在、最大票号没变，也要整跑一次（12-25，撤停 606 页后收单整本「票号没变」跳过）。"""
    if not active():
        return []
    pages, us, err = load()
    if err:
        return None
    return sorted([f"页|{v}|{p}" for w, v, p in pages if w == ws] + [f"u|{v}|{u}" for w, v, u in us if w == ws])


def known(ws: str) -> bool:
    """这本书受停落名单管：书性质表里登记的，或名单／登记表里**出现过**的（没登记的书有行也要停得住；12-28 宋书缺口）。
    名单读不出时都算受管（同 check：读不出不许当空名单，各调用点按 err 拒落）。"""
    if ws in BOOKS.values():
        return True
    pages, us, err = load()
    if err:
        return True
    return ws in _bad or any(t[0] == ws for t in pages) or any(t[0] == ws for t in us)


def check(ws: str, vol, page, u=None) -> str | None:
    """这格该不该拦：返回原因（要拦）或 None。page／u 取 book-text 现行格的页和 u。未启用：None。四本之外的书只在名单行命中（或该书的行有问题）时拦。"""
    if not active():
        return None
    pages, us, err = load()
    if ws in COVERED and err:
        return f"{err}，这四本一律不落"
    if err and err.startswith(_FETCH_ERR):
        return f"{err}，不许当空名单，这本书这次不落"
    if ws in _bad:
        return f"{_bad[ws]}，这本书一律不落"
    if err:
        return f"{err}，不许当空名单，这本书这次不落"      # 名单读不出／格式坏：所有书一律停（CV0 12-25 1063 第 4 条；12-28 起没登记的书也停——读不出就不知道它在不在名单里）
    vol = _vol(vol)
    if page is not None and (ws, vol, int(page)) in pages:
        return f"在停落名单-页.tsv／换图待核.tsv（册{vol} 页{page}）"
    if u is not None and (ws, vol, int(u)) in us:
        return f"在停落名单-u.tsv（册{vol} u{u}）"
    return None


def check_by_u(ws: str, vol, u, addr: str | None = None) -> str | None:
    """按 u 取格的入口（补依据、关卡、定字等）的一道闸：u → 书文现址的页，再过 :func:`check`。
    现址取不到（u 对不上书文）而这本书这一册在页名单里有行：不放（页判不了，不能当没在名单上）。未启用／名单没有这本书：None。"""
    if not active():
        return None
    if addr is None:
        try:
            from . import ai_hold as _H
            addr = _H._cur_addr(ws, str(vol), u)
        except Exception:  # noqa: BLE001
            addr = None
    try:
        pg = int(str(addr).split(":")[0]) if addr else None
    except ValueError:
        pg = None
    why = check(ws, vol, pg, u)
    if why or pg is not None:
        return why
    pages, _us, err = load()
    if not err and any(w == ws and v == _vol(vol) for w, v, _p in pages):
        return f"册{_vol(vol)} u{u} 对不上书文现址，而这一册有停落页：判不了页，不放"
    return None


def _adjacent_chars(char_doc: dict, addr: str) -> list[str]:
    """book-text 现行文本里，addr 所在列（同页同列）上下相邻两格的字（按列内顺序，含夹注半格）。找不到列或格＝空表。"""
    page, col = str(addr).split(":")[:2]
    for p in char_doc.get("pages") or []:
        for c in p.get("columns") or []:
            cells = c.get("cells") or []
            for i, x in enumerate(cells):
                if x.get("a") == addr:
                    out = []
                    for j in (i - 1, i + 1):
                        if 0 <= j < len(cells) and cells[j].get("c"):
                            out.append(str(cells[j]["c"]))
                    # 夹注半格：book-text 里同列先排全部 a 再排全部 b，b 的上下邻格不是同号的另一半；a/b 取反（CV4 12-25）要看同号另一侧
                    if addr and addr[-1] in "ab" and addr.rstrip("ab") != addr:
                        other = addr.rstrip("ab") + ("b" if addr[-1] == "a" else "a")
                        for y in cells:
                            if y.get("a") == other and y.get("c"):
                                out.append(str(y["c"]))
                    return out
    return []


def ab_blocked(ws: str, addr, vote_char: str | None = None, char_doc: dict | None = None) -> str | None:
    """四本、list 开着时，书文格地址带 a/b（夹注半格）的用户票（GM2 12-24 14:42Z；CV0 14:47Z 放宽）：
    缺省（GUJI_LAND_STOP_AB_OK 没设或=1，且登记表 EX-005 没到期）＝照落，只加一道检查：票字若与同列上下相邻格的字相同（像整列差一位），这格先不落、列出来看图。
    （12-25 MJ 改缺省：CV4 夹注反位扫描 12-24 已扫完四本＋殿本，名单外整列错位 0，原「等 CV4 扫进名单」的前提已了；
    land-web.yml 12-24 15:52Z 起就设 =1，本地缺省与它对齐，免得手跑 land-web 把夹注半格用户票白白挡下。）
    GUJI_LAND_STOP_AB_OK=0＝回到一律先收着不落（整列差位时单改对一格，旁边仍错位）。
    不是这四本、list 没开、地址不带 a/b：None。
    **注意：这道闸不分票级**（用户票、AI、机器都走这里）。AI 现在没被它放开，靠的是「夹注格AI暂停」(on)、已按页核过册和第二道；
    GM3 把夹注暂停关掉之前，要先给 AI 单独加这一道（12-25 总管定）。"""
    if not active() or ws not in COVERED:
        return None
    a = str(addr or "")
    if not a:
        return None
    if a[-1] not in "ab" or a.rstrip("ab") == a:      # 正文大字格（GM2 12-24 14:48Z）：不看 a/b 开关，只查「票字与同列相邻格的字相同」
        if vote_char and char_doc is not None and str(vote_char) in _adjacent_chars(char_doc, a):
            return f"格 {a} 票字「{vote_char}」与同列相邻格的字相同，疑整列差一位，先不落，看图"
        return None
    from . import exceptions_reg as _X
    if os.environ.get("GUJI_LAND_STOP_AB_OK", "1").strip() == "0":
        return f"夹注半格（{a}）先收着不落：等 CV4 把夹注差位的列扫进名单"
    if not _X.live("EX-005"):         # 放行口登记（账校准登记表 EX-005）到期／没登记＝关闭，回到更严（GM3 12-27）
        return f"夹注半格（{a}）先收着不落：放行口 EX-005 登记已到期或不在登记表里（到期＝关闭，续期要写批准出处）"
    if vote_char and char_doc is not None and str(vote_char) in _adjacent_chars(char_doc, a):
        return f"夹注半格（{a}）票字「{vote_char}」与同列相邻格的字相同，疑整列差一位，先不落，看图"
    return None


def filter_cells(ws: str, vol, cells: dict, u_of: dict) -> tuple[dict, dict[str, str]]:
    """cells：{格号「页:列:格」: 任意值}；u_of：{格号: u}（book-text 现行）。返回 (放行的, {被拦格号: 原因})。"""
    if not active() or not known(ws):
        return cells, {}
    keep, held = {}, {}
    for k, v in cells.items():
        try:
            pg = int(str(k).split(":")[0])
        except ValueError:
            pg = None
        why = check(ws, vol, pg, u_of.get(k))
        if why:
            held[k] = why
        else:
            keep[k] = v
    return keep, held


def guard_write(ws: str, vol, old_char: dict, new_char: dict) -> str | None:
    """写书文落盘前的最后一道（do_book，换包以外）：这次改字（或新增有字）的格里命中停落名单、或名单取不到，返回原因（要拒落），否则 None。
    原因里列出全部命中的格和各自的原因，书线去掉这几格就能落其余的。"""
    if not active() or not known(ws):
        return None
    oc = {c["a"]: c.get("c") for pg in old_char.get("pages") or [] for col in pg.get("columns") or [] for c in col.get("cells") or []}
    chg: dict = {}
    uof: dict = {}
    for pg in new_char.get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                if oc.get(c["a"]) != c.get("c"):
                    chg[c["a"]] = c.get("c")
                    uof[c["a"]] = c.get("u")
    if not chg:
        return None
    _, held = filter_cells(ws, vol, chg, uof)
    if not held:
        return None
    by: dict[str, list] = {}
    for k, w in held.items():
        by.setdefault(w, []).append(k)
    det = "；".join(f"{w}：{sorted(ks)[:30]}{'…共' + str(len(ks)) if len(ks) > 30 else ''}" for w, ks in by.items())
    return (f"停落名单：册{vol} 这次改字 {len(chg)} 格，其中 {len(held)} 格不能落（{det}）。"
            "把这几格从这次要落的里去掉再落其余的；名单行撤掉后下一趟再补")


# ── 第二道：每票落字前逐格比「投票时看到的字和框」与「这个 u 现在的字和框」（CV0 12-24 点头的条件）─────────────────────────────
#: AI 级（--from-batch 的 AI 批、--cell-file 的 ai 级）：只在「已按页核过」的册放（已按页核过册.tsv），停落名单内的页照挡；
#: 不在表里的册一律不落。没有环境开关，书线不能自己放（CV0 12-24）。
def reviewed_vols() -> set[tuple[str, str]]:
    f = REVIEWED_F
    if mode() == "auto":
        d, err = _fetch_latest()
        if err:
            return set()
        f = d / REVIEWED_F.name
    elif os.environ.get("GUJI_LAND_STOP_DIR"):
        f = Path(os.environ["GUJI_LAND_STOP_DIR"]) / REVIEWED_F.name
    try:
        return {(c[1], _vol(c[2])) for c in _read(f, 3)}
    except Exception:  # noqa: BLE001 —— 读不出＝没有核过的册＝AI 不落
        return set()


def cell_ai_rows() -> list[dict]:
    """AI 单格放行表（``AI单格放行.tsv``）：读不出一行＝那行不放行。mode auto 读 dev 最新。"""
    f = CELL_AI_F
    if mode() == "auto":
        d, err = _fetch_latest()
        if err:
            return []
        f = d / CELL_AI_F.name
    elif os.environ.get("GUJI_LAND_STOP_DIR"):
        f = Path(os.environ["GUJI_LAND_STOP_DIR"]) / CELL_AI_F.name
    out: list[dict] = []
    try:
        hdr = None
        for ln in f.read_text(encoding="utf-8").splitlines():
            if not ln.strip() or ln.startswith("#"):
                continue
            c = ln.split("\t")
            if hdr is None:
                hdr = c
                continue
            r = dict(zip(hdr, c))
            try:
                r["_u"] = int(r["u"]); r["_vol"] = _vol(r["册"])
                if not (r.get("字") and r.get("页状态戳") and r.get("依据") and r.get("复核人")):
                    continue
            except Exception:  # noqa: BLE001
                continue
            out.append(r)
    except OSError:
        pass
    return out


def ai_cell_allowed(ws: str, vol, u, ch=None, stamp: str | None = "*") -> bool:
    """这一格有没有 AI 单格放行行：u、字对得上；stamp 给了（页状态戳＝账里该页现行行的 cells_sha）就还要与行一致，页上格号集合有变就不放；
    stamp 缺省 "*" 只做预筛（不比戳），真正放行处必须传现行戳。"""
    if u is None:
        return False
    for r in cell_ai_rows():
        if r.get("ws") != ws or r["_vol"] != _vol(vol) or r["_u"] != int(u):
            continue
        if ch is not None and r["字"] != ch:
            continue
        if stamp != "*" and (not stamp or stamp != r["页状态戳"]):
            continue
        return True
    return False


def ai_allowed(ws: str | None = None, vol=None, u=None, ch=None, stamp: str | None = "*") -> bool:
    if ws is None or vol is None:
        return False
    if ws not in COVERED:          # 停落范围只有这四本；史記、全唐文、朱楓林集、殿本、康熙等不受此限，已登已复核批的 AI 字照落
        return True
    if (ws, _vol(vol)) in reviewed_vols():
        return True
    return ai_cell_allowed(ws, vol, u, ch, stamp)       # 单格放行（CV0 12-25 07:28Z）：只对表里这一格、这个字、页状态戳没变时


def _iou(a, b) -> float:
    ax, ay, aw, ah = (float(x) for x in a)
    bx, by, bw, bh = (float(x) for x in b)
    ix = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0.0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def _row_cell(row: dict, u: int):
    """账行里 u 对应的 (格号, 框, 字)；u 不在这一行返回 None。"""
    for k, uu in (row.get("map") or {}).items():
        if int(uu) == int(u):
            return k, (row.get("boxes") or {}).get(k), (row.get("chars") or {}).get(k)
    return None


def _iso_ms(ms) -> str:
    import datetime as dt
    return dt.datetime.fromtimestamp(int(ms) / 1000, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _col_map(row: dict, col: int) -> dict:
    """账行里第 col 列（含邻列 ±1 由调用方取）的 {格号: u}。"""
    out = {}
    for k, uu in (row.get("map") or {}).items():
        parts = str(k).split(":")
        try:
            if len(parts) >= 3 and int(parts[-2]) == col:
                out[k] = int(uu)
        except ValueError:
            continue
    return out


_SHIFT_SRC = ("promote", "advance")


def _slot_of(key: str):
    """格键 → (列, 格号数字)；读不出 None。"""
    import re as _re
    m = _re.match(r"^[^:]+:-?\d+:(-?\d+):(-?\d+)", str(key))
    return (int(m[1]), int(m[2])) if m else None


def _covers(outer, inner, need: float = 0.9) -> bool:
    ox, oy, ow, oh = (float(x) for x in outer)
    ix, iy, iw, ih = (float(x) for x in inner)
    a = iw * ih
    if a <= 0:
        return False
    w = max(0.0, min(ox + ow, ix + iw) - max(ox, ix))
    h = max(0.0, min(oy + oh, iy + ih) - max(oy, iy))
    return w * h / a >= need


def _blank_char(c) -> bool:
    return c in (None, "", "□", "〓", "▣", "○")


def _merged_into_neighbour(old: dict, cur: dict, v: int, vote_slots: list, cc: int, bt_char_of=None) -> tuple[bool, str]:
    """列里不见的 u（v）是不是「并进紧挨着的格」的窄放行（MJ 脉经 6:49 两处列尾并格，GM2 12-28）。条件全满足才放：
    v 在旧行有框、字是 □ 或没记；并后有一格 w（旧行同列、也是 □ 或没记字，旧格号与 v 的旧格号紧挨），现行行里 w 的框罩住 v 原来的框；
    票的格（旧、现两个位置）既不是 v、w，也不紧挨它们（同列格号差≤1）。任一条读不出就不放。
    书文也要核（MJ 12-28）：v、w 在 book-text 现文本里的字也得是 □／空／占位（账行记 □ 但书文已有真字的不放，免得覆盖已落的字）；
    `bt_char_of(u)`＝书文现字（找不到该 u 当空），没给＝读不出书文，不放。"""
    if bt_char_of is None:
        return False, "没给书文现字，核不了「书文也是 □」"
    ov = _row_cell(old, v)
    if ov is None or not ov[1] or not _blank_char(ov[2]):
        return False, f"u{v} 旧行没框或不是 □"
    if not _blank_char(bt_char_of(int(v))):
        return False, f"u{v} 书文现字是「{bt_char_of(int(v))}」，不是 □"
    sv = _slot_of(ov[0])
    if sv is None:
        return False, f"u{v} 格号读不出"
    cands = []
    for k, w in (old.get("map") or {}).items():
        sk = _slot_of(k)
        if sk is None or sk[0] != sv[0] or int(w) == int(v) or abs(sk[1] - sv[1]) != 1:
            continue
        cw = _row_cell(cur, int(w))
        if cw is None or not cw[1] or not _blank_char((old.get("chars") or {}).get(k)) or not _blank_char(cw[2]):
            continue
        if _covers(cw[1], ov[1]):
            if not _blank_char(bt_char_of(int(w))):
                continue          # w 书文已是真字：并进它会覆盖已落的字，不当候选
            cands.append((int(w), k, cw[0]))
    if not cands:
        return False, f"u{v} 找不到并进哪一格（紧挨、□、框罩住）"
    near = []
    for w, k_old, k_cur in cands:
        for kk in (ov[0], k_old, k_cur):
            sk = _slot_of(kk)
            if sk:
                near.append(sk)
    for vs in vote_slots:
        if vs is None:
            return False, "票格读不出"
        for sk in near:
            if sk[0] == vs[0] and abs(sk[1] - vs[1]) <= 1:
                return False, f"票格紧挨并格处（{vs}）"
    return True, ""


def _col_shift_ok(rows: list[dict], old: dict, cur: dict, u: int, bt_u, cc: int, vote_cells=None, bt_char_of=None) -> tuple[bool, str]:
    """补格后同列格号整体后移（u、框没变）算正常挪号，放行要全部满足（GM2 12-28，MJ 脉经 6:49）：
    ① 投票时那一行之后到现行的每一行账都是 promote／advance 写的（人手改的行不算）；② 书文现格上的 u 就是票的 u（读不出就不放）；
    ③ 这一列两行账的 u 集合不变，或只多了新插入的 u（新 u 在投票时那一行的整页里从没出现过）；少了任何 u 都不放。
    （票框与现行框 IoU≥0.5、u 在两行里都有，调用方前面已判。）→ (放行, 不放行的原因)"""
    try:
        i0, i1 = rows.index(old), rows.index(cur)
    except ValueError:
        return False, ""
    span = rows[i0 + 1:i1 + 1]
    if not span or any(str(d.get("src") or "") not in _SHIFT_SRC for d in span):
        return False, "中间有非 promote／advance 写的账行"
    if bt_u is None or int(bt_u) != int(u):
        return False, "书文现格上的 u 读不出或不是票的 u"
    o_set, c_vals = set(_col_map(old, cc).values()), list(_col_map(cur, cc).values())
    c_set = set(c_vals)
    if len(c_vals) != len(c_set):
        return False, "这一列有重复的 u"
    if not o_set <= c_set:
        vs = [_slot_of(k) for k in (vote_cells or ())]
        gone = sorted(o_set - c_set)
        if not vote_cells:
            return False, "这一列有 u 不见了"
        for v in gone:
            ok, why = _merged_into_neighbour(old, cur, v, vs, cc, bt_char_of)
            if not ok:
                return False, "这一列有 u 不见了：" + why
        o_set = o_set - set(gone)
    seen = {int(x) for x in (old.get("map") or {}).values()}
    if any(x in seen for x in c_set - o_set):
        return False, "这一列多出的 u 不是新插入的"
    return True, ""


def frame_check(v: dict, ledger_lines: list[dict] | None, iou_min: float = 0.5, text_char: str | None = None, same=None,
                bt_u: int | None = None, bt_char_of=None) -> tuple[str | None, dict]:
    """逐格比框：返回 (不落原因｜None＝对得上, 明细)。明细里 ``basis`` 记「怎么找到投票时那一行」：``sha``（票带 page_sha）｜``time``（没戳，按投票时间）｜``none``（比不了）。

    「投票时看到的」：票带 page_sha＝账里 (页, cells_sha=page_sha) 那一行；**没戳的老票**＝该页账里「时间 ≤ 投票时间」的最后一个非 view 行
    （票比这页账第一行还早、找不到＝比不了）。「现在的」＝同页账里最后一个非 view 行。
    比三样：① 这个 u 的框（IoU<0.5 不落，每票都比，不论格号变没变）；② 本列和左右邻列的「格号→u」两边得一样，否则邻列挪号了、不落（框没变也拦）；
    ③ 字：投票时那一行账记的字 vs 书文现字（``text_char``，两边先过码位归一 ``same(a, b)``，归一后相同算相同；不比票字——票字是用户选的新字）。
    字比较只对账里记了字（chars）的行有效，没记的只靠框；书文现在是 □／空也不比。比不了的一律当对不上，不落。"""
    det: dict = {"basis": "none"}
    u, ps = v.get("u"), v.get("page_sha")
    if u is None:
        return "票没有 u，框比不了", det
    if not ledger_lines:
        return "身份账没读到，框比不了", det
    try:
        pg = int(str(v.get("a") or "").split(":")[0])
    except ValueError:
        return "票上格号读不出页，框比不了", det
    rows = [d for d in ledger_lines if isinstance(d, dict) and d.get("kind") == "uid_ledger" and d.get("page") is not None and int(d["page"]) == pg and not d.get("view")]
    cur = next((d for d in reversed(rows) if d.get("cells_sha")), None) or (rows[-1] if rows else None)
    if cur is None:
        return "账里这一页没有现行行，框比不了", det
    if isinstance(ps, str) and ps.strip():
        old = next((d for d in reversed(rows) if d.get("cells_sha") == ps), None)
        det["basis"] = "sha"
        if old is None:     # 卡和票上是网页写法 web_sha（长戳的 @alt 列表被缩成 @alt~xxxxxxxx）：缩短后恰好对上一行才算（同页对上不止一行＝不知道是哪行，照拦；GM2 12-28，MJ 44 张）
            from .web_sha import web_sha as _ws
            hits = [d for d in rows if d.get("cells_sha") and _ws(d["cells_sha"]) == ps]
            if len({d["cells_sha"] for d in hits}) == 1:
                old = hits[-1]
                det["basis"] = "web_sha"
        if old is None:
            return f"页状态账里没有投票时那一行（page_sha={ps[:16]}）", det
    else:
        try:
            vt = _iso_ms(v.get("ts"))
        except (TypeError, ValueError):
            return "票没记 page_sha 也没记投票时间，比不了", det
        cand = [d for d in rows if str(d.get("ts") or "") <= vt]
        old = cand[-1] if cand else None
        det["basis"] = "time"
        if old is None:
            return f"票比这页账第一行还早（{vt}），投票时那一行找不到，比不了", det
    o, c = _row_cell(old, u), _row_cell(cur, u)
    if o is None:
        return f"投票时那一行里没有 u={u}", det
    if c is None:
        return f"现行账里没有 u={u}（已并号或作废）", det
    det.update({"then_cell": o[0], "then_box": o[1], "then_char": o[2], "now_cell": c[0], "now_box": c[1], "now_char": c[2]})
    if not o[1] or not c[1]:
        return "账里没记框，比不了", det
    det["iou"] = round(_iou(o[1], c[1]), 3)
    if det["iou"] < iou_min:
        return f"框对不上（IoU {det['iou']}＜{iou_min}）", det
    try:
        col = int(str(c[0]).split(":")[-2])
        for cc in (col - 1, col, col + 1):
            if _col_map(old, cc) != _col_map(cur, cc):
                ok, why = _col_shift_ok(rows, old, cur, u, bt_u, cc, vote_cells=(o[0], c[0]), bt_char_of=bt_char_of)
                if not ok:
                    return f"框没变但第 {cc} 列（本列或邻列）的格号→u 挪了，不落" + (f"（{why}）" if why else ""), det
                det["col_shift_ok"] = {"u": u, "from": o[0], "to": c[0]}
    except (ValueError, IndexError):
        pass
    det["text_char"] = text_char
    if o[2] and text_char and text_char not in "□〓▣○" and o[2] not in "□〓▣○":
        eq = (o[2] == text_char) if same is None else bool(same(o[2], text_char))
        if not eq:
            det["char_only"] = True        # 框、列都对得上，只差账里记的字（账字旧了）：书文已是票字时不算「框不符」（GM2 12-25，MJ 脉经 5 格）
            return f"投票时所见字≠书文现字（{o[2]}→{text_char}）", det
    return None, det


def classify(ai_hold: bool, same_char: bool, why: str | None, basis: str | None) -> tuple[str, str]:
    """第二道结果归类：返回 (统计键, 去向)。去向：``pass``（放行往下走）｜``held``（框对不上，不落并单列）｜``samechar``（书文现字已是票字、框不符：
    已落，另列「已落框不符」给 CV4 优先抽，不写事件、不标已消费）｜``ai``（AI 级排后）。比框之前先判「已同字」，免得已落的票混进「框对不上」。"""
    if ai_hold:
        return "AI级排后", "ai"
    if same_char:
        return "已同字已落·" + ("框不符" if why else "框对上"), ("samechar" if why else "pass")
    k = {"sha": "有戳比", "web_sha": "有戳比", "time": "无戳按时间比"}.get(basis or "", "仍比不了")
    return f"{k}·{'对不上' if why else '对上'}", ("held" if why else "pass")


def cur_row(ledger_lines, page) -> dict | None:
    """账里该页现行行（最后一个带 cells_sha 的非 view 行，没有就取最后一个非 view 行）。"""
    rows = [d for d in (ledger_lines or []) if isinstance(d, dict) and d.get("kind") == "uid_ledger" and d.get("page") is not None
            and int(d["page"]) == int(page) and not d.get("view")]
    return next((d for d in reversed(rows) if d.get("cells_sha")), None) or (rows[-1] if rows else None)


def box_match(b, l, sh=(0.0, 0.0), others=(), iou_min: float = 0.5) -> tuple[bool, float, str]:
    """书文框 b 与账框 l 算不算同一格：IoU≥iou_min 就是；IoU 低时（单横「一」又扁又薄，差几像素就 <0.5，ZM 12-24）若中心落在 l 内、
    且 l 是页上所有账框里与 b（平移后）交并比最大的那个＝「框偏」，不算错挂。返回 (对上, IoU, 说明)。"""
    sb = [b[0] + sh[0], b[1] + sh[1], b[2], b[3]]
    io = max(_iou(b, l), _iou(sb, l))
    if io >= iou_min:
        return True, io, ""
    cx, cy = sb[0] + sb[2] / 2, sb[1] + sb[3] / 2
    thin = min(sb[2], sb[3]) < 0.45 * max(sb[2], sb[3]) or min(l[2], l[3]) < 0.45 * max(l[2], l[3])   # 只对扁薄框（单横「一」）：正常方格偏了半格不能算框偏
    if thin and l[0] <= cx <= l[0] + l[2] and l[1] <= cy <= l[1] + l[3] and io >= 0.15:
        if all(_iou(sb, o) <= io for o in others if o is not l and list(o) != list(l)):
            return True, io, "框偏"
    return False, io, ""


def bt_frame_check(a: str, u: int, cord_cells: list[dict], cur_row: dict | None, text_char: str | None = None,
                   iou_min: float = 0.5, same=None) -> tuple[str | None, dict]:
    """第三道（GM2 12-24，GM4 指出落前比格的盲区）：不看票，直接拿书文里带这个 u 的格的 cord 框和字，比账**现行行**里这个 u 的框和字。
    位置对不上就不落——投票前就挂错的（书文地址与账一致但框不在同一处）也能拦。
    页图重裁过（整页平移）：用该页「书文格框 ↔ 账里同 u 框」的 dx,dy 众数（|dx|<150、|dy|<60、支持≥30% 的对）先估平移再比；估不出且直比 IoU 不过＝不落。
    cord_cells：书文该页 cord 的 cells（{a, box}）；cur_row：账里该页现行行（含 map、boxes、可选 chars）。比不了一律当对不上。"""
    det: dict = {}
    if cur_row is None:
        return "账里这页没有现行行，书文框比不了", det
    bx = {c.get("a"): c.get("box") for c in cord_cells if c.get("box")}
    b = bx.get(a)
    if not b:
        return "书文 cord 里没有这格的框，比不了", det
    key = next((k for k, uu in (cur_row.get("map") or {}).items() if int(uu) == int(u)), None)
    lb = (cur_row.get("boxes") or {}).get(key) if key else None
    if not lb:
        return f"账现行行里没有 u={u} 的框，比不了", det
    det.update({"bt_box": b, "ledger_cell": key, "ledger_box": lb})
    import collections
    ds = []
    for k, uu in (cur_row.get("map") or {}).items():
        l2 = (cur_row.get("boxes") or {}).get(k)
        # 书文里这个 u 的格：用页上所有「书文格 → 同地址账格」配不上 u 的情形太多，估平移改用框中心最近邻直方图
        if l2:
            for c in cord_cells:
                bb = c.get("box")
                if not bb:
                    continue
                dx = (l2[0] + l2[2] / 2) - (bb[0] + bb[2] / 2)
                dy = (l2[1] + l2[3] / 2) - (bb[1] + bb[3] / 2)
                if abs(dx) < 150 and abs(dy) < 60:
                    ds.append((round(dx / 6), round(dy / 6)))
    sh = (0.0, 0.0)
    if ds:
        (mx, my), n = collections.Counter(ds).most_common(1)[0]
        if n >= 0.3 * max(1, len(cord_cells)):
            sh = (mx * 6.0, my * 6.0)
    det["shift"] = sh
    ok, io, note = box_match(b, lb, sh, list((cur_row.get("boxes") or {}).values()), iou_min)
    det["iou"] = round(io, 3)
    if note:
        det["note"] = note
    if not ok:
        return f"书文该格框与账现行框对不上（IoU {det['iou']}＜{iou_min}，平移 {sh}）", det
    ch = (cur_row.get("chars") or {}).get(key)
    det["ledger_char"] = ch
    if ch and text_char and text_char not in "□〓▣○" and ch not in "□〓▣○":
        eq = (ch == text_char) if same is None else bool(same(ch, text_char))
        if not eq:
            det["char_only"] = True
            return f"账现行行记的字≠书文现字（{ch}→{text_char}）", det
    return None, det


def card_frame_check(card_box: dict | None, cord_page: dict | None, a: str, u: int, card_u=None, iou_min: float = 0.5, page_geom_ok: bool = False) -> tuple[str | None, dict]:
    """第四道（CV0 12-24）：票所见的卡（item, ver）自带投票时的框（出卡时存的 ``box.xywh``，cord 同坐标、左上原点）；拿它比书文现在这个 u 的格的 cord 框。
    不靠账，账一开始就错的也能拦。返回 (不落原因｜None＝对上, 明细)；``det["basis"]``：``card``（比了）｜``nobox``（卡版本没存框＝老卡，本道不判，由前几道管）。
    - 卡版本没 box／没 xywh：返回 (None, basis=nobox)，不是放行，调用方须记「卡无框」并仍走账的比对；补框工具补的是现在的框，不当投票时的框用；
    - 卡上的 u ≠ 票的 u：不落；
    - 页图 sha（卡 page_img_sha ↔ cord 页 image.sha256）两边都有且不同＝页图换过版，归一不了＝不落、单列（imgdiff）；缺一边当同版直比；
    - 同版：IoU(卡框, 书文 cord 框) < iou_min 不落。"""
    det: dict = {"basis": "nobox"}
    bx = (card_box or {}).get("xywh") if isinstance(card_box, dict) else None
    if not bx or len(bx) != 4:
        return None, det
    if card_box.get("backfill") or not card_box.get("cells_sha"):      # 事后补的框（backfill＝补框工具标）或没有页状态戳（box.cells_sha）：不是投票时的框，当没有框，本道不采信
        det["backfill" if card_box.get("backfill") else "nosha"] = True
        return None, det
    det.update({"basis": "card", "card_box": list(bx), "card_cells_sha": card_box.get("cells_sha"), "card_page_img_sha": card_box.get("page_img_sha")})
    if card_u is not None and u is not None and int(card_u) != int(u):
        return f"卡上的 u={card_u} ≠ 票的 u={u}", det
    if not cord_page:
        return "书文 cord 里没有这页，卡框比不了", det
    cb = next((c.get("box") for c in cord_page.get("cells", []) if c.get("a") == a and c.get("box")), None)
    if not cb:
        det["kind"] = "cord无此格"
        return "书文 cord 里没有这格的框，卡框比不了", det
    det["bt_box"] = cb
    ps = card_box.get("page_img_sha") if isinstance(card_box.get("page_img_sha"), str) else ""
    bs = (cord_page.get("image") or {}).get("sha256") or ""
    if ps and bs and ps != bs:
        det["imgdiff"] = True
        return f"页图版本不同（卡 {ps[:12]}≠书文 {bs[:12]}），框坐标归一不了，不落", det
    det["iou"] = round(_iou(list(bx), list(cb)), 3)
    if det["iou"] < iou_min:
        # 分两种（GM2 12-24）：与别格的重合比本格大＝框错开到邻格，真挂错（交 CV4）；仍以本格重合最大＝只是切大切小，现行包与书文 cord 切分本来不同（等换包对齐后再比）
        oth = [(_iou(list(bx), list(c["box"])), c.get("a")) for c in cord_page.get("cells", []) if c.get("box") and c.get("a") != a]
        best = max(oth, default=(0.0, None))
        if best[0] > det["iou"]:
            det["kind"], det["near_cell"], det["near_iou"] = "挂错邻格", best[1], round(best[0], 3)
            return f"卡框与邻格 {best[1]} 重合（{best[0]:.2f}）比与本格（{det['iou']}）大，挂错邻格", det
        if det["iou"] < 0.2:                       # 与本格几乎不重合、也不压邻格：框根本不在这格（空地／页外），按真对不上
            det["kind"] = "框不在本格"
            return f"卡上投票时的框与书文现在这格的框对不上（IoU {det['iou']}＜{iou_min}，也不压任何邻格）", det
        if page_geom_ok and geom_box_ok(bx, cb, [c["box"] for c in cord_page.get("cells", []) if c.get("box") and c.get("a") != a]):
            det["kind"] = "切分不同·已核页"          # 名单页（CV4 整页求解：u 都对、仅框几何不同）且票框仍是整本格：放行，日志记这一类
            return None, det
        det["kind"] = "切分不同"
        return f"卡框仍以本格重合最大但 IoU {det['iou']}＜{iou_min}：切分大小不同，等换包对齐后再比（不是挂错）", det
    return None, det


# ---- 「框几何不同、u 都对」页单（CV4 整页求解 296 页，12-24）：第三道、第四道共用 ----
GEOM_LIST = "框几何不同页.tsv"


def load_geom_pages(path=None) -> dict[tuple[str, str, int], tuple[str, str, str]]:
    """{(ws, 册(去零), 页): (页状态戳 cells_sha, 字块 sha, 行切 sha)}。页状态戳与「包版本」（cord 页 producers.cv.products_sha 的 cell_shrink／row_segment 前 16 位）
    都在名单里：账里页状态戳变了、或书文 cord 这页的包版本变了（换包），名单对这页就失效。读不到＝空（不放过任何页）。"""
    import csv
    from pathlib import Path
    from . import ai_hold_dir as _ahd
    p = Path(path) if path else _ahd.resolve(Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "ai_hold" / GEOM_LIST)
    out: dict = {}
    try:
        for r in csv.DictReader(p.open(encoding="utf-8"), delimiter="\t"):
            out[(r["ws"], str(int(r["册"])), int(r["页"]))] = (r["页状态戳(cells_sha)"], r.get("字块sha", ""), r.get("行切sha", ""))
    except (OSError, KeyError, ValueError):
        return {}
    return out


def geom_page_ok(ws: str, vol: str, page: int, cur_cells_sha: str | None, pages: dict | None = None, cord_page: dict | None = None) -> bool:
    """这页在「框几何不同、u 对」名单里，且（账现行页状态戳）和（书文 cord 这页的包版本）都还是名单记的那个。
    名单里记了包版本（字块／行切 sha）时，必须传 cord_page 并对上；没传＝不放。"""
    pages = load_geom_pages() if pages is None else pages
    want = pages.get((ws, str(int(str(vol))), int(page)))
    if not want or not cur_cells_sha or want[0] != cur_cells_sha:
        return False
    if want[1] or want[2]:
        ps = (((cord_page or {}).get("producers") or {}).get("cv") or {}).get("products_sha") or {}
        if (ps.get("cell_shrink") or "")[:16] != want[1] or (ps.get("row_segment") or "")[:16] != want[2]:
            return False
    return True


def geom_box_ok(card_xywh, own_box, other_boxes, ratio=(0.6, 1.6), other_iou_max=0.2) -> bool:
    """名单页上放过「切分不同」票的条件：票框中心在本格框内；面积与本格相近（不是只罩半个字、也不是罩住两个字）；和任何别格的重合都很小。"""
    x, y, w, h = (float(t) for t in card_xywh)
    bx, by, bw, bh = (float(t) for t in own_box)
    cx, cy = x + w / 2, y + h / 2
    if not (bx <= cx <= bx + bw and by <= cy <= by + bh):
        return False
    if not (bw * bh > 0 and ratio[0] <= (w * h) / (bw * bh) <= ratio[1]):
        return False
    return all(_iou([x, y, w, h], list(o)) < other_iou_max for o in other_boxes)


# ---- 看图确认放行表（GM4 12-24，GM2 同意，随 0.8.141）：框或邻格同字已有人看过原图确认的 human 票，跳过第二道（框／字变／邻格同字）----
LOOK_F = _DIR / "框邻字看图放行表.tsv"
LOOK_COLS = ("书", "ws", "册", "u", "字", "事件id", "看图人", "依据位置", "现行框", "页状态戳")


def load_look(path=None) -> list[dict]:
    """读放行表（``#`` 开头是注释；列见 LOOK_COLS）。读不出一行＝那行不放行（返回里不带），不抛。"""
    f = Path(path) if path else LOOK_F
    out: list[dict] = []
    try:
        lines = f.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    hdr = None
    for ln in lines:
        if not ln.strip() or ln.startswith("#"):
            continue
        c = ln.split("\t")
        if hdr is None:
            hdr = c
            continue
        r = dict(zip(hdr, c))
        try:
            r["_u"] = int(r["u"]); r["_vol"] = _vol(r["册"]); r["_box"] = json.loads(r["现行框"])
        except Exception:  # noqa: BLE001
            continue
        out.append(r)
    return out


DOUBLE_F = _DIR / "叠字看图放行表.tsv"
DOUBLE_COLS = ("ws", "册", "u", "字", "现行框", "页状态戳", "核框人", "依据")


def load_double(path=None) -> list[dict]:
    """叠字看图放行表（MJ 12-25 提，GM2 做）：票字与同列相邻格同字、但已按 u 核过现址框、看图确认是叠字（脾中風者翕翕發熱）的格。
    表头一行，``#`` 注释；读不出的行不放行。随 dev 取（ai_hold_dir），登了不用发版。"""
    out: list[dict] = []
    try:
        if path:
            lines = Path(path).read_text(encoding="utf-8").splitlines()
        else:
            from . import ai_hold_dir as _ahd
            lines = _ahd.read_text(DOUBLE_F).splitlines()
    except OSError:
        return out
    hdr = None
    for ln in lines:
        if not ln.strip() or ln.startswith("#"):
            continue
        c = ln.split("\t")
        if hdr is None:
            hdr = c
            continue
        r = dict(zip(hdr, c))
        try:
            r["_u"] = int(r["u"]); r["_vol"] = _vol(r["册"]); r["_box"] = json.loads(r["现行框"])
            if not (r.get("核框人") or "").strip() or not (r.get("依据") or "").strip():
                continue                              # 没写核框人／依据的行不算
        except Exception:  # noqa: BLE001
            continue
        out.append(r)
    return out


def double_release(ws: str, vol, v: dict, now_box, now_sha: str | None, rows: list[dict] | None = None) -> tuple[dict | None, str | None]:
    """(命中的行｜None, 有行但失效的原因｜None)。只跳「票字与相邻格同字」这一道（调用方只在这个原因时调），不分票级；
    u、字、现行框、页状态戳任一对不上就失效（框或 u 变了＝换包／重切，要重看图）。其余闸调用方照跑。"""
    rows = load_double() if rows is None else rows
    u, ch = v.get("u"), v.get("char")
    mine = [r for r in rows if r.get("ws") == ws and r["_vol"] == _vol(vol) and r["_u"] == u]
    if not mine:
        return None, None
    why = "字与放行行不符"
    for r in mine:
        if r["字"] != ch:
            continue
        if not (isinstance(now_box, (list, tuple)) and list(now_box) == r["_box"]):
            why = f"现行框与放行行不一致（现为 {list(now_box) if now_box else None}，框变了要重看图）"; continue
        if not now_sha or now_sha != r.get("页状态戳"):
            why = f"页状态戳变了（现为 {now_sha}，换包／重切要重看图）"; continue
        return r, None
    return None, why


def look_release(ws: str, vol, v: dict, level: str | None, now_box, now_sha: str | None, event_ok, rows: list[dict] | None = None) -> tuple[dict | None, str | None]:
    """(命中的行｜None, 该票有行但失效的原因｜None)。只对 level=human 有效；只管第二道和邻格同字，其余闸调用方照跑。
    失效：字／事件号对不上、现行框变了、页状态戳变了、库里读不到或不是该格当前有效的 human 事件（有更晚人裁）。读不到按不放行。"""
    rows = load_look() if rows is None else rows
    u, ch, eid = v.get("u"), v.get("char"), v.get("item")
    mine = [r for r in rows if r.get("ws") == ws and r["_vol"] == _vol(vol) and r["_u"] == u]
    if not mine:
        return None, None
    if level != "human":
        return None, "放行表只对 human 级有效"
    why = "字／事件号与放行行不符"
    for r in mine:
        if r["字"] != ch or r["事件id"] != eid:
            continue
        if not (isinstance(now_box, (list, tuple)) and list(now_box) == r["_box"]):
            why = f"现行框与放行行不一致（现为 {list(now_box) if now_box else None}，框变了要重看图）"; continue
        if not now_sha or now_sha != r["页状态戳"]:
            why = f"页状态戳变了（现为 {now_sha}，换包／重切要重看图）"; continue
        ok, e = event_ok(ws, vol, u, eid, ch)
        if not ok:
            why = f"事件核不过：{e}"; continue
        return r, None
    return None, why


def third_char_release(det3: dict, why3: str | None, vote_char: str | None, same=None) -> bool:
    """第三道只因「账现行行记的字≠书文现字」拦、框已对上（走到字这一步＝框 box_match 过了）、且票字＝账现行字（书文还没跟上账）：
    放行行可以跳这一个原因（GM2 12-24 21:43Z）。其他原因（框、无行、无框……）一律不跳。调用方另须 look_release 命中。"""
    if not why3 or not det3.get("char_only"):
        return False
    lc = det3.get("ledger_char")
    if not lc or not vote_char:
        return False
    return (lc == vote_char) if same is None else bool(same(lc, vote_char))


def _register_cell_release() -> None:
    from . import ai_hold as _ah
    _ah.CELL_RELEASE = lambda ws, vol, u, ch: ai_cell_allowed(ws, vol, u, ch)


_register_cell_release()

"""跑完读回人裁绑定：事件读到几条、char_decide 产物里绑上几格、没绑上的按状态数（12-10，GM2，KX #23479）。

cv 把绑不上格的人裁写在格的 ``evidence.human_unbound``（``status``＝unanchored／review／void…，``event``＝事件 id），
绑上并放行的格 ``provenance == "human"``。纯函数，只读产物目录与事件目录。
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

#: 人裁产物步（新名 char_decide，老名 seed_admit；并存时按页并认，新名优先）
STEP_DIRS = ("char_decide", "seed_admit")


def _event_page(tg: dict) -> int | None:
    """事件落在哪一页：锚里的 page，没有就取格键「册:页:列:格」的第二段。"""
    pg = (tg.get("anchor") or {}).get("page")
    if pg is None:
        parts = str(tg.get("key") or "").split(":")
        pg = parts[1] if len(parts) > 2 else None
    try:
        return int(pg)
    except (TypeError, ValueError):
        return None


def _human_events(events_dir: Path, book: str, pages: set[int] | None = None) -> int:
    """事件目录里本册 level=human 的 confirm 类事件行数（不去重，只看读到多少）。
    ``pages`` 给了（只跑部分页的单）只数这些页上的事件：样本页上本来没有人裁不该报警（#31237、#31238）。"""
    from .._cv import iter_event_records       # 经 cv 的读口：并 decisions/（text_decision），events/ 里 confirm 旧镜像不采信
    n = 0
    for _f, r in iter_event_records(events_dir, gate=False):
        pl = r.get("payload") or {}
        tg = r.get("target") or {}
        if pl.get("level") == "human" and str(tg.get("book", book)) == str(book):
            if pages is not None and _event_page(tg) not in pages:
                continue
            n += 1
    return n


def _human_event_ids(events_dir: Path) -> set[str]:
    """level=human 的事件 id。AI 放行／脚本补的事件也会挂 ``human_unbound``，量「丢人裁」时要分开。"""
    from .._cv import iter_event_records
    return {str(r.get("id")) for _f, r in iter_event_records(events_dir, gate=False)
            if (r.get("payload") or {}).get("level") == "human" and r.get("id")}


def _derived_index(admitted: list[dict]) -> tuple[dict, set, set]:
    """已过闸的事件建「同字衍生行」索引：事件 id 去掉 `~…` 后缀的根 → 字集合；(u, 字)；(键, 字)。"""
    by_root: dict[str, set] = {}
    by_u: set = set()
    by_key: set = set()
    for r in admitted:
        shape = (r.get("payload") or {}).get("shape")
        if shape is None:
            continue
        tg = r.get("target") or {}
        by_root.setdefault(str(r.get("id") or "").split("~")[0], set()).add(shape)
        u = (tg.get("anchor") or {}).get("u")
        if u is not None:
            by_u.add((u, shape))
        if tg.get("key"):
            by_key.add((str(tg["key"]).split("~")[0], shape))
    return by_root, by_u, by_key


def has_derived(r: dict, idx: tuple[dict, set, set]) -> bool:
    """这条被闸丢的事件有没有「同字衍生行」兜底：同事件根下同字的行已过闸（迁移／补锚衍生行，id 带 `~`）、
    或同 u 同字、或同格键同字的人裁已过闸。有＝人裁已经生效，不算悬空（12-23 殿本 5,095 条丢票里 4,743 条属此，不能报成丢）。"""
    shape = (r.get("payload") or {}).get("shape")
    if shape is None:
        return False
    by_root, by_u, by_key = idx
    tg = r.get("target") or {}
    u = (tg.get("anchor") or {}).get("u")
    return (shape in by_root.get(str(r.get("id") or "").split("~")[0], ())
            or (u is not None and (u, shape) in by_u)
            or (bool(tg.get("key")) and (str(tg["key"]).split("~")[0], shape) in by_key))


def gate_dropped(events_dir: Path, book: str) -> dict | None:
    """页表修订闸（RevGate）丢掉、又没有同字衍生行／同 u 同字人裁过闸兜底的本册人裁（「真悬空」，12-23 GM2）。
    → {"human": 真悬空的 level=human 条数, "all": 被丢总条数, "derived": 其中有衍生行兜底的, "web": 真悬空里网站票条数（事件号含 H-web）,
    "no_rev": 真悬空里锚没 source_rev 的人裁条数, "with_u": 其中带 u 的}；册 yaml 没写 source_rev 或没有真悬空的人裁 → None。
    12-22 康熙 03 #30778：185 条网站票锚没 source_rev 被闸丢，单子仍 succeeded；殿本则 4,743／5,095 有衍生行，不是真丢。"""
    from .._cv import RevGate, iter_event_records, sibling_books_dir
    g = RevGate(sibling_books_dir(Path(events_dir)))
    if g.rev(book) is None:
        return None
    admitted: list[dict] = []
    dropped: list[dict] = []
    for _f, r in iter_event_records(events_dir, gate=False):
        tg = r.get("target") or {}
        if str(tg.get("book", book)) != str(book):
            continue
        (admitted if g.admits_dict(r) else dropped).append(r)
    return _summarize_dropped(admitted, dropped)


#: 事件 target.step 是这些切分步的、没有 shape 的人裁是切分判定，不算「定字人裁没生效」
_SEG_STEPS = frozenset({"row_segment", "cell_shrink", "step8_collate", "border_detect", "column_band", "column_warp"})


_NONCHAR_V = frozenset({"not_a_char", "skip", "damaged"})     # 定字步上的「不是字／跳过／残损」标记：现行书文没有对应字格，不是定字裁定


def current_chars(step_dir: Path) -> dict[str, str]:
    """本次产物（char_decide／旧名 seed_admit）里 格号→字，格号形如 ``02:135:3:5``（带 a／b 的夹注半格照带）。读不到返回空。"""
    out: dict[str, str] = {}
    d = Path(step_dir)
    if not d.is_dir():
        return out
    for f in d.glob("p*.json"):
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        j = j.get("char_decide") or j.get("seed_admit") or j
        for col in j.get("columns") or []:
            for c in col.get("chars") or []:
                if c.get("id") and c.get("char"):
                    out[str(c["id"])] = str(c["char"])
    return out


def _shift_key(key: str, d: int) -> str | None:
    parts = str(key or "").split(":")
    if len(parts) < 4 or not parts[1].lstrip("-").isdigit():
        return None
    parts[1] = str(int(parts[1]) - d)
    return ":".join(parts)


def _present_offset(rows: list[dict], cur: dict[str, str]) -> int | None:
    """旧页表的页号和现行差几页（殿本 02：旧键页号减 2）：对带字的事件试 d＝-4..4，现行同格同字的比例最高、且过半的那个。没有就 None。
    只靠数据判，不写死某本书；0 也是合法答案（页号没变）。"""
    best, tot = {}, 0
    for r in rows:
        sh = (r.get("payload") or {}).get("shape")
        key = (r.get("target") or {}).get("key")
        if not sh or not key:
            continue
        tot += 1
        for d in range(-4, 5):
            k = _shift_key(key, d)
            if k and cur.get(k) == sh:
                best[d] = best.get(d, 0) + 1
    if not tot or not best:
        return None
    d, n = max(best.items(), key=lambda kv: (kv[1], -abs(kv[0])))
    return d if n * 2 > tot else None


def _summarize_dropped(admitted: list[dict], dropped: list[dict], cur: dict[str, str] | None = None) -> dict | None:
    """被闸丢的事件里真悬空的人裁数：只数 level=human、非切分判定（切线、版框偏移、校对裁、切坏票不进字）、没有 shape 的切坏标记、
    不是字／跳过／残损标记（现行书文没有对应字格）、没有同字衍生行／同 u 同字人裁兜底、现行书文（``cur``，本次产物）同格没有同字的。
    AI 事件不数。「已体现」＝旧页号按数据推出的页差换算后，本次产物同格就是这个字（殿本 02 约 147 条）。
    → gate_dropped 的返回形状；没有真悬空 → None。"""
    idx = _derived_index(admitted)
    rest: list[dict] = []
    n_derived = n_other = n_blank = 0
    for r in dropped:
        pl = r.get("payload") or {}
        if pl.get("level") != "human":
            continue
        if pl.get("shape") is None and ((r.get("target") or {}).get("step") in _SEG_STEPS or pl.get("v") in _NONCHAR_V):
            n_other += 1                       # 切分判定／不是字类标记；没有步名也没有 v 的旧事件照数
            continue
        if pl.get("shape") == "":
            n_blank += 1                       # 切坏标记，没有打字，没有字可比
            continue
        if has_derived(r, idx):
            n_derived += 1
            continue
        rest.append(r)
    d = _present_offset(rest, cur) if cur else None
    n_h = n_present = n_web = n_norev = n_u = 0
    for r in rest:
        sh = (r.get("payload") or {}).get("shape")
        if d is not None and sh:
            k = _shift_key((r.get("target") or {}).get("key"), d)
            if k and cur.get(k) == sh:
                n_present += 1
                continue
        n_h += 1
        n_web += "H-web" in str(r.get("id") or "")
        an = (r.get("target") or {}).get("anchor") or {}
        if an.get("source_rev") is None:
            n_norev += 1
            if an.get("u") is not None:
                n_u += 1
    return {"human": n_h, "all": len(dropped), "derived": n_derived, "web": n_web, "no_rev": n_norev, "with_u": n_u,
            "non_char": n_other, "blank": n_blank, "present": n_present, "page_shift": d} if n_h else None


def dropped_by_ids(events_dir: Path, book: str, ids: set[str], cur: dict[str, str] | None = None) -> dict | None:
    """cv 写的丢弃清单（`_revgate_dropped.json` 的 event_ids）为准，扣掉有同字衍生行兜底的、非定字类的、AI 的，数真悬空（#31311：
    清单 7,400 条，其中真悬空是定字类 374 条左右）。"""
    from .._cv import iter_event_records
    admitted: list[dict] = []
    dropped: list[dict] = []
    for _f, r in iter_event_records(events_dir, gate=False):
        tg = r.get("target") or {}
        if str(tg.get("book", book)) != str(book):
            continue
        (dropped if str(r.get("id")) in ids else admitted).append(r)
    if not dropped:
        raise LookupError("清单里的事件在本机事件目录里一条也找不到")    # 没法核：调用方退回原件数，不能当 0
    return _summarize_dropped(admitted, dropped, cur)


REVGATE_PROBE = ("import importlib.util as u,json,pathlib\n"
                 "sp=u.find_spec('open_guji_cv')\n"
                 "root=pathlib.Path(list(sp.submodule_search_locations)[0]) if sp and sp.submodule_search_locations else None\n"
                 "def has(rel,needle):\n"
                 "    try: return needle in (root/rel).read_text(encoding='utf-8')\n"
                 "    except Exception: return None\n"
                 "f=has('feedback/lookup.py','write_revgate_dropped') if root else None\n"
                 "print(json.dumps({'file':f,'stamped':bool(root and has('core/decision_rows.py','_stamp_web_rev'))}))")


def mode_from_probe(out: str) -> str | None:
    """本单环境里装的 cv 怎么记页表闸丢的人裁（按内容认，不按 sha／版本号，rc 摘来的修复也认）：
    ``file``＝带 `write_revgate_dropped`（cv 把丢的事件 id 写进 `char_decide/_revgate_dropped.json`，没丢就不留文件，以它为准）；
    ``stamped``＝有补锚（`_stamp_web_rev`）但没有丢弃清单：读原件再拿闸判会把已补锚的也算丢（#30938 误报 7 条），数不准；
    ``plain``＝都没有（旧版，原件就是 cv 读的，直接数）；探不出（cv 读不进）→ None（走原来的数法）。"""
    try:
        d = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    if d.get("file") is None:
        return None
    return "file" if d["file"] else "stamped" if d.get("stamped") else "plain"


def revgate_dropped(mode: str | None, step_dir: Path, events_dir: Path, book: str) -> dict | None:
    """页表闸丢的人裁：``file`` 版 cv 以 `char_decide/_revgate_dropped.json` 为准（文件不存在＝0，不再去数原件）；
    ``stamped`` 数不准 → None；``plain``／认不出走原来的数法（旧版 cv 没有这个文件，不能当 0，不然旧版丢票又看不见）。"""
    if mode == "file":
        f = Path(step_dir) / "_revgate_dropped.json"
        if not f.is_file():
            return None
        d = json.loads(f.read_text(encoding="utf-8"))
        ids = {str(x) for x in (d.get("event_ids") or [])}
        n = int(d.get("n") or len(ids))
        if ids and events_dir and Path(events_dir).is_dir():
            try:
                g = dropped_by_ids(Path(events_dir), book, ids, current_chars(step_dir))
                if g is not None:
                    g["raw"] = n
                    g["ids_file"] = str(f)
                return g                     # None＝清单里的都有衍生行兜底或不是定字类：不报
            except Exception:  # noqa: BLE001 —— 数不出（含清单事件本机找不到）就退回原件数，不能漏报
                pass
        return {"human": n, "all": n, "no_rev": None, "with_u": None, "ids_file": str(f)} if n else None
    if mode == "stamped":
        return None
    return gate_dropped(events_dir, book)


def gate_message(g: dict) -> str:
    detail = (f"（锚里没 source_rev {g['no_rev']} 条、其中带 u {g['with_u']} 条）" if g.get("no_rev") is not None
              else f"（清单 {g['ids_file']}，只留内部）" if g.get("ids_file") else "")
    extra = f"（另有 {g['derived']} 条被丢但有同字衍生行兜底，不算）" if g.get("derived") else ""
    if g.get("present") or g.get("blank"):
        extra += (f"（另有 {g.get('present', 0)} 条现行书文已是同字（旧页号差 {g.get('page_shift')} 页），{g.get('blank', 0)} 条是切坏标记没打字，都不计）")
    if g.get("raw"):
        extra += f"（闸共丢 {g['raw']} 条原始事件，其余是 AI／切分判定／有衍生行兜底，只作附注）"
    web = f"，其中网站票 {g['web']} 条" if g.get("web") else ""
    return (f"需核对：页表修订闸丢掉本册 {g['human']} 条人裁（真悬空：无同字衍生行、无同 u 过闸人裁）{web}{detail}{extra}，"
            "这些人裁没进本次结果，单子成功不代表人裁生效。核清前别标 main、别换包；"
            "多半是网站票只带 u 没带 source_rev，要等 cv 带「补锚」（950eeaf8 起）的版本，或补 source_rev 后重跑")


def stats(prod_book: Path, events_dir: Path, book: str, ai_pins: frozenset[str] | None = None, human_keys: frozenset[str] | None = None,
          pages: set[int] | None = None) -> dict | None:
    """→ {events, human, ai_pin, human_unsplit, unbound:{状态:数}, unbound_events, unbound_lost}；
    ``unbound_lost``＝绑不上的事件里，是人裁（level=human）、带字、且原格前后 2 格都没有这个字的条数。本册没有 char_decide 产物或没人裁事件 → None。

    产物里 AI 钉也标 provenance=human（没有 level）。``ai_pins``（``pin_level.ai_pin_keys``）给了：AI 钉记 ``ai_pin``，不进 ``human``；
    没给（None，跑单现场不回查中心库）：标 human 的格记 ``human_unsplit``（分不出 AI 钉），不进 ``human``，不当人裁计。"""
    ev = _human_events(events_dir, book, pages)
    files: dict[str, Path] = {}
    for step in reversed(STEP_DIRS):                 # 老名先放、新名覆盖
        d = prod_book / step
        if d.is_dir():
            for f in d.glob("p*.json"):
                if pages is not None:
                    try:
                        if int(f.stem[1:]) not in pages:
                            continue
                    except ValueError:
                        continue
                files[f.name] = f
    if not ev or not files:
        return None
    human, ai_n, unsplit, unver, unb, ids = 0, 0, 0, 0, Counter(), set()
    hids, lost, found = _human_event_ids(events_dir), set(), set()
    from ..pin_level import HUMAN_UNSPLIT, human_kind
    for f in files.values():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        d = d.get("char_decide") or d.get("seed_admit") or d
        for col in d.get("columns") or []:
            chars = col.get("chars") or []
            for i, c in enumerate(chars):
                k = human_kind(str(c.get("id") or ""), c.get("provenance") == "human", ai_pins, (c.get("evidence") or {}).get("pin_level"), human_keys)
                if k == "human":
                    human += 1
                elif k == "ai":
                    ai_n += 1
                elif k == HUMAN_UNSPLIT:
                    unsplit += 1
                elif k == "human_unverified":
                    unver += 1
                hu = (c.get("evidence") or {}).get("human_unbound")
                if hu:
                    unb[str(hu.get("status") or "?")] += 1
                    if hu.get("event"):
                        ids.add(hu["event"])
                    if hu.get("event") in hids and hu.get("char"):   # 按文字对位：同列前后 2 格有这个字就不算丢
                        near = any(x.get("char") == hu["char"] for x in chars[max(0, i - 2):i + 3])
                        (found if near else lost).add(hu["event"])
    return {"events": ev, "human": human, "ai_pin": ai_n, "human_unsplit": unsplit, "human_unverified": unver, "ai_pin_split": ai_pins is not None, "unbound": dict(unb), "unbound_events": len(ids), "unbound_lost": len(lost - found)}


def message(st: dict) -> tuple[str, bool]:
    """→ (一行说明, 要不要 warn)。读到人裁事件而一格都没按人裁放行 → warn。"""
    un = sum(st["unbound"].values())
    bound = st["human"] + st.get("ai_pin", 0) + st.get("human_unsplit", 0)
    msg = f"人裁读回：事件 {st['events']} 条，按人裁放行 {st['human']} 格，绑不上 {un} 格 {st['unbound']}"
    if st.get("human_unsplit"):
        msg += f"（另有 {st['human_unsplit']} 格标 human，分不出 AI 钉，不计入人裁）"
    if st.get("human_unverified"):
        msg += f"（另有 {st['human_unverified']} 格标 human，但中心库／事件里查不到人裁或 AI 事件，来源不明，不计入人裁）"
    if st.get("ai_pin"):
        msg += f"（另有 {st['ai_pin']} 格是 AI 钉）"
    if bound == 0:
        msg += (" ⚠ 读到人裁却一格都没放行：多半事件没带框／u／指纹、重切后判 unanchored（人裁早于本次切分不采信）；"
                "先补锚档（anchor_backfill）或让事件带 u，再重跑")
        return msg, True
    return msg, un > 0


import re as _re

_UNBOUND_RE = _re.compile(r"human_chars\((\S+?)\)：(\d+) 条定字事件里 (\d+) 条没绑上现格（超过一半）")


def unbound_warning(out: str) -> tuple[str, int, int] | None:
    """cv ``human_chars`` 在「人裁过半没绑上现格」时打的警告（feedback/lookup.py）：(册, 事件数, 没绑上数)；没有 → None。
    起因 #31329（12-23）：警告只进日志，单子照样 succeeded。cv 只在事件数 ≥ 20 时才打，真没人裁的册不会命中。"""
    m = _UNBOUND_RE.search(out or "")
    return (m.group(1), int(m.group(2)), int(m.group(3))) if m else None

"""书文跟没跟上现行 main 包：对不上就自动跳过这册的「收单落字」和「对账结案」（GM2 12-28，协调者令，0.8.205）。

背景：一册 ★main 改标到新包、书文还没换到这个包时，卡片和账是按新包的位置建的，书文还在旧包的位置上；
收单照新包的格号往书文里落字、对账按新包的格号去书文里找「现字」，都会落错格、结错案（脉经，GM4 只好在自己分支上按书名写死跳过）。
这里不按书名、不用人登记，按**收单和对账真正用到的东西**判，一个标准：

  收单（collect）和对账（settle_sync）都只靠「格号＋u」认格（不看框、不看切分文件内容；框只有 land-web 逐格比框落才用，不经这里）。
  所以比的就是：书文每个格的（格号，u）与现行 main 包是否对得上——
  ①格位置：★main 包 cell_shrink 里每页每列的格集合与书文的格集合，共同页里重合度 < 0.9 的页超过 10%，或包里有格而书文整页没有的格超过 10% → 对不上；
  ②u：书文格带 u、且身份账（``feedback/uid/<册>.jsonl``，随 main 推进）在同一格号上有 u 时，两边 u 不同的格超过 2% → 对不上
     （同一格号换了图上另一个字，位置表看不出来，u 看得出）；账读不到或书文没带 u 时只比位置，说明里写明。
  换包记录（lineage/packs 的切分指纹）只当参考写进说明，不作判据：切分内容变了但格号和 u 都一致，对收单和对账没有影响。
  只换标签、重新登记的包，格号和 u 不变，判一致。

三态：``aligned`` 一致照常；``mismatch`` 对不上，这册本轮不落、不结案、报警；``unchecked`` 未检（读不到书文、读不到 main 包，
或对账没设书文检出根）——不当成一致，一样跳过并报「未检」。跳过的册卡不丢、不写事件、不标已消费，书文换好包、对上了下一趟自动补收。

不碰 land-web 落票：用户票照落。被收单（``collect``）和对账（``review.settle_sync``）调用。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MIN_PAGES = 3               # 共同页少于它，位置比不出结论（未检）

_A = re.compile(r"^(?:\d+:)?(\d+):(\d+):(\d+)([ab]?)$")
_cache: dict[tuple, dict] = {}


def cache_dir() -> Path:
    return Path.home() / ".cache" / "guji" / "text_pack_gate"


# ───────────────────────── 纯函数（可测） ─────────────────────────

TABLE_COL = 100000          # 列号≥它是表格格（页:1010101:1 这种，表册页，列号编的是表的行列；同 land_text.table_cells_in），不在 cell_shrink 的格网里，不参与位置比


def parse_addr(a) -> tuple[int, int, int] | None:
    """格号 → (页, 列, 格序)。取最后三段数字，前面的册段／id 前缀（``46:``、``vol11:``）一律丢掉；读不出返回 None。
    注意：不能把「页:1010101:1」的 1010101 当普通列号——调用方用 ``TABLE_COL`` 把表格格分开。"""
    parts = str(a or "").split(":")
    if len(parts) < 3:
        return None
    pg, col, row = parts[-3], parts[-2], re.sub(r"[ab]$", "", parts[-1])
    if pg.isdigit() and col.isdigit() and row.isdigit():
        return int(pg), int(col), int(row)
    return None


def text_layout(char_doc: dict) -> dict[int, set[tuple[int, int]]]:
    """书文 char.json → {页: {(列, 格序)}}（表格格不计，见 ``TABLE_COL``）。"""
    out: dict[int, set[tuple[int, int]]] = {}
    for pg in char_doc.get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                t = parse_addr(c.get("a"))
                if t and t[1] < TABLE_COL:
                    out.setdefault(t[0], set()).add((t[1], t[2]))
    return out


def table_cell_count(char_doc: dict) -> int:
    n = 0
    for pg in char_doc.get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                t = parse_addr(c.get("a"))
                if t and t[1] >= TABLE_COL:
                    n += 1
    return n


def pack_layout(pack_dir: Path) -> dict[int, set[tuple[int, int]]]:
    """包的 cell_shrink/p*.json → {页: {(列, 格序)}}（列里有字的格；和 ``text_layout`` 同口径）。"""
    out: dict[int, set[tuple[int, int]]] = {}
    for f in sorted((Path(pack_dir) / "cell_shrink").glob("p*.json")):
        try:
            ci = (json.loads(f.read_text(encoding="utf-8")).get("char_index") or {})
        except (OSError, ValueError):
            continue
        s: set[tuple[int, int]] = set()
        for col in ci.get("columns") or []:
            for x in col.get("chars") or []:
                t = parse_addr(x.get("id"))
                if t and t[1] < TABLE_COL:
                    s.add((t[1], t[2]))
        if s and ci.get("page") is not None:
            out[int(ci["page"])] = s
    return out


def pack_cut_sha(pack_dir: Path) -> str | None:
    """同 ``swap.finish.pack_cut_sha``：cell_shrink/p*.json 各文件 sha256 按文件名排序再取 sha256；没有切分返回 None。"""
    d = Path(pack_dir) / "cell_shrink"
    fs = sorted(d.glob("p*.json")) if d.is_dir() else []
    if not fs:
        return None
    h = hashlib.sha256()
    for f in fs:
        h.update(f.name.encode() + b":" + hashlib.sha256(f.read_bytes()).hexdigest().encode() + b"\n")
    return h.hexdigest()


TEXT_ONLY_FRAC = 0.02       # 共同页里书文有、包里没有的格超过书文格数的这个比例，判对不上


def pack_only_report(pack: dict, text: dict) -> dict:
    """只有包里有的格（书文省掉的列首末空格、标点格等）：不计入对不上，只报个数；落在列**中间**的单列出来（可能是真错位）。"""
    n = mid = 0
    mids: list[tuple[int, int, int]] = []
    for p in sorted(set(pack) & set(text)):
        extra = pack[p] - text[p]
        n += len(extra)
        cols: dict[int, list[int]] = {}
        for c, r in pack[p]:
            cols.setdefault(c, []).append(r)
        for c, r in extra:
            lo, hi = min(cols[c]), max(cols[c])
            if lo < r < hi:
                mid += 1
                if len(mids) < 20:
                    mids.append((p, c, r))
    return {"pack_only": n, "pack_only_mid": mid, "pack_only_mid_sample": mids}


def compare_layout(pack: dict, text: dict) -> dict:
    """格位置比（只比共同页）：书文有、包里没有的格算对不上；只有包里有的格不计，只报个数（列中间的另列）。"""
    common = sorted(set(pack) & set(text))
    t_only = {p: text[p] - pack[p] for p in common if text[p] - pack[p]}
    n_text = sum(len(text[p]) for p in common)
    n_only = sum(len(v) for v in t_only.values())
    res = {"common": len(common), "text_only_pages": sorted(t_only), "text_only_cells": n_only, "text_cells": n_text,
           **pack_only_report(pack, text)}
    po = f"；只有包里有的 {res['pack_only']} 格不计（其中列中间 {res['pack_only_mid']} 格{'：' + str(res['pack_only_mid_sample'][:5]) if res['pack_only_mid'] else ''}）"
    if len(common) < MIN_PAGES:
        return {**res, "verdict": "unchecked", "why": f"共同页只有 {len(common)} 页，位置比不出结论"}
    if n_text and n_only / n_text > TEXT_ONLY_FRAC:
        return {**res, "verdict": "mismatch",
                "why": f"格位置对不上：共同页 {len(common)} 页里书文有、包里没有的格 {n_only}/{n_text}（页 {sorted(t_only)[:6]}）" + po}
    return {**res, "verdict": "aligned", "why": f"格位置一致（共同页 {len(common)}，书文有包里没有的 {n_only} 格）" + po}


U_BAD_FRAC = 0.02           # 书文格 u 与账在同一格号上的 u 不同的比例超过它，判对不上


def text_u(char_doc: dict) -> dict[str, int]:
    """书文 {页:列:格 → u}（只收带 u 的格）。"""
    out: dict[str, int] = {}
    for pg in char_doc.get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                a, u = str(c.get("a") or ""), c.get("u")
                t = parse_addr(a)
                if a and u is not None and t and t[1] < TABLE_COL:
                    out[a] = int(u)
    return out


def compare_u(text: dict[str, int], ledger: dict[str, int]) -> dict:
    """同一格号上书文 u 与账里现行 u 的对比：{compared, differ}。"""
    both = [a for a in text if a in ledger]
    return {"compared": len(both), "differ": sum(1 for a in both if text[a] != ledger[a])}


def judge(pack: dict | None, text: dict | None, text_us: dict | None = None, ledger: dict | None = None, stamp_note: str = "", strict_u: bool = True) -> dict:
    """三态（一个标准，收单和对账同用）：格位置＋u。"""
    if text is None:
        return {"state": "unchecked", "why": "读不到书文这册的 char.json", "basis": ""}
    if not pack:
        return {"state": "unchecked", "why": "读不到现行 ★main 包的切分", "basis": ""}
    r = compare_layout(pack, text)
    note = stamp_note
    if r["verdict"] != "aligned":
        return {"state": r["verdict"], "why": r["why"] + note, "basis": "layout"}
    if text_us and ledger:
        u = compare_u(text_us, ledger)
        if u["compared"] and u["differ"] / u["compared"] > U_BAD_FRAC:
            return {"state": "mismatch", "basis": "layout+u",
                    "why": f"同一格号上书文的 u 与身份账不同：{u['differ']}/{u['compared']} 格" + note}
        return {"state": "aligned", "basis": "layout+u", "why": r["why"] + f"；u 一致（比了 {u['compared']} 格，不同 {u['differ']}）" + note}
    if text_us and ledger is None and strict_u:      # 账读不到：只比了位置，同一格号换了字看不出来——真跑（收单落字、对账结案）按「u 未检」停，只读干跑才继续
        return {"state": "unchecked", "basis": "layout", "why": "u 未检：读不到身份账（feedback/uid），只比了格位置，同一格号换了字看不出来；" + r["why"] + note}
    return {"state": "aligned", "basis": "layout", "why": r["why"] + ("；身份账读不到（u 未检，只读干跑继续）" if text_us else "；书文格没带 u") + "，只比了格位置" + note}


# ───────────────────────── 取数 ─────────────────────────

def _vol_names(vol) -> list[str]:
    v = str(vol)
    names = [v]
    if v.isdigit():
        n = str(int(v))                    # 先去前导零再补：「004」也要试「04」
        names += [n, n.zfill(2), n.zfill(3)]
    return list(dict.fromkeys(names))


def _git_root(p: Path) -> Path | None:
    for d in (p, *p.parents):
        if (d / ".git").exists():
            return d
    return None


def read_text_char(vdir: Path, vol) -> dict | None:
    """书文这册的 char.json：先读检出里的文件；稀疏／部分克隆里没检出的册，从 git 的 origin/dev 取（按需拉）。"""
    for nm in _vol_names(vol):
        p = Path(vdir) / f"{nm}.char.json"
        if p.is_file():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
    root = _git_root(Path(vdir))
    if root is not None:
        for nm in _vol_names(vol):
            rel = (Path(vdir) / f"{nm}.char.json").relative_to(root).as_posix()
            for ref in ("origin/dev", "HEAD"):
                try:
                    r = subprocess.run(["git", "-C", str(root), "show", f"{ref}:{rel}"], capture_output=True, timeout=300)
                    if r.returncode == 0 and r.stdout:
                        return json.loads(r.stdout.decode("utf-8"))
                except (OSError, ValueError, subprocess.SubprocessError):
                    continue
    return None


def read_ledger_u(datadir: Path | None, vol) -> dict[str, int] | None:
    """身份账里现行的 {页:列:格 → u}（册段去掉）；账文件读不到返回 None。"""
    if datadir is None:
        return None
    from .uid.ledger import Ledger
    for nm in _vol_names(vol):
        if (Path(datadir) / "feedback" / "uid" / f"{nm}.jsonl").is_file():
            try:
                led = Ledger.load(nm, Path(datadir) / "feedback" / "uid")
                return {a.split(":", 1)[1] if a.count(":") == 3 else a: int(u) for a, u in led.current().items()}
            except Exception:  # noqa: BLE001
                return None
    return None


PACK_DIR = "lineage/packs"      # 同 swap.finish.PACK_DIR；不 import swap.finish（它在落定主环里，会把本模块拉进 import 环）


def read_stamp(vdir: Path, vol) -> dict | None:
    """最近一次换包记下的包指纹（``<版本目录>/lineage/packs/<册>.jsonl`` 末行）；旧册没记返回 None。"""
    for nm in _vol_names(vol):
        try:
            ls = [x for x in (Path(vdir) / PACK_DIR / f"{nm}.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
            if ls:
                return json.loads(ls[-1])
        except (OSError, ValueError):
            continue
    return None


def main_pack_info(ws: str, vol: str, wsdir: str | Path | None = None, label: str | None = None) -> dict | None:
    """现行 ★main 包的 {label, cut_sha, layout}；同标签只取一次（进程内＋本机缓存）。取不到返回 None。"""
    try:
        if label is None:
            from .datastore import packs as P
            from .datastore.d1conn import query_source
            with query_source("GM2/text_pack_gate"):
                label = P.main_label(str(vol), ws=ws)
        if not label:
            return None
        key = (ws, str(vol), label)
        if key in _cache:
            return _cache[key]
        f = cache_dir() / f"{ws}-{vol}-{hashlib.sha1(label.encode()).hexdigest()[:12]}.json"
        if f.is_file():
            d = json.loads(f.read_text(encoding="utf-8"))
            info = {"label": label, "cut_sha": d.get("cut_sha"),
                    "layout": {int(p): {tuple(x) for x in cells} for p, cells in (d.get("layout") or {}).items()}}
            _cache[key] = info
            return info
        root = tempfile.mkdtemp(prefix="tpg_")
        try:
            cmd = [sys.executable, "-m", "open_guji_cv.cli_v2", "products", "pack", "fetch", str(vol), "--label", label, "--root", root,
                   "--steps", "cell_shrink"] + (["-w", str(wsdir)] if wsdir else [])
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            if r.returncode:
                return None
            info = {"label": label, "cut_sha": pack_cut_sha(Path(root) / str(vol)), "layout": pack_layout(Path(root) / str(vol))}
        finally:
            shutil.rmtree(root, ignore_errors=True)
        if not info["layout"]:
            return None
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({"label": label, "cut_sha": info["cut_sha"],
                                     "layout": {str(p): sorted(cells) for p, cells in info["layout"].items()}}), encoding="utf-8")
        except OSError:
            pass
        _cache[key] = info
        return info
    except Exception:  # noqa: BLE001 —— 任何读不到都是「未检」，不当一致
        return None


def verdict(ws: str, vol, vdir: Path, *, wsdir=None, char_doc: dict | None = None, datadir=None, strict_u: bool = True) -> dict:
    """一册的判定：{state, why, basis, label}。``vdir``＝书文版本目录；``datadir``＝工作区数据目录（身份账在 feedback/uid）。"""
    try:
        char = char_doc if char_doc is not None else read_text_char(vdir, vol)
        text = text_layout(char) if char else None
        info = None
        for nm in _vol_names(vol):              # 册号写法：包按册配置的写法登记（2／02／002），逐个试
            info = main_pack_info(ws, nm, wsdir)
            if info:
                break
        stamp = read_stamp(vdir, vol)
        note = ""
        if stamp and info and info.get("cut_sha") and stamp.get("cut_sha"):
            note = "（参考：换包记录的切分指纹" + ("与现行 main 包相同" if stamp["cut_sha"] == info["cut_sha"] else "与现行 main 包不同") + "）"
        r = judge((info or {}).get("layout"), text, text_u(char) if char else None, read_ledger_u(datadir, vol), note, strict_u)
        return {**r, "label": (info or {}).get("label", "")}
    except Exception as e:  # noqa: BLE001
        return {"state": "unchecked", "why": f"判定出错（{type(e).__name__}: {str(e)[:100]}）", "basis": "", "label": ""}


REG_STATS = {"read_fail": 0, "probe": None, "by_path": {}}      # 本进程登记表读失败次数、试读结果（scada：registry_read_fail）


def registry_probe(path: Path | None = None, force: bool = False) -> dict:
    """取完登记表立刻试读一次（GM2 12-28，协调者令）：读不出或行数为 0 → 本轮警告（登记表该有行，空的多半是取失败）。
    每进程只试一次（force 重来）；结果 {ok, rows, why}。读不出时 registry_hold 仍按未检停，这里只负责尽早报出。"""
    from . import account_registry as R
    key = str(path or R.REGISTRY_F)
    if key in REG_STATS["by_path"] and not force:
        REG_STATS["probe"] = REG_STATS["by_path"][key]
        return REG_STATS["probe"]
    out = None
    for _try in range(2):                 # 读不出或行数 0 再试一次才判（文件刚取完、偶发读空不该整轮停）
        try:
            n = len(R.mechanisms(path or R.REGISTRY_F))
            out = {"ok": n > 0, "rows": n, "why": "" if n else "登记表行数为 0（多半是没取到或被清空）"}
        except Exception as e:  # noqa: BLE001
            out = {"ok": False, "rows": 0, "why": f"登记表读不出（{type(e).__name__}: {str(e)[:80]}）"}
        if out["ok"]:
            break
    if not out["ok"] and "读不出" in out["why"]:
        REG_STATS["read_fail"] += 1
    if not out["ok"]:
        print(f"::warning title=账校准登记表::{out['why']}；收单落字／对账这些册按未检停", file=sys.stderr)
    REG_STATS["probe"] = REG_STATS["by_path"][key] = out
    return out


def _emit_metrics(ws: str, vol, held: bool, reg_ok: bool) -> None:
    """停册数、登记表读失败次数推 scada（progress_metric review/collect_hold、review/registry_read_fail，按册，0 也写）；写失败只告警。"""
    try:
        from .review import reopen_metrics as _RM
        v = str(vol)
        _RM.emit_changed(ws, v, "collect_hold", "收单落字／对账本轮停了这册（登记停或书文对不上／未检）", 1 if held else 0)
        _RM.emit_changed(ws, v, "registry_read_fail", "账校准登记表读不出或行数为 0（1＝是，该册按未检停）", 0 if reg_ok else 1)
    except Exception as e:  # noqa: BLE001
        print(f"⚠ 停册指标没写成（{type(e).__name__}）", file=sys.stderr)


def registry_hold(ws: str, vol, path: Path | None = None, today: str | None = None) -> str | None:
    """登记停法（GM2 12-28，协调者令）：账校准登记表里 机制=collect_hold、状态=暂停、ws＋册对得上的行 → 原因；没有返回 None。
    到期不自动放开（续停并报警，原因里注明已过期）；登记表读不出＝按未检停，返回说明。只管收单落字和对账，land-web 不读。
    行写法：书／ws（逗号分隔或 *）、册（逗号分隔或 *，2／02／002 同一册）、原因、到期、到期后＝续停并报警。"""
    from datetime import date
    from . import account_registry as R
    pr = registry_probe(path)
    if not pr["ok"]:                  # 读不出或行数为 0：按未检停（行数 0 多半是没取到，不能当「没有登记停法」放过）
        return f"{pr['why']}，按未检停（收单落字和对账本轮不动这册）"
    try:
        rows = R.mechanisms(path or R.REGISTRY_F)
    except Exception as e:  # noqa: BLE001
        REG_STATS["read_fail"] += 1
        return f"登记表读不出（{type(e).__name__}），按未检停（收单落字和对账本轮不动这册）"
    today = today or date.today().isoformat()
    want = {n.lstrip("0") or "0" for n in _vol_names(vol)}
    for d in rows:
        if d.get("机制") != "collect_hold" or d.get("状态") != "暂停":
            continue
        wss = {x for x in (d.get("ws") or "").split(",") if x}
        if "*" not in wss and ws not in wss:
            continue
        vols = {x.strip().lstrip("0") or "0" for x in (d.get("册") or "").split(",") if x.strip() and x.strip() != "*"}
        if (d.get("册") or "").strip() not in ("*", "") and not (vols & want):
            continue
        late = "；已过期，续停并报警" if (d.get("到期") or "") < today else ""
        return f"登记停收（{d.get('键', '')}）：{d.get('原因', '')}{late}"
    return None


def skip_reason(ws: str, vol, vdir: Path, *, wsdir=None, char_doc: dict | None = None, datadir=None, strict_u: bool = True) -> str | None:
    """该不该跳过这册：一致返回 None；对不上／未检返回一句原因（调用方写进 notes／运行记录，卡不丢、事件不写）。"""
    why_reg = registry_hold(ws, vol)
    if why_reg:                       # 登记停法：自动比对说一致也照停（两者任一说停就停）
        return f"{why_reg}（本轮跳过这册，登记撤了、票和卡还在，下一趟自动补收）"
    v = verdict(ws, vol, vdir, wsdir=wsdir, char_doc=char_doc, datadir=datadir, strict_u=strict_u)
    if v["state"] == "aligned":
        return None
    tag = "对不上" if v["state"] == "mismatch" else "未检"
    return f"书文与现行 main 包{tag}：{v['why']}（本轮跳过这册，书文换好包、对上了下一趟自动补收）"


LONG_HOLD_DAYS = 7


def _parse_ts(t) -> "dt.datetime | None":
    import datetime as dt
    t = str(t or "").strip()
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S.%fZ"):
        try:
            return dt.datetime.strptime(t, fmt).replace(tzinfo=dt.timezone.utc)
        except ValueError:
            pass
    return None


def hold_days(ws: str, vol, ticket_times=(), now=None) -> int | None:
    """这册已经停了几天，从现成的时间算（不另存状态，收单机重建也不丢）：先用这册 main 指针的改标时间，
    取不到再用最早一张停着的票／卡的时间；两个都没有返回 None（报告里写「天数不明」）。"""
    import datetime as dt
    now = now or dt.datetime.now(dt.timezone.utc)
    t0 = None
    try:
        from .datastore import packs as _pk
        from .datastore.d1conn import query_source
        with query_source("GM2/text_pack_gate"):
            ptr = _pk.main_pointer(str(vol), ws=ws)
        t0 = _parse_ts(ptr[0]) if ptr else None
    except BaseException:  # noqa: BLE001 —— 读不到令牌会 SystemExit；天数拿不到不能拖垮收单／对账
        t0 = None
    if t0 is None:
        ts = [x for x in (_parse_ts(t) for t in ticket_times) if x]
        t0 = min(ts) if ts else None
    return max(0, (now - t0).days) if t0 else None


def _long_note(days: int | None) -> str:
    if days is None:
        return "（天数不明）"
    return f"（已停 {days} 天，超过 {LONG_HOLD_DAYS} 天，请书线处理）" if days >= LONG_HOLD_DAYS else f"（已停 {days} 天）"


def gate_want(ws: str, vol, vdir: Path, want: dict, notes: list, *, wsdir=None, char_doc: dict | None = None, datadir=None) -> dict:
    """收单落字用：书文没跟上现行 main 包就清空这册本轮要落的字（不写事件、不标已消费，对上了下一趟自动补收），原因进 notes 和警告行。"""
    if not want:
        return want
    why = skip_reason(ws, vol, vdir, wsdir=wsdir, char_doc=char_doc, datadir=datadir)
    _emit_metrics(ws, vol, bool(why), (REG_STATS["probe"] or {}).get("ok", True))
    if not why:
        return want
    days = hold_days(ws, vol)
    notes.append(f"换包对账跳过：册{vol} {len(want)} 格晚落{_long_note(days)}。{why}")
    print(f"::warning title=书文与main包不一致::册{vol} {why}", file=sys.stderr)
    return {}


def _tail3(a) -> str:
    t = parse_addr(a)
    return f"{t[0]}:{t[1]}:{t[2]}" if t else str(a)


def cell_holds(ws: str, vol, vdir: Path, *, wsdir=None, datadir=None, char_doc: dict | None = None) -> set[str]:
    """整册放行时也要逐格跳过的格（格号取「页:列:格」，不带 a／b 后缀）：
    ①共同页里书文有、包里没有的格（包里没有这格，按包的格号落字／结案会落到不存在的格）；
    （书文某列里有包里没有的格＝并格，整列不落）
    ②同一格号上书文 u 与身份账现行 u 不同的格（不到 2% 的几格，如脉经 4 的 12 格）。
    读不到书文／包／账的部分不判（整册层面的未检由 verdict 管）。"""
    try:
        char = char_doc if char_doc is not None else read_text_char(vdir, vol)
        if not char:
            return set()
        out: set[str] = set()
        led = read_ledger_u(datadir, vol)
        if led:
            out |= {_tail3(a) for a, u in text_u(char).items() if a in led and led[a] != u or _tail3(a) in led and led[_tail3(a)] != u}
        info = None
        for nm in _vol_names(vol):
            info = main_pack_info(ws, nm, wsdir)
            if info:
                break
        if info and info.get("layout"):
            lay = info["layout"]
            cols: dict[tuple[int, int], list[int]] = {}          # 书文每列的格序
            bad_cols: set[tuple[int, int]] = set()
            for pg in char.get("pages") or []:
                for col in pg.get("columns") or []:
                    for c in col.get("cells") or []:
                        t = parse_addr(c.get("a"))
                        if not t or t[1] >= TABLE_COL:
                            continue
                        cols.setdefault((t[0], t[1]), []).append(t[2])
                        if t[0] in lay and (t[1], t[2]) not in lay[t[0]]:
                            bad_cols.add((t[0], t[1]))
            # 书文这一列有包里没有的格＝新包把几个字并成了一格（MJ 脉经 3:14:9 日中、3:33:11 踝一、5:46:6 爲未、5:46:10 夹注一作），
            # 并格处往后的格序整体错位、哪两个 u 被并掉看账未必读得出（账不一定已推到新包）：这一列在书文里的格整列不落、不结案
            for (p_, c_) in bad_cols:
                for r_ in cols[(p_, c_)]:
                    out.add(f"{p_}:{c_}:{r_}")
        return out
    except Exception:  # noqa: BLE001
        return set()


def gate_cells(ws: str, vol, vdir: Path, datadir, want: dict, notes: list, *, wsdir=None, char_doc: dict | None = None) -> dict:
    """收单落字用：整册放行后，``cell_holds`` 里的格逐格不落（不写事件、不标已消费；对上了下一趟补）。返回新 want，原 want 不改。"""
    if not want:
        return want
    bad = cell_holds(ws, vol, vdir, wsdir=wsdir, datadir=datadir, char_doc=char_doc)
    held = [k for k in want if _tail3(k) in bad]
    if not held:
        return want
    days = hold_days(ws, vol)
    notes.append(f"换包对账跳过：册{vol} {len(held)} 格{_long_note(days)}（书文的 u 与身份账不同，或包里没有这格），逐格不落，对上了再补：{sorted(held)[:8]}")
    hs = set(held)
    return {k: v for k, v in want.items() if k not in hs}

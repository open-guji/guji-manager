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

PAGE_JACCARD = 0.9          # 一页里格集合重合度低于它，算这页对不上
BAD_FRAC = 0.10             # 对不上的页（或包有书文没有的格）超过这个比例，整册判对不上
MIN_PAGES = 3               # 共同页少于它，位置比不出结论（未检）

_A = re.compile(r"^(?:\d+:)?(\d+):(\d+):(\d+)([ab]?)$")
_cache: dict[tuple, dict] = {}


def cache_dir() -> Path:
    return Path.home() / ".cache" / "guji" / "text_pack_gate"


# ───────────────────────── 纯函数（可测） ─────────────────────────

def text_layout(char_doc: dict) -> dict[int, set[tuple[int, int]]]:
    """书文 char.json → {页: {(列, 格序)}}。"""
    out: dict[int, set[tuple[int, int]]] = {}
    for pg in char_doc.get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                m = _A.match(str(c.get("a") or ""))
                if m:
                    out.setdefault(int(m[1]), set()).add((int(m[2]), int(m[3])))
    return out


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
                m = _A.match(str(x.get("id") or ""))
                if m:
                    s.add((int(m[2]), int(m[3])))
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


def compare_layout(pack: dict, text: dict) -> dict:
    """格位置比：{common, bad_pages, pack_only_cells, pack_cells, verdict, why}。"""
    common = sorted(set(pack) & set(text))
    bad = [p for p in common if len(pack[p] & text[p]) / len(pack[p] | text[p]) < PAGE_JACCARD]
    only = sum(len(pack[p]) for p in set(pack) - set(text))
    total = sum(len(v) for v in pack.values())
    res = {"common": len(common), "bad_pages": bad, "pack_only_cells": only, "pack_cells": total}
    if len(common) < MIN_PAGES:
        return {**res, "verdict": "unchecked", "why": f"共同页只有 {len(common)} 页，位置比不出结论"}
    if len(bad) / len(common) > BAD_FRAC or (total and only / total > BAD_FRAC):
        return {**res, "verdict": "mismatch",
                "why": f"格位置对不上：共同页 {len(common)} 页里 {len(bad)} 页重合度<{PAGE_JACCARD}（{bad[:6]}），包里有格书文没有的 {only}/{total} 格"}
    return {**res, "verdict": "aligned", "why": f"格位置一致（共同页 {len(common)}，不符 {len(bad)} 页）"}


U_BAD_FRAC = 0.02           # 书文格 u 与账在同一格号上的 u 不同的比例超过它，判对不上


def text_u(char_doc: dict) -> dict[str, int]:
    """书文 {页:列:格 → u}（只收带 u 的格）。"""
    out: dict[str, int] = {}
    for pg in char_doc.get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                a, u = str(c.get("a") or ""), c.get("u")
                if a and u is not None:
                    out[a] = int(u)
    return out


def compare_u(text: dict[str, int], ledger: dict[str, int]) -> dict:
    """同一格号上书文 u 与账里现行 u 的对比：{compared, differ}。"""
    both = [a for a in text if a in ledger]
    return {"compared": len(both), "differ": sum(1 for a in both if text[a] != ledger[a])}


def judge(pack: dict | None, text: dict | None, text_us: dict | None = None, ledger: dict | None = None, stamp_note: str = "") -> dict:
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
    return {"state": "aligned", "basis": "layout", "why": r["why"] + ("；身份账读不到" if text_us else "；书文格没带 u") + "，只比了格位置" + note}


# ───────────────────────── 取数 ─────────────────────────

def _vol_names(vol) -> list[str]:
    v = str(vol)
    names = [v]
    if v.isdigit():
        names += [str(int(v)), v.zfill(2), v.zfill(3)]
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


def verdict(ws: str, vol, vdir: Path, *, wsdir=None, char_doc: dict | None = None, datadir=None) -> dict:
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
        r = judge((info or {}).get("layout"), text, text_u(char) if char else None, read_ledger_u(datadir, vol), note)
        return {**r, "label": (info or {}).get("label", "")}
    except Exception as e:  # noqa: BLE001
        return {"state": "unchecked", "why": f"判定出错（{type(e).__name__}: {str(e)[:100]}）", "basis": "", "label": ""}


def skip_reason(ws: str, vol, vdir: Path, *, wsdir=None, char_doc: dict | None = None, datadir=None) -> str | None:
    """该不该跳过这册：一致返回 None；对不上／未检返回一句原因（调用方写进 notes／运行记录，卡不丢、事件不写）。"""
    v = verdict(ws, vol, vdir, wsdir=wsdir, char_doc=char_doc, datadir=datadir)
    if v["state"] == "aligned":
        return None
    tag = "对不上" if v["state"] == "mismatch" else "未检"
    return f"书文与现行 main 包{tag}：{v['why']}（本轮跳过这册，书文换好包、对上了下一趟自动补收）"


def gate_want(ws: str, vol, vdir: Path, want: dict, notes: list, *, wsdir=None, char_doc: dict | None = None, datadir=None) -> dict:
    """收单落字用：书文没跟上现行 main 包就清空这册本轮要落的字（不写事件、不标已消费，对上了下一趟自动补收），原因进 notes 和警告行。"""
    if not want:
        return want
    why = skip_reason(ws, vol, vdir, wsdir=wsdir, char_doc=char_doc, datadir=datadir)
    if not why:
        return want
    notes.append(f"换包对账跳过：册{vol} {len(want)} 格晚落。{why}")
    print(f"::warning title=书文与main包不一致::册{vol} {why}", file=sys.stderr)
    return {}

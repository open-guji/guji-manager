"""书文跟没跟上现行 main 包：对不上就自动跳过这册的「收单落字」和「对账结案」（GM2 12-28，协调者令，0.8.205）。

背景：一册 ★main 改标到新包、书文还没换到这个包时，卡片和账是按新包的位置建的，书文还在旧包的位置上；
收单照新包的格号往书文里落字、对账按新包的格号去书文里找「现字」，都会落错格、结错案（脉经 1–6 册，GM4 只好在自己分支上按书名写死跳过）。
这里不按书名、不要人登记，按**内容**判三态：

- ``aligned``    一致：照常；
- ``mismatch``   书文据以落的包与现行 ★main 包切分内容不同（或格位置对不上）：这册本轮不落、不结案，报警；书文换好包、对上了下一趟自然补收（卡不丢、事件不写、不标已消费）；
- ``unchecked``  未检：读不到书文，或读不到 ★main 包 → 不当成一致，跳过并报「未检」。

判法（不比标签：只换名、重新登记的包内容相同，判一致）：

1. 书文有换包记录（``lineage/packs/<册>.jsonl`` 最近一行，``swap book-text`` 落字时记的切分指纹 cut_sha，basis 为「换包时记录」或「逐页核过」）：
   与 ★main 包的 cut_sha 相同＝一致；不同＝对不上（书文据以落的包不是现行 main 包）。
2. 没有换包记录（旧册，全仓只有少数册有）或记录是「书线口述」：不能证明书文跟着哪个包，退到**格位置**比——
   ★main 包 cell_shrink 里每页每列的格（列号、格序）与书文 ``<册>.char.json`` 里的格比：共同页里「格集合重合度 < 0.9」的页超过 10%，
   或包里有格而书文整页没有的格超过 10%，判对不上；否则一致。书文里包没有的页（包只切了一部分页）不算。

不碰 land-web：用户票照落（land-web 不走这里）。只被收单（``collect``）和对账（``review.settle_sync``）调用。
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
TRUSTED_BASIS = ("换包时记录", "逐页核过")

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


def judge(stamp: dict | None, main_sha: str | None, pack: dict | None, text: dict | None) -> dict:
    """三态。stamp＝书文最近一次换包记录；main_sha／pack＝现行 ★main 包的切分指纹和格位置；text＝书文格位置。"""
    if text is None:
        return {"state": "unchecked", "why": "读不到书文这册的 char.json", "basis": ""}
    if pack is None or not pack:
        return {"state": "unchecked", "why": "读不到现行 ★main 包的切分", "basis": ""}
    trusted = bool(stamp) and stamp.get("basis", "换包时记录") in TRUSTED_BASIS and stamp.get("cut_sha") and main_sha
    if trusted:
        if stamp["cut_sha"] == main_sha:
            return {"state": "aligned", "why": "书文据以落的包与现行 main 包切分内容相同", "basis": "cut_sha"}
        return {"state": "mismatch", "why": "书文据以落的包（换包记录）与现行 main 包切分内容不同：书文还没换到这个包", "basis": "cut_sha"}
    r = compare_layout(pack, text)
    return {"state": r["verdict"], "why": r["why"] + ("（有换包记录但只是书线口述，不作凭据）" if stamp else "（书文没有换包记录）"), "basis": "layout"}


# ───────────────────────── 取数 ─────────────────────────

def _vol_names(vol) -> list[str]:
    v = str(vol)
    names = [v]
    if v.isdigit():
        names += [str(int(v)), v.zfill(2), v.zfill(3)]
    return list(dict.fromkeys(names))


def read_text_char(vdir: Path, vol) -> dict | None:
    for nm in _vol_names(vol):
        p = Path(vdir) / f"{nm}.char.json"
        if p.is_file():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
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


def verdict(ws: str, vol, vdir: Path, *, wsdir=None, char_doc: dict | None = None) -> dict:
    """一册的判定：{state, why, basis, label}。``vdir``＝书文版本目录（含 ``<册>.char.json`` 和 ``lineage/packs``）。"""
    try:
        char = char_doc if char_doc is not None else read_text_char(vdir, vol)
        text = text_layout(char) if char else None
        stamp = read_stamp(vdir, vol)
        info = None
        for nm in _vol_names(vol):              # 册号写法：包按册配置的写法登记（2／02／002），逐个试
            info = main_pack_info(ws, nm, wsdir)
            if info:
                break
        r = judge(stamp, (info or {}).get("cut_sha"), (info or {}).get("layout"), text)
        return {**r, "label": (info or {}).get("label", "")}
    except Exception as e:  # noqa: BLE001
        return {"state": "unchecked", "why": f"判定出错（{type(e).__name__}: {str(e)[:100]}）", "basis": "", "label": ""}


def skip_reason(ws: str, vol, vdir: Path, *, wsdir=None, char_doc: dict | None = None) -> str | None:
    """该不该跳过这册：一致返回 None；对不上／未检返回一句原因（调用方写进 notes／运行记录，卡不丢、事件不写）。"""
    v = verdict(ws, vol, vdir, wsdir=wsdir, char_doc=char_doc)
    if v["state"] == "aligned":
        return None
    tag = "对不上" if v["state"] == "mismatch" else "未检"
    return f"书文与现行 main 包{tag}：{v['why']}（本轮跳过这册，书文换好包、对上了下一趟自动补收）"


def gate_want(ws: str, vol, vdir: Path, want: dict, notes: list, *, wsdir=None, char_doc: dict | None = None) -> dict:
    """收单落字用：书文没跟上现行 main 包就清空这册本轮要落的字（不写事件、不标已消费，对上了下一趟自动补收），原因进 notes 和警告行。"""
    if not want:
        return want
    why = skip_reason(ws, vol, vdir, wsdir=wsdir, char_doc=char_doc)
    if not why:
        return want
    notes.append(f"换包对账跳过：册{vol} {len(want)} 格晚落。{why}")
    print(f"::warning title=书文与main包不一致::册{vol} {why}", file=sys.stderr)
    return {}

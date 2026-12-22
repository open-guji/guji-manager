"""核对「★ main 包」与「book-text 现行 cord」是否同一切分：``guji swap main-audit -w <工作区> --book-text <检出> --books 01-42``

12-20 SJ 事故：史記 30 册 11-30 标了新 main 包（重切第 2 页），但标 main 后钩子只对网站条目（guji land），
不碰 book-text（要 GUJI_AUTO_LAND_TEXT=1 且挂标点/实体层的册 land 不自动写），book-text 一直停在旧包的框，没人发现。
本命令逐页比对：book-text cord 每页 ``producers.cv.products_sha``（border_detect/row_segment/cell_shrink 三步的页产物 sha256）
与 ★ main 包里同页同步的文件 sha256。不一致的页＝book-text 框还是旧包的，要 ``guji swap book-text`` 换包。

只读：取包解到 ``--root``（缺省 ~/main-audit，已取过同标签的不重取），不写库、不写 book-text。
退出码：0 全一致；1 有册不一致或没有 ★ main 包。输出 TSV：``<工作区>/reports/_main_audit.tsv``。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

STEPS = ("border_detect", "row_segment", "cell_shrink")


def cord_path(book_text: Path, text_id: str, ch: str) -> Path | None:
    """book-text 里这册的 cord 文件（按册号数值认：30、030、30.x 都对上）。"""
    d = book_text / "Book" / text_id[-3] / text_id[-2] / text_id[-1] / text_id / "default"
    if not d.is_dir():
        return None
    want = int(re.sub(r"\D", "", ch) or -1)
    for p in sorted(d.glob("*.cord.json")):
        m = re.match(r"(\d+)", p.name)
        if m and int(m.group(1)) == want:
            return p
    return None


def compare_cord(cord: dict, pack_dir: Path) -> dict:
    """逐页比 cord 里记的页产物 sha 与包里同页文件。返回 {pages, no_sha, bad_pages, bad_cells, missing}。"""
    bad: dict[int, list[str]] = {}
    no_sha, missing = [], []
    cells = 0
    for pg in cord.get("pages") or []:
        n = int(pg.get("page") or 0)
        cv = (pg.get("producers") or {}).get("cv") or {}
        shas = cv.get("products_sha") or {}
        if not shas:
            no_sha.append(n)
            continue
        for s in STEPS:
            want = shas.get(s)
            if not want:
                continue
            f = pack_dir / s / f"p{n:04d}.json"
            if not f.exists():
                missing.append(n)
                bad.setdefault(n, []).append(f"{s}:包里没有该页")
                continue
            if hashlib.sha256(f.read_bytes()).hexdigest() != want:
                bad.setdefault(n, []).append(s)
        if n in bad:
            cells += len(pg.get("cells") or [])
    return {"pages": len(cord.get("pages") or []), "no_sha": no_sha, "bad_pages": sorted(bad),
            "bad_why": {k: v for k, v in sorted(bad.items())}, "bad_cells": cells}


def book_text_version(book_text: Path, text_id: str, ch: str) -> str:
    """这册在 book-text 现行的文本版本（index.json 的 chapters[].text_version，缺省取全书的）；读不到返回 ''。"""
    p = book_text / "Book" / text_id[-3] / text_id[-2] / text_id[-1] / text_id / "default" / "index.json"
    try:
        idx = json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return ""
    want = int(re.sub(r"\D", "", ch) or -1)
    for c in idx.get("chapters") or []:
        m = re.match(r"(\d+)", str(c.get("file", "")))
        if m and int(m.group(1)) == want and c.get("text_version"):
            return str(c["text_version"])
    return str(idx.get("text_version") or "")


def sync_text(vol: str, ws: str, text_id: str, book_text: Path, label: str, env: dict, *, guji: list[str], ident, push: bool = True) -> dict:
    """★ main 包已取到本机、book-text 的 cord 与它不是同一切分时：出导出（guji land --text，只读不写库）→ ``swap book-text --push``。
    只自动做 0.x 册（1.x 改已发布文本要人点头，只报）。返回 {status, why}：synced／skipped-1x／blocked／ok（本来就一致）。
    永远不抛。标 main 后钩子（online_lists.follow_main）与 ``swap main-audit --fix-text`` 共用；
    ``guji``（命令前缀）与 ``ident``（册名→(书 id, 章号)）由调用方传入，免得本模块反向 import online_lists 成环。"""
    held = os.environ.get("GUJI_SWAP_HOLD", "*").replace(" ", "").split(",")
    if "*" in held or f"{text_id}:{vol}" in held or f"{text_id}:*" in held:
        # 暂缓名单（书ID:册 或 书ID:*＝整书，逗号分隔）；12-22 全部书暂缓（CV0：包里 tie_gap 换错字、夹注重切 □ 填字；对账把待审单画格「一」当多余格删、新增复制邻字的格；修好带回归用例、先干跑再恢复）；
        # 恢复：GUJI_SWAP_HOLD 设成具体书（如 99k3i35yww:1）或空串
        # （书ID:册，逗号分隔）：书线说先别换（全唐文 040 等 QTW 补跑判字步，旧人裁「臯」压着新格，12-22；
        # 脉经 1 等 CV0 总方案，repin1221 作废、现行 cover8；以后若换要避开 13/18/54 页：已出版文本是 12-04 钉后的切法，MJ 12-22）
        return {"status": "blocked", "why": "暂缓换包（GUJI_SWAP_HOLD）"}
    try:
        bid, ch = ident(vol, ws)
        cp = cord_path(book_text, text_id, ch or vol)
        if not cp:
            return {"status": "blocked", "why": "book-text 无此册 cord"}
        from ..snap.importer import products_root_for
        root = products_root_for(Path(ws))
        have = None
        try:
            have = json.loads((root / vol / ".pack.json").read_text(encoding="utf-8")).get("label")
        except (OSError, ValueError):
            pass
        if have != label:      # 本机没有这个标签的整包（main-audit 只取了三步）：取整包
            subprocess.run([*guji, "products", "pack", "fetch", vol, "--label", label, "-w", ws, "--force"], env=env, capture_output=True)
        if not (root / vol).is_dir():
            return {"status": "blocked", "why": "取不到 main 包（products/<册>）"}
        cmp = compare_cord(json.loads(cp.read_text(encoding="utf-8")), root / vol)
        if not cmp["bad_pages"]:
            return {"status": "ok", "why": ""}
        gap = f"{len(cmp['bad_pages'])} 页 {cmp['bad_cells']} 格（页 {','.join(map(str, cmp['bad_pages'][:12]))}）"
        ver = book_text_version(book_text, text_id, ch or vol)
        if ver and ver.split(".")[0] not in ("0", ""):
            return {"status": "skipped-1x", "why": f"册已 {ver}，换包要人点头（1.x）；book-text 落后 main {label}：{gap}"}
        r = subprocess.run([*guji, "land", vol, "-w", ws, "--text-id", text_id, "--book-text", str(book_text), "--text", "--no-pull",
                            "--no-audit-alt", "--no-audit-cands"], env=env, capture_output=True, text=True)
        exp = Path(ws) / "reports" / vol / "_land" / "export"
        if not (exp / f"{ch}.char.json").exists():
            return {"status": "blocked", "why": f"land --text 没出导出（退出码 {r.returncode}）：{(r.stdout + r.stderr).strip()[-700:]}"}
        cmd = [*guji, "swap", "book-text", "--books", vol, "-w", ws, "--book-text", str(book_text), "--text-id", text_id,
               "--export", str(exp), "--provenance", os.environ.get("GUJI_PROVENANCE") or "GUJI-637", "--note", f"{vol} 换到 main 包 {label}（自动对账）"]
        if push:
            cmd.append("--push")
        r = subprocess.run(cmd, env=env, capture_output=True, text=True)
        line = next((ln for ln in (r.stderr or "").splitlines() if ln.startswith(f"{vol}\t")), "")
        st = line.split("\t")[1] if "\t" in line else ""
        if r.returncode == 0 and st in ("pushed", "committed", "pr-opened", "pr-needed"):
            return {"status": "synced", "why": f"{st}；{gap}"}
        return {"status": "blocked", "why": f"swap book-text {st or '退出码 ' + str(r.returncode)}：{line.split(chr(9), 2)[-1][:200]}；{gap}"}
    except Exception as e:  # noqa: BLE001
        return {"status": "blocked", "why": f"对账换包异常：{e}"}

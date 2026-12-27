"""书文是否跟着 ★main 包（GM2 12-25）：比「book-text 换包时记下的包切分指纹」与「★main 包现在的切分指纹」。

书文每次换包落字（``swap book-text``）会在 ``<版本目录>/lineage/packs/<册>.jsonl`` 追加 {cut_sha, pages, cv, at}（公开仓，不写标签）。
本命令取 ★main 包的 cell_shrink 算同一指纹，三态：
  一致    最近一次换包的包与 ★main 切分文件逐页相同；
  不一致  书文据以落的包与 ★main 不同（忘了标 main，或真有差别：另看 ★ 包和书文哪个新）；
  口述一致（未核） 指纹一致但记录来自书线口述，不算一致；
  不知道  这册没有换包记录（旧册、或换包早于 12-25），**不报一致也不报不一致**。
例外（有意不标 main 的）写在 ``tools/dianjiao/main_audit_例外.tsv``（书、ws、册、原因），单列。
取代 ``guji swap main-audit`` 按 cord 页产物 sha 的比法（口径对不上，结论不可信）。
``python3 -m guji_manager.ops.main_vs_booktext --ws <ws> --text-id <书id> --book-text <仓> --vols 14,30``
"""
from __future__ import annotations

import argparse
import csv
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

EXC = Path(__file__).resolve().parent.parent.parent / "tools" / "dianjiao" / "main_audit_例外.tsv"


def exceptions(ws: str) -> dict[str, str]:
    """有意不标 main 的册 → 原因。读例外登记表（guji_manager.exceptions_reg）里 机制=main_audit（或旧四列行）的行。"""
    out: dict[str, str] = {}
    try:
        for r in csv.DictReader(open(EXC, encoding="utf-8"), delimiter="\t"):
            if r.get("机制") not in (None, "", "main_audit") or r.get("ws") != ws:
                continue
            for v in str(r.get("册", "")).split(","):
                try:
                    out[str(int(v))] = r.get("原因", "")
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def version_dir(book_text: Path, text_id: str) -> Path:
    return Path(book_text) / "Book" / text_id[-3] / text_id[-2] / text_id[-1] / text_id / "default"


def judge(stamp: dict | None, main_sha: str | None) -> str:
    if stamp is None:
        return "不知道"
    if main_sha is None:
        return "不知道"
    if stamp.get("cut_sha") != main_sha:
        return "不一致"
    # 只有换包时自己记的、或书线逐页核过的才算一致；书线口述的只说「口述一致」（证明不了书文真跟着这个包）
    return "一致" if stamp.get("basis", "换包时记录") in ("换包时记录", "逐页核过") else "口述一致（未核）"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ws", required=True)
    ap.add_argument("--text-id", required=True)
    ap.add_argument("--book-text", required=True)
    ap.add_argument("--vols", required=True)
    ap.add_argument("--wsdir", help="含 .central.json 的工作区目录（缺省 /tmp/ws-scan/<ws>）")
    a = ap.parse_args(argv)
    import os
    from ..datastore import packs as P
    from ..datastore.d1conn import query_source
    from ..swap.finish import pack_cut_sha, read_pack_stamp
    wsdir = a.wsdir or f"/tmp/ws-scan/{a.ws}"
    os.environ["GUJI_WORKSPACE"] = wsdir
    exc = exceptions(a.ws)
    rows = []
    for v in a.vols.split(","):
        vol = v.strip()
        stamp = None
        for nm in dict.fromkeys([vol, str(int(vol)), vol.zfill(2), vol.zfill(3)]):      # 册号写法：2／02／002
            stamp = read_pack_stamp(version_dir(Path(a.book_text), a.text_id), nm)
            if stamp:
                break
        lab = None
        with query_source("GM2/main_vs_booktext"):
            lab = P.main_label(vol, ws=a.ws)
        sha = None
        if lab and stamp:
            root = Path(tempfile.mkdtemp(prefix="mvb_"))
            try:
                subprocess.run(["guji", "products", "pack", "fetch", vol, "--label", lab, "--root", str(root), "-w", wsdir, "--steps", "cell_shrink"],
                               capture_output=True, text=True)
                r = pack_cut_sha(root / vol)
                sha = r[0] if r else None
            finally:
                shutil.rmtree(root, ignore_errors=True)
        st = judge(stamp, sha)
        note = ""
        if str(int(vol)) in exc:
            note = "例外：" + exc[str(int(vol))]
        rows.append((vol, lab or "无★main", st, note))
        print("\t".join(rows[-1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

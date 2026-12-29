"""对一份产物包副本做「没依据的 AI 字」处理（与 v0.1 首发同一函数 ``v01.blank_unbacked_ai``，GM2 12-25）。

换包用：要换的新包里，字就是无 basis_class 的 AI 事件的格，包里是已放行、没有待审卡。先对包副本跑本命令，
这些格在包里变成 admit=False／pending_reason=ai_unbacked，再推成新包标签、走常规待审单发布，才会有待审卡；
换包本身（``swap book-text``）另有保险：书文 □ 不会被这类字填上，只单列 ai_unbacked_volNN.tsv。

  python -m guji_manager.launch.blank_unbacked_cli --products <包副本根（含 <册>/char_decide）> --book 14 --text-id 988g44mdch --out <目录>

缺省只试算（复制不改原包）；``--write`` 才改 --products 里的 char_decide。读不到中心库就退出（不当作没有）。"""
from __future__ import annotations

import argparse
import shutil
import tempfile
from pathlib import Path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--products", required=True)
    ap.add_argument("--book", required=True)
    ap.add_argument("--text-id", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--workspace", default=None, help="工作区（定账的位置；账要先对这份包入过：guji uid sync <册> --local --no-push，否则报 UidMissing）")
    a = ap.parse_args(argv)
    if a.workspace:
        import os
        os.environ["GUJI_WORKSPACE"] = str(Path(a.workspace).expanduser().resolve())
    from .v01 import blank_unbacked_ai
    prod = Path(a.products)
    work = prod
    if not a.write:
        work = Path(tempfile.mkdtemp(prefix="ubai_")) / "p"
        (work / a.book).mkdir(parents=True)
        from ..products_io import DECIDE_STEPS
        for _s in DECIDE_STEPS:                 # 新旧目录名都带（并存时各拷各的）
            if (prod / a.book / _s).is_dir():
                shutil.copytree(prod / a.book / _s, work / a.book / _s)
    from ..datastore.d1conn import query_source
    with query_source("GM2/blank_unbacked_cli"):
        r = blank_unbacked_ai(work, a.book, a.text_id, Path(a.out))
    print(f"AI 事件 {r['ai_cells']} 格；包里放行且无依据 {r['blanked']} 格{'（已改包）' if a.write else '（试算，未改包）'}；补过依据照放 {r['backed_kept']}；清单 {a.out}/blank_unbacked_ai.tsv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

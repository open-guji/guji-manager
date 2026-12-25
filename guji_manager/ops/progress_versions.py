"""给看板 progress_volume 补写 cv_version／text_version（GM2，12-22；契约第 7 项，CV0「数据驱动报告」P1）。

口径（待 CV0 确认 text_version 取 main 还是 dev，缺省按下面写）：
- ``cv_version``：这册 ★main 包的 manifest.cv_version（出这个包的 cv 正式版，如 0.12.1）。没有 main 指针／manifest 没有版本 → 留空，列进清单，不推算。
  包里各步版本不一致（manifest.versions 里还有别的 cv 版本）时，仍写 manifest.cv_version，``extra.ver_src.cv_mixed`` 记下。
- ``text_version``：book-text **main** 分支 index.json 里这册（chapters[].file＝册号）的 text_version＝已出版的文本版本；
  main 上没有这册 → 留空，dev 的值只记进 ``extra.ver_src.text_dev``，不进列。
- 只写已有的列（cv_version、text_version、extra）；已有非空值不覆盖（--overwrite 才覆盖）。写前备份旧值到 --backup，--rollback 按备份还原。

  python -m guji_manager.ops.progress_versions --book 988g89tszv --ws 988g89tszv --book-text <book-text 检出> [--out x.tsv]       # 干跑
  python -m guji_manager.ops.progress_versions ... --write --backup b.json                                                          # 写
  python -m guji_manager.ops.progress_versions --rollback b.json                                                                    # 还原
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path


def text_versions(book_text: str, book_id: str, ref: str) -> dict[str, str] | None:
    """book-text 某分支（origin/main、origin/dev）index.json 里 {册号(file): text_version}；没有这个文件 → None。"""
    p = f"Book/{book_id[-3]}/{book_id[-2]}/{book_id[-1]}/{book_id}/default/index.json"
    r = subprocess.run(["git", "-C", book_text, "show", f"{ref}:{p}"], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    try:
        d = json.loads(r.stdout)
    except ValueError:
        return None
    return {str(c.get("file")): str(c["text_version"]) for c in d.get("chapters", []) if c.get("file") and c.get("text_version")}


def cv_of_main(ws: str, cvname: str) -> tuple[str | None, dict]:
    """(manifest.cv_version, 说明)：这册 ★main 包。"""
    from .._cv import connect as _c  # noqa: F401  （保证 cv 可用）
    from ..datastore import packs
    try:
        ptr = packs.main_pointer(cvname, ws=ws)
    except Exception as e:  # noqa: BLE001
        return None, {"why": f"读 main 指针失败 {type(e).__name__}"}
    if not ptr:
        return None, {"why": "没标过 main"}
    try:
        man = packs.pack_manifest(cvname, ptr[1], ws=ws)
    except Exception as e:  # noqa: BLE001
        return None, {"label": ptr[1], "why": f"读包 manifest 失败 {type(e).__name__}"}
    v = man.get("cv_version")
    vs = man.get("versions") or {}
    mixed = sorted({str(x) for k, x in vs.items() if k.endswith("cv") or k == "cv"} - {str(v)}) if isinstance(vs, dict) else []
    if not v or not str(v).replace(".", "").isdigit():
        return None, {"label": ptr[1], "why": f"manifest.cv_version 空或非正式版（{v!r}）"}
    return str(v), {"label": ptr[1], "mixed": mixed}


def plan(book_id: str, ws: str, book_text: str, *, overwrite: bool = False) -> list[dict]:
    from ..datastore import d1conn
    from ..progress_sync import _cv_name, _ws_books
    books = _ws_books(ws)
    main_tv = text_versions(book_text, book_id, "origin/main")
    dev_tv = text_versions(book_text, book_id, "origin/dev")
    cur = d1conn.connect("main").cursor()
    cur.execute("SELECT vol, cv_version, text_version, extra FROM progress_volume WHERE book_id = ?", [book_id])
    rows = []
    for vol, cvv, tv, extra in sorted(cur.fetchall(), key=lambda r: (len(str(r[0])), str(r[0]))):
        cvname = _cv_name(str(vol), books)
        new_cv, info = cv_of_main(ws, cvname)
        new_tv = (main_tv or {}).get(str(vol))
        dev = (dev_tv or {}).get(str(vol))
        why = []
        if new_cv is None:
            why.append(f"cv_version 留空：{info.get('why')}")
        if new_tv is None:
            why.append("text_version 留空：book-text main 上没有这册" if dev else "text_version 留空：book-text main／dev 都没有这册")
        rows.append({"book": book_id, "vol": str(vol), "cv_name": cvname, "cv_now": cvv or "", "cv_new": new_cv or "",
                     "pack": info.get("label", ""), "cv_mixed": ",".join(info.get("mixed") or []),
                     "tv_now": tv or "", "tv_new": new_tv or "", "tv_dev": dev or "",
                     "write_cv": bool(new_cv and (overwrite or not cvv) and new_cv != cvv),
                     "write_tv": bool(new_tv and (overwrite or not tv) and new_tv != tv), "why": "；".join(why)})
    return rows


def write(rows: list[dict], backup: str) -> None:
    from ..datastore import d1conn
    from .._cv import connect
    todo = [r for r in rows if r["write_cv"] or r["write_tv"]]
    cur = d1conn.connect("main").cursor()
    bk = []
    for r in todo:
        cur.execute("SELECT cv_version, text_version, extra FROM progress_volume WHERE book_id = ? AND vol = ?", [r["book"], r["vol"]])
        o = cur.fetchone()
        bk.append({"book": r["book"], "vol": r["vol"], "cv_version": o[0], "text_version": o[1], "extra": o[2]})
    Path(backup).write_text(json.dumps(bk, ensure_ascii=False, indent=1), encoding="utf-8")
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with connect() as conn:
        for r in todo:
            f: dict = {"extra": {"ver_src": {"cv_pack": r["pack"], "cv_mixed": r["cv_mixed"] or None, "text_dev": r["tv_dev"] or None, "at": now}}}
            if r["write_cv"]:
                f["cv_version"] = r["cv_new"]
            if r["write_tv"]:
                f["text_version"] = r["tv_new"]
            conn.execute("SELECT progress.put_volume(%s, %s, %s::jsonb, %s)", (r["book"], r["vol"], json.dumps(f, ensure_ascii=False), "progress-versions"))
    print(f"写 {len(todo)} 册；备份 {backup}")


def rollback(backup: str) -> None:
    from .._cv import connect
    bk = json.loads(Path(backup).read_text(encoding="utf-8"))
    with connect() as conn:
        for o in bk:
            conn.execute("UPDATE progress_volume SET cv_version = %s, text_version = %s, extra = %s WHERE book_id = %s AND vol = %s",
                         (o["cv_version"], o["text_version"], json.dumps(o["extra"], ensure_ascii=False) if o["extra"] is not None else None, o["book"], o["vol"]))
    print(f"还原 {len(bk)} 册")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--book"); ap.add_argument("--ws"); ap.add_argument("--book-text")
    ap.add_argument("--out"); ap.add_argument("--write", action="store_true"); ap.add_argument("--backup")
    ap.add_argument("--overwrite", action="store_true"); ap.add_argument("--rollback")
    ap.add_argument("--cv-only", action="store_true", help="只写 cv_version（text_version 列不动；text_dev 仍不写）")
    a = ap.parse_args(argv)
    if a.rollback:
        rollback(a.rollback)
        return 0
    if not (a.book and a.ws and a.book_text):
        sys.exit("要 --book --ws --book-text")
    rows = plan(a.book, a.ws, a.book_text, overwrite=a.overwrite)
    if a.cv_only:
        for r in rows:
            r["write_tv"] = False
            r["tv_dev"] = ""      # 不写 text_dev 记号
    cols = ["book", "vol", "cv_name", "cv_now", "cv_new", "pack", "cv_mixed", "tv_now", "tv_new", "tv_dev", "write_cv", "write_tv", "why"]
    text = "\t".join(cols) + "\n" + "\n".join("\t".join(str(r[c]) for c in cols) for r in rows) + "\n"
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(f"{a.book}：{len(rows)} 册；写 cv_version {sum(r['write_cv'] for r in rows)}、写 text_version {sum(r['write_tv'] for r in rows)}；"
          f"cv_version 留空 {sum(1 for r in rows if not r['cv_new'])}、text_version 留空 {sum(1 for r in rows if not r['tv_new'])}")
    if a.write:
        if not a.backup:
            sys.exit("--write 要 --backup 文件")
        write(rows, a.backup)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""识字（第三步）每册生产遥测 → 中心库 `progress_metric`（CV3，2026-12-21；键表真源 cv `doc/3-识字/数据定义.md`）。

    python -m guji_manager.eval.read_progress <产物根>/<册> --book <书 id> --vol <册> [--pages 1,2] [--write]

平时不用手跑：标 main 后由钩子 ``on_promote`` 自动写（2027-01-01）。
缺省只打印要写的行；`--write` 才写中心库（`_cv.connect`，要 GUJI_DATA_TOKEN 类令牌）。
数由 cv `eval/read_stats.read_stats`（纯函数，读已有产物，不重跑任何步）算，这里只补 label、登记 section、写库。
section＝`read_3a`、`read_3b`、`read_3c`、`read_3d`、`read_3e`、`read_final`、`read_lib`（write 时全部登记进 progress.section，owner＝cv3）；writer＝`cv3`；每册每键一行，重写覆盖。
比率是 0–1 小数（bench 结果里多是百分数，别混）。**只是看板与 SCADA 取数用，不影响产物与文本。**
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

WHO = "cv3"
SECTIONS = {
    "read_3a": ("识字 3a 字形库匹配", 110), "read_3b": ("识字 3b 形近字组", 120), "read_3c": ("识字 3c 按图候选", 130),
    "read_3d": ("识字 3d 其他特征", 140), "read_3e": ("识字 3e 看图大模型", 150),
    "read_final": ("识字 收尾", 190), "read_lib": ("识字 字形库", 200),
}
LABELS = {
    "cells": "格数", "same_rate": "same 占比", "unsure_rate": "unsure 占比", "diff_rate": "diff 占比",
    "ref_disagree_rate": "same 与参校字不符率", "trigger_rate": "触发格占比", "ran_rate": "跑了的格占比",
    "empty_rate": "跑了但候选为空占比", "cands_n_mean": "平均候选数", "has_p_rate": "带校准 p 的格占比",
    "top1_disagree_rate": "放行格库首位与定字不符率", "strong_conflict": "库很有把握却与定字不符的格数",
    "vote_exemplars": "当过库首位的刻例数", "vote_suspect": "疑似标错的刻例数", "borrow_behind": "借的共享库不是最新版",
}


def _key(k: str) -> str:
    """progress_metric 的键只许 `[a-z][a-z0-9_.-]{0,63}`：冒号、@ 换成连字符，截 64。"""
    return re.sub(r"[^a-z0-9_.-]", "-", k.lower())[:64]


def _label(k: str) -> str:
    base, _, rest = k.partition(".")
    if base in ("trigger_rate", "bright", "bright_admitted", "p_src") and rest:
        return {"trigger_rate": "触发格占比", "bright": "亮格占比", "bright_admitted": "放行格亮格占比", "p_src": "p 来源占比"}[base] + "·" + rest
    return LABELS.get(k, k)


def rows(stats: dict, book: str, vol: str) -> list[tuple]:
    """`stats`＝cv `read_stats()` 的结果 `{(section, key): Stat}` → 写库行
    `(book, vol, section, key, label, value, unit, value_text, detail, sort)`。"""
    out = []
    for i, ((sec, key), st) in enumerate(sorted(stats.items())):
        if st.value is None and not st.text:        # 没量到（分母为 0、缺产物）：不写空行，库里就是「没量过」
            continue
        out.append((book, vol, sec, _key(key), _label(key), st.value, st.unit, st.text or None, st.detail, SECTIONS.get(sec, ("", 100))[1] + i % 10))
    return out


def write(rs: list[tuple]) -> int:
    from .._cv import connect
    with connect() as conn, conn.transaction():          # 攒成一批写：一册近 200 行，逐行写要一分半
        for sec, (title, sort) in SECTIONS.items():
            conn.execute("INSERT INTO progress.section (section, title, owner, description, sort) VALUES (%s, %s, %s, %s, %s) "
                         "ON CONFLICT (section) DO UPDATE SET title = excluded.title",
                         (sec, title, WHO, "识字每册生产遥测（cv read_stats）", sort))
        for book, vol, sec, key, label, value, unit, text, detail, sort in rs:
            conn.execute("SELECT progress.put_metric(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)",
                         (book, vol, sec, key, label, value, unit, WHO, text,
                          json.dumps(detail, ensure_ascii=False) if detail else None, sort))
    return len(rs)


#: read_stats 要读的步（参校字给 3a 算「same 与参校不符率」）
STEPS = ["glyph_match", "align_ref", "glyph_near", "glyph_candidate", "cell_traits", "glyph_vis", "glyph_analyzer", "char_index", "cell_shrink",
         "char_decide"]          # char_decide：定字（刻例投票、强冲突）与备选切法列


#: 共享刻例库改过名的族：旧族 → 新族（同一套字形，看作同一条版本线；见 `ops/group_config.py` 文首）
LIB_FAMILY_RENAMED = {"glyphlib-wyg": "glyphlib-wenyuange"}


def _lib_version(name: str) -> tuple[str, int] | None:
    m = re.fullmatch(r"(glyphlib-.+)-v(\d+)", name or "")
    return (LIB_FAMILY_RENAMED.get(m[1], m[1]), int(m[2])) if m else None


def borrow_behind(borrowed: list[str], all_ws: list[str]) -> list[tuple[str, str]]:
    """借的共享刻例库里有更新版的：[(在借的, 最新的)]。换借库会让这册从 3a 起过期，所以只报数，等这册重跑时一并换。"""
    newest: dict[str, tuple[int, str]] = {}
    for w in all_ws:
        v = _lib_version(w)
        if v:
            newest[v[0]] = max(newest.get(v[0], (0, "")), (v[1], w))
    out = []
    for b in borrowed:
        v = _lib_version(b)
        if v and newest.get(v[0], (0, ""))[0] > v[1]:
            out.append((b, newest[v[0]][1]))
    return out


def _borrow_rows(bid: str, vol: str) -> list[tuple]:
    import yaml
    from .._cv import connect
    with connect() as conn:
        raw = conn.execute("SELECT raw FROM workspaces WHERE ws = %s", (bid,)).fetchone()
        libs = [r[0] for r in conn.execute("SELECT ws FROM workspaces WHERE ws LIKE 'glyphlib-%%'").fetchall()]
    conf = (yaml.safe_load(raw[0] or "") or {}) if raw else {}
    names = [x.get("from") if isinstance(x, dict) else str(x) for x in (conf.get("glyph_lib") or {}).get("borrow") or []]
    bad = borrow_behind([n for n in names if n], libs)
    return [(bid, vol, "read_lib", "borrow_behind", _label("borrow_behind"), len(bad), "count",
             "、".join(f"{a} → {b}" for a, b in bad) or None, None, SECTIONS["read_lib"][1] + 9)]


def from_pack(book: str, label: str, ws: str | None, *, do_write: bool = True) -> list[tuple]:
    """取这份包（只解识字几步到临时目录）→ 算遥测 →（缺省）写中心库。返回写的行。"""
    import tempfile
    from .._cv import eval_read_stats
    from ..datastore.packs import fetch_products
    from ..online_lists import ident
    bid, vol = ident(book, ws)
    if not bid or not vol:
        raise ValueError(f"认不出 {book} 的书 id／册号")
    with tempfile.TemporaryDirectory(prefix="guji-read-progress-") as td:
        fetch_products(book, Path(td), label, steps=STEPS)
        rs = rows(eval_read_stats.read_stats(Path(td) / book), bid, str(vol))
    try:
        rs += _borrow_rows(bid, str(vol))
    except Exception as e:  # noqa: BLE001 —— 附带的一项，查不到不挡其余
        import sys
        print(f"（借库版本没查成：{type(e).__name__}: {e}）", file=sys.stderr)
    if do_write and rs:
        write(rs)
    return rs


def on_promote(book: str, label: str, ws: str | None = None) -> None:
    """标 main 后把这册的识字遥测写进 progress_metric（入口点组 ``guji.post_promote``；2026-12-21 起只能手跑，到 2027-01-01 只写过
    一次 25 行）。只给看板与 SCADA 用：出什么错都只提示，不挡标 main。``GUJI_READ_PROGRESS=0`` 关。"""
    import os
    import sys
    if os.environ.get("GUJI_READ_PROGRESS", "1") == "0":
        return
    try:
        n = len(from_pack(book, label, ws))
        print(f"识字遥测：{book} 写了 {n} 个数", file=sys.stderr)
    except (Exception, SystemExit) as e:  # noqa: BLE001
        print(f"⚠ 识字遥测没写（{book} {label}；标 main 不受影响）：{type(e).__name__}: {e}", file=sys.stderr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("vol_dir", type=Path, help="<产物根>/<册>")
    ap.add_argument("--book", required=True)
    ap.add_argument("--vol", required=True)
    ap.add_argument("--pages", help="只算这些页，逗号分隔（冒烟）")
    ap.add_argument("--write", action="store_true", help="真写中心库（缺省只打印）")
    a = ap.parse_args(argv)
    from .._cv import eval_read_stats
    read_stats = eval_read_stats.read_stats
    pages = [int(x) for x in a.pages.split(",")] if a.pages else None
    rs = rows(read_stats(a.vol_dir, pages), a.book, a.vol)
    if not a.write:
        for r in rs:
            print("\t".join("" if x is None else str(x) for x in r[2:8]))
        print(f"共 {len(rs)} 行（只打印；加 --write 才写库）")
        return 0
    print("写", write(rs), "行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

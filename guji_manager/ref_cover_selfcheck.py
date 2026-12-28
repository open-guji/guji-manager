"""参校覆盖登记自检（GM4 12-28 建议）：登记绑到空包或旧包要能被发现。
每册有 has_ref 页的，要求：① packs[册].label 是该册现行 main 标签（或同册别名的现行标签）；② 该标签的包里 align_ref 覆盖每个 has_ref 页，且这些页上对位字数非零。
② 直接按页和字数判，不看文件数（旧包切分步骤文件也不少，文件数看不出「没有识别结果」，12-28 全唐文 01–05 旧包就是这样：193 页切分文件齐、align_ref／seed_admit 为 0）。
纯函数 `problems()` 可离线测；`run()` 取真包（只取 align_ref，整包下载），给夜跑或手工用。"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path


FETCH_FAILED = "取包失败"      # counts_of 的返回值：下载／解包出错（与「包里真没有 align_ref」分开说）


def _pages(rgs, vol):
    out = set()
    for r in rgs:
        if r["vol"] == vol:
            a, b = r["pages"]
            out.update(range(a, b + 1))
    return out


def problems(entry: dict, current_labels, counts_of) -> list[str]:
    """entry＝登记里一本书；current_labels(vol)→该册现行标签列表；counts_of(vol)→{页: 对位字数}｜None（取不到包）。返回问题清单，空＝通过。"""
    out = []
    for vol, pk in sorted((entry.get("packs") or {}).items()):
        want = _pages(entry.get("has_ref") or [], vol) - _pages(entry.get("no_ref") or [], vol)
        if not want:
            continue
        if pk.get("label") not in (current_labels(vol) or []):
            out.append(f"{vol} 册：登记标签 {pk.get('label')} 不是现行 main 标签")
            continue
        counts = counts_of(vol)
        if counts == FETCH_FAILED:
            out.append(f"{vol} 册：取包失败，登记的 {len(want)} 个有参校页没验（不是包里缺识别结果）")
            continue
        if counts is None:
            out.append(f"{vol} 册：包里没有 align_ref，登记的 {len(want)} 个有参校页验不了")
            continue
        empty = sorted(p for p in want if not counts.get(p))
        if empty:
            out.append(f"{vol} 册：登记有参校的页里 {len(empty)} 页在包里没有对位字（页 {empty[:5]}…）")
    return out


def run(reg_path: Path | None = None, books: list[str] | None = None, reg: dict | None = None) -> dict[str, list[str]]:
    """`reg`：给了就核这份内存里的登记（写登记前用），否则读文件。"""
    import os
    from . import collect as C
    from .datastore import packs as PK
    from .ref_cover import counts_from_products
    if reg is None:
        reg = json.loads((reg_path or Path(C.__file__).parent / "config" / "ref_coverage.json").read_text(encoding="utf-8"))["books"]
    res = {}
    for ws, e in reg.items():
        if books and ws not in books:
            continue
        os.environ["GUJI_WORKSPACE"] = f"/tmp/ws_{ws}"
        cache: dict[str, dict | None] = {}

        def counts_of(vol, ws=ws):
            if vol not in cache:
                root = Path(tempfile.mkdtemp(prefix="refself_"))
                pk = e["packs"][vol]
                names = [v for v in dict.fromkeys((vol, vol.zfill(2), vol.zfill(3))) if PK.main_label(v, ws=ws) == pk["label"]]
                try:
                    PK.fetch_products(names[0], root, label=pk["label"], force=True, steps=["align_ref"])
                    cache[vol] = counts_from_products(root, names[0])
                except Exception:
                    cache[vol] = FETCH_FAILED
                finally:
                    shutil.rmtree(root, ignore_errors=True)      # 逐册取、用完即删（Ops 夜跑 3G 内存／盘上限）；只留各页字数，不留包
            return cache[vol]
        res[ws] = problems(e, lambda v, ws=ws: C.pack_labels_of(ws, v), counts_of)
    return res


if __name__ == "__main__":
    import sys
    r = run(books=sys.argv[1:] or None)
    for ws, ps in r.items():
        print(ws, "通过" if not ps else f"{len(ps)} 个问题")
        for p in ps[:20]:
            print("  ", p)
    sys.exit(1 if any(r.values()) else 0)

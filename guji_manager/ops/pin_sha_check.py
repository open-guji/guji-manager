"""钉版字形库的借库刻例图，对中心库现行 patch_sha 复核（12-25 稾刻例：g14 拍的是修图之前的快照，修后不再变）。

只读：``python3 -m guji_manager.ops.pin_sha_check <工作区> [--pin N|--all] [--root 借库名]`` 按书报「钉版清单里借库刻例图
sha ≠ 中心库现行 patch_sha」几条、中心库已没有几条。出新号（``glyph_snapshot.snapshot``）也调 ``central_diff``：
借库刻例图与中心库不一致就拒出，给 ``gate_waive`` 理由才放行。刻例图在清单里是 ``patches/<实例号 : 换 _>.png``。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..textid import WS_ALIAS


def lender_of(root: str, prefix: str) -> str:
    """清单条目 root（``borrow:名`` 或 ``borrow:名@g14``）→ 中心库工作区名（旧名折成新名）。"""
    name = root[len(prefix):].split("@", 1)[0]
    return WS_ALIAS.get(name, name)


def central_patch_shas(src, ws: str) -> dict[str, str | None]:
    """中心库工作区 ws 的 {patches/<安全实例号>.png: 现行 patch_sha}（只读一次）。"""
    from ..datastore.materialize import _rows, _safe
    out: dict[str, str | None] = {}
    for r in _rows(src, "glyph_instances", ws, ("instance_id", "patch_sha")):
        out[f"patches/{_safe(r['instance_id'])}.png"] = r.get("patch_sha")
    return out


def central_diff(items: list[dict], src, *, prefix: str, roots: set[str] | None = None) -> dict[str, dict]:
    """清单条目里借库的刻例图对中心库现行 patch_sha：{借库名: {n, diff:[(path, 清单sha, 中心库sha|None)]}}。"""
    by: dict[str, list[dict]] = {}
    for it in items:
        root = it.get("root", "")
        if not root.startswith(prefix) or it.get("type") != "png" or not it["path"].startswith("patches/"):
            continue
        if roots and root[len(prefix):].split("@", 1)[0] not in roots:
            continue
        by.setdefault(root, []).append(it)
    out: dict[str, dict] = {}
    cache: dict[str, dict] = {}
    for root, its in by.items():
        ws = lender_of(root, prefix)
        if ws not in cache:
            cache[ws] = central_patch_shas(src, ws)
        cur = cache[ws]
        diff = [(it["path"], it["sha256"], cur.get(it["path"])) for it in its
                if cur.get(it["path"]) != it["sha256"]]
        out[root[len(prefix):]] = {"ws": ws, "n": len(its), "diff": diff,
                                   "gone": sum(1 for d in diff if d[2] is None)}
    return out


def refuse_text(res: dict[str, dict], what: str) -> str:
    bad = {k: v for k, v in res.items() if v["diff"]}
    parts = [f"{k}（{v['ws']}）{len(v['diff'])}／{v['n']} 条不同（其中中心库已没有 {v['gone']} 条，如 {v['diff'][0][0]}）"
             for k, v in bad.items()]
    return (f"{what}：借库刻例图与中心库现行 patch_sha 不一致——" + "；".join(parts)
            + "。借库先 guji db sync 刷新再出号；确要照旧出，给 gate_waive 理由。")


def _main(argv=None) -> int:
    from .._cv import BORROW_ROOT, WorkerSource, core_glyph_pin_load_manifest as load_manifest, core_glyph_pin_versions as versions
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ws", help="工作区（数据目录）路径")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--pin", type=int, help="只查钉号 N（缺省查最新一版）")
    g.add_argument("--all", action="store_true", help="查全部钉号")
    ap.add_argument("--root", action="append", default=[], help="只查这个借库名（可重复）")
    ap.add_argument("--list", type=int, default=0, help="每个借库列前 N 条不同的")
    a = ap.parse_args(argv)
    ws = Path(a.ws)
    have = versions(ws)
    if not have:
        print("没有任何钉号", file=sys.stderr)
        return 2
    ns = have if a.all else [a.pin or have[-1]]
    src = WorkerSource()
    bad = 0
    for n in ns:
        man = load_manifest(ws, n)
        if not man:
            print(f"g{n}: 没有清单", file=sys.stderr)
            continue
        res = central_diff(man["items"], src, prefix=BORROW_ROOT, roots=set(a.root) or None)
        if not res:
            print(f"g{n}: 没有借库刻例图")
        for k, v in res.items():
            print(f"g{n} 借库 {k}（{v['ws']}）：刻例图 {v['n']} 张，与中心库现行不同 {len(v['diff'])}，其中中心库已没有 {v['gone']}")
            for p, s1, s2 in v["diff"][: a.list]:
                print(f"   {p}  清单 {s1[:12]}  中心库 {(s2 or '（没有）')[:12]}")
            bad += bool(v["diff"])
    print(json.dumps({"books_with_diff": bad}, ensure_ascii=False))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(_main())

"""import 环守卫（2026-12-07 深度清理二期，`doc/参考/深度清理与架构整理路线.md` 四·7）。

算 `guji_manager` 包内的 import 图（模块顶层的、函数里懒导入的都算；`from ._cv import X` 里 X 是 `_cv._LOCAL`
登记的本包名字时，按它真正所在的模块算），求强连通分量（SCC，即 import 环）。**环只许变小**：现在的每个环都得是
下面白名单里某个环的子集——新加的环、或把新模块拉进老环，这条测试就红。

拆掉一条环边后环变小了，顺手把白名单也改小（跑 `python tests/test_import_cycles.py` 打印现状）。
真要新加一条反指边，先想能不能下沉函数、注入或晚绑定（见 `datastore/packs.AFTER_PUSH`）；实在要加，改白名单并在 PR 里说明。
"""
from __future__ import annotations

import ast
import sys
from collections import defaultdict
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "guji_manager"

#: 12-13：online_lists／pack_stats／progress_sync 已分出成独立 3 环（主环缩）；final_review.pack 经 collect.coord_agree_of 懒导入（ctx-ruling K 档自算 coord_agree，849a1c35）入环，环 29 个仍小于拆前 37、不增大
#: 12-07 拆完 cli_db／cli_cellvotes／datastore.packs／datastore.workcopy 四条反指边后的环（拆前最大 37、共 9 个）
ALLOWED: list[frozenset[str]] = [frozenset(s.split()) for s in (
    # 落定／反馈主环（拆前 37 个模块）
    "cli_db collect ctx_ruling eval.touching feedback.auto_admit final_review.pack feedback.collate_consumers feedback.consumers "
    "feedback.glyph_audit feedback.majority feedback.unconsumed feedback.vision land land_enrich land_text "
    "machine_audit ops.glyph_audit_ai ops.keep_human review.cards "
    "review.causes review.proof_fields review.reasons ruling_anchor ruling_hits swap swap.booktext swap.doctor "
    "swap.finish swap.rulings_migrate ops.table_todo page_kind_policy review.settle_sync",     # 12-28 页型决定出字落字（a201d175）经 swap.booktext 入环；near_pairs／release_write_guard 等 27 个已拆出（FORM_FIRST_PAIRS 下沉 near_pairs）
    "online_lists pack_stats progress_sync",          # 12-13 从主环里分出来的小环
    "jobs.spec jobs.store jobs.store_d1 round_check",
    "datastore.pull datastore.workcopy",
    "datastore.pagemeta datastore.sources",
    "snap.indexes snap.manifest",
    "ops.close_check ops.freeze",
    "jobs.precheck ops.corpus_repo_drift",
    "bench.baseline bench.publish",
    "bench.cli bench.legacy",
    "commands steps",
)]
MAX_SCC = max(len(s) for s in ALLOWED)


def _modules() -> dict[str, tuple[Path, bool]]:
    mods = {}
    for f in PKG.rglob("*.py"):
        if "__pycache__" in f.parts:
            continue
        parts = list(f.relative_to(PKG).with_suffix("").parts)
        ispkg = parts[-1] == "__init__"
        if ispkg:
            parts = parts[:-1]
        mods[".".join(parts)] = (f, ispkg)          # 包本身是 ""
    return mods


def _local_names() -> dict[str, str]:
    """`_cv._LOCAL`：名字 → 本包里的模块（相对 guji_manager）。"""
    tree = ast.parse((PKG / "_cv.py").read_text(encoding="utf-8"))
    for n in tree.body:
        tgt = n.target if isinstance(n, ast.AnnAssign) else (n.targets[0] if isinstance(n, ast.Assign) else None)
        if isinstance(tgt, ast.Name) and tgt.id == "_LOCAL" and isinstance(n.value, ast.Dict):
            return {k.value: v.elts[0].value for k, v in zip(n.value.keys, n.value.values)
                    if isinstance(k, ast.Constant) and isinstance(v, ast.Tuple)}
    return {}


def import_graph() -> dict[str, set[str]]:
    mods, local = _modules(), _local_names()

    def owner(name: str) -> str | None:
        while name not in mods and "." in name:
            name = name.rsplit(".", 1)[0]
        return name if name in mods else None

    edges: dict[str, set[str]] = defaultdict(set)
    for m, (f, ispkg) in mods.items():
        here = m.split(".") if m else []
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            targets: list[str] = []
            if isinstance(n, ast.ImportFrom):
                if n.level:
                    base = here if ispkg else here[:-1]
                    base = base[:len(base) - (n.level - 1)] if n.level > 1 else base
                    b = ".".join(base + ([n.module] if n.module else []))
                elif (n.module or "").split(".")[0] == "guji_manager":
                    b = n.module[len("guji_manager."):] if "." in n.module else ""
                else:
                    continue
                for a in n.names:
                    if b == "_cv" and a.name in local:
                        targets.append(local[a.name])
                    else:
                        full = f"{b}.{a.name}" if b else a.name
                        targets.append(full if full in mods else b)
            elif isinstance(n, ast.Import):
                targets = [a.name[len("guji_manager."):] if "." in a.name else ""
                           for a in n.names if a.name.split(".")[0] == "guji_manager"]
            for t in targets:
                o = owner(t)
                if o is not None and o != m:
                    edges[m].add(o)
    for m in mods:
        edges.setdefault(m, set())
    return edges


def sccs(edges: dict[str, set[str]]) -> list[frozenset[str]]:
    """Tarjan（迭代写法，不怕递归深）；只返回多于一个模块的分量。"""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on: set[str] = set()
    out: list[frozenset[str]] = []
    counter = 0
    for root in sorted(edges):
        if root in index:
            continue
        work = [(root, iter(sorted(edges[root])))]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on.add(root)
        while work:
            v, it = work[-1]
            w = next(it, None)
            if w is not None:
                if w not in index:
                    index[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(sorted(edges[w]))))
                elif w in on:
                    low[v] = min(low[v], index[w])
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == index[v]:
                comp = set()
                while True:
                    x = stack.pop()
                    on.discard(x)
                    comp.add(x)
                    if x == v:
                        break
                if len(comp) > 1:
                    out.append(frozenset(comp))
    return sorted(out, key=lambda c: (-len(c), sorted(c)))


def test_graph_sees_known_edges():
    """自检：图真的读到了懒导入与 `_LOCAL` 解析（不然下面那条永远过）。"""
    e = import_graph()
    assert "online_lists" in e["pack_stats"]
    assert "datastore.connect" in e["cli_glyph"]                     # 函数里的懒导入
    assert "datastore.workcopy" in e["datastore.pull"]


def test_import_cycles_only_shrink():
    now = sccs(import_graph())
    bad = [c for c in now if not any(c <= a for a in ALLOWED)]
    assert not bad, ("新的 import 环（或把新模块拉进了老环）：\n" + "\n".join(
        f"  {len(c)}: {' '.join(sorted(c))}" for c in bad) + "\n见本文件模块头：先想下沉／注入／晚绑定，实在要加改白名单")
    assert max((len(c) for c in now), default=0) <= MAX_SCC


def test_datastore_does_not_import_upper_layers_removed_today():
    """12-07 拆掉的几条反指边别再长回来。"""
    e = import_graph()
    assert "pack_stats" not in e["datastore.packs"]
    assert not {"ops.pua_table", "ops.group_config"} & e["datastore.workcopy"]
    assert "cli_db" not in e["collect"] and "cli_cellvotes" not in e["collect"]
    assert "cli_db" not in e["cli_glyph"]


if __name__ == "__main__":
    for c in sccs(import_graph()):
        print(len(c), " ".join(sorted(c)))
    sys.exit(0)

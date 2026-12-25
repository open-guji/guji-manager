# -*- coding: utf-8 -*-
"""`guji job precheck`：交单前逐册核生效的版本钉（2026-11-17，A31）。

## 为什么要有

三本书一轮整批交单后的返工，大半是交单前就能看出来的配置错（ai-team `domain/CV/粗校/换单各书汇总-2026-11-17.md`）：

* 册 yaml 自己钉的 `code:`／`glyph_pin:` 压过了基础配置（史記 r56、r75 31–42 册钉旧 k，12 单 BookCodeError；
  殿本 r12g24b 50 册 yaml 写死 glyph_pin 22）；
* 交单的 `--cv` 与册钉的 `cv_version` 不一致（CorpusDrift 拒跑）；
* 书仓 `code/` 工作副本与钉的 `k<N>` 清单不一致，或还没拉到有 `releases/k<N>.json` 的提交。

这里只读本机工作区（册 yaml ∪ 基础配置 ∪ 运行覆盖，与 `load_book` 同一条合层路），逐册列出
`cv_version`、`code`、`glyph_pin`、`corpus`、`model` 的生效值和**来自哪一层**，然后判：

1. 全批同一个值（不同就是有册漏改或多钉）；
2. 给了期望值（`--cv`、`--code`、`--glyph-pin`、`--corpus`）就逐册比；
3. 钉了 `code: N` 的：书仓有 `releases/k<N>.json`，工作副本与清单无差异（`book_code.drift`）；
4. 钉了 `corpus: N` 的：该号清单里的 cv 仓内语料文件（异体表、never_group、字组规则……）与所钉 cv（`--cv` 或册生效
   `cv_version`）逐个比 sha256，对不上就提示「语料号过旧、请本书重出」（只进 ⚠ 提示，不改退出码；`ops/corpus_repo_drift.py`）。

有问题退出码 1。读的是本机副本：交单前先 `guji db pull`、书仓 `git pull`，否则核的是旧配置。
「从哪步起跑」要按产物新鲜度判，用 `guji status <册> --pages all`（本命令不跑产物）。
"""
from __future__ import annotations

import re
from pathlib import Path

PIN_KEYS = ("cv_version", "code", "glyph_pin", "corpus", "model")


def parse_books(spec: str, known: list[str]) -> list[str]:
    """`vol01-vol20`、`001-045`、`vol03,vol07`、`all`（工作区全部册）。区间两端同前缀、同位数。"""
    if spec.strip() == "all":
        return list(known)
    out: list[str] = []
    for part in (p.strip() for p in spec.split(",")):
        if not part:
            continue
        m = re.fullmatch(r"([^\d,]*)(\d+)-\1?(\d+)", part)
        if m:
            pre, a, b = m[1], m[2], m[3]
            out += [f"{pre}{i:0{len(a)}d}" for i in range(int(a), int(b) + 1)]
        else:
            out.append(part)
    return list(dict.fromkeys(out))


def _norm(key: str, v):
    """层里写的原样值 → 与 BookSpec 同口径（`k3`→3、`g22`→22、`"0.7.58"`→`0.7.58`），解析不了原样转字符串。"""
    if v is None:
        return None
    if key == "cv_version":
        return str(v).lstrip("v")
    s = str(v).strip()
    m = re.fullmatch(r"[a-zA-Z]?(\d+)", s)
    return int(m[1]) if m else s


def pins_of(book: str) -> dict:
    """一册的生效钉子与来源层：{键: (值, 层名)}。层名：基础配置／册 yaml／运行覆盖；没钉 → (None, "")。
    书引了配置组（cv #2064，`groups: {config: wyg@1}`）时另有 `"_group": ("wyg@1", "组 wyg@1")`；组里禁写钉子，钉子不会来自组。"""
    from .._cv import book_yaml_path
    from .._cv import book_config_layers as layers
    try:
        from .._cv import lib_pins_expand as expand_layer
    except (ImportError, AttributeError):                # 老 cv 没有 pin: 简写
        def expand_layer(ly, where=""):
            return ly
    path = book_yaml_path(book)
    if not path.exists():
        raise FileNotFoundError(f"没有册配置 {path}")
    out = {k: (None, "") for k in PIN_KEYS}
    for name, ly in layers(path):
        if name.startswith("组 "):            # 配置组层（cv #2064，「组 wyg@1」）：组里禁写钉子，只记下是哪组
            out["_group"] = (name[2:], name)
            continue
        ly = expand_layer(ly or {}, f"{name}：")
        for k in PIN_KEYS:
            if isinstance(ly, dict) and k in ly:
                out[k] = (_norm(k, ly[k]), name)
    return out


def code_problems(n: int, ws: Path | None) -> list[str]:
    from .._cv import core_book_code as BC
    root = BC.code_root(ws)
    if root is None:
        return [f"钉了 code: {n}，但工作区没有书级代码 code/（书仓没检出？）"]
    have = BC.releases(root)
    if n not in have:
        return [f"书仓 code/ 没有 k{n}（已有 {['k%d' % i for i in have]}）：先 git pull 书仓"]
    d = BC.drift(root, n)
    return [f"书仓 code/ 工作副本与 k{n} 清单不一致：{'；'.join(d[:5])}{' …' if len(d) > 5 else ''}"] if d else []


def vol_coexist_problems(ws: Path | None = None) -> list[str]:
    """册名并存即报（唯一真源整改 12-12）：册 yaml 里 02 与 2 这种数值相同又互无 aliases，交单前就拦——
    cv 不会互读两边事件，之后 02 对 2 的事（#1865/#1881/#1884/#1920）都从这来。读不到册表不拦（给空）。"""
    try:
        from .._cv import alias_map, books_dir
        from ..u_migrate import coexist_names
        d = books_dir(ws)
        if d is None or not Path(d).is_dir():
            return []
        amap = alias_map(d)
        table = [(p.stem, sorted(a for a, n in amap.items() if n == p.stem)) for p in sorted(Path(d).glob("*.yaml"))]
        return [f"册名并存且互无 aliases：{'、'.join(g)}（数值相同，cv 不互读事件；是同一册就在现名册 yaml 写 aliases，详见 `guji uid check-vol`）"
                for g in coexist_names(table)]
    except Exception:                                    # noqa: BLE001 —— 读不到不拦交单
        return []


def check(books: list[str], expect: dict, ws: Path | None = None) -> dict:
    """返回 {rows: [{book, pins}], problems: [str], values: {键: {值: [册…]}}}。"""
    from ..ops.group_config import parse_ref, rename_warning
    rows, problems, warnings = [], [], []
    values: dict[str, dict] = {k: {} for k in PIN_KEYS}
    for b in books:
        try:
            p = pins_of(b)
        except Exception as e:                           # noqa: BLE001
            problems.append(f"{b}：读不了册配置（{type(e).__name__}: {e}）")
            continue
        rows.append({"book": b, "pins": p})
        g = (p.get("_group") or (None, ""))[0]
        if g:                                            # 组已改名：只警告、不算问题（不拦交单）
            try:
                w = rename_warning(*parse_ref(g))
            except SystemExit:
                w = None
            if w and w not in warnings:
                warnings.append(w)
        for k, (v, _) in p.items():
            if k in values:
                values[k].setdefault(v, []).append(b)
        for k, want in expect.items():
            if want is None:
                continue
            v, src = p[k]
            if v != _norm(k, want):
                problems.append(f"{b}：{k} 生效 {v!r}（{src or '没钉'}），本轮要 {_norm(k, want)!r}")
    for k, vs in values.items():
        if len(vs) > 1:
            parts = [f"{v!r}×{len(bs)}（{_span(bs)}）" for v, bs in sorted(vs.items(), key=lambda kv: -len(kv[1]))]
            problems.append(f"{k} 全批不一致：" + "，".join(parts))
    for n in sorted({v for v in values["code"] if isinstance(v, int)}):
        problems += code_problems(n, ws)
    problems += vol_coexist_problems(ws)
    from .layout_pins_check import check_book as _layout_pins     # 页钉位改了而格位表没重生成（CV2 12-22）
    for b in books:
        pr, wn = _layout_pins(b, ws)
        problems += pr
        warnings += [w for w in wn if w not in warnings]
    try:                                                 # 钉的语料号早于所钉 cv 的仓内语料文件：只提示不拦（GM2 11-30，CV0 要）
        from ..ops.corpus_repo_drift import check_books
        warnings += check_books(rows, ws, expect.get("cv_version"))
    except Exception as e:                               # noqa: BLE001 —— 提示项算不出来不挡交单
        warnings.append(f"语料号与 cv 仓内语料文件没核成（{type(e).__name__}: {e}）")
    try:                                                 # 字形库实例号里册名对不上现名又没 aliases：只提示不拦（CV4 12-22）
        warnings += _glyph_book_name_warnings(ws)
    except Exception as e:                               # noqa: BLE001 —— 提示项算不出来不挡交单
        warnings.append(f"字形库实例号册名没核成（{type(e).__name__}: {e}）")
    return {"rows": rows, "problems": problems, "values": values, "warnings": warnings}


def _glyph_book_name_warnings(ws: Path | None) -> list[str]:
    from .._cv import glyph_db_path
    from ..ops.glyph_book_names import warnings_for
    from ..u_migrate import books_table
    from ..uid.ledger import default_root
    db = Path(glyph_db_path())
    if not db.exists():
        return []
    fb = (Path(ws) / "feedback") if ws else default_root().parent
    return warnings_for(db, books_table(fb))


def _span(bs: list[str]) -> str:
    return "、".join(bs) if len(bs) <= 6 else "、".join(bs[:3]) + f" … {bs[-1]}"


def render(res: dict) -> str:
    L = ["册\t" + "\t".join(PIN_KEYS) + "\t配置组"]
    for r in res["rows"]:
        L.append(r["book"] + "\t" + "\t".join(
            ("—" if v is None else f"{v}" + ("*" if src == "册 yaml" else "")) for v, src in (r["pins"][k] for k in PIN_KEYS))
            + "\t" + (r["pins"].get("_group") or ("—", ""))[0])
    L.append("（* ＝ 册 yaml 自己钉的，会压过基础配置）")
    for w in res.get("warnings") or []:
        L.append(f"⚠ {w}")
    if res["problems"]:
        L.append(f"\n✗ {len(res['problems'])} 处问题，先修再交单：")
        L += [f"  - {p}" for p in res["problems"]]
    else:
        L.append(f"\n✓ {len(res['rows'])} 册钉子一致" + ("，与本轮要钉的相同" if any(res.get("expect", {}).values()) else ""))
    L.append("起跑步：按产物新鲜度取最早过期步（`guji status <册> --pages all`）；读的是本机副本，交单前先 `guji db pull`、书仓 `git pull`。")
    return "\n".join(L)


def main(a) -> int:
    from .._cv import list_books, workspace_root
    books = parse_books(a.books, list_books())
    if not books:
        raise SystemExit("--books 没解出册")
    expect = {"cv_version": a.cv, "code": a.code, "glyph_pin": a.glyph_pin, "corpus": a.corpus}
    res = check(books, expect, workspace_root())
    res["expect"] = expect
    print(render(res))
    return 1 if res["problems"] else 0

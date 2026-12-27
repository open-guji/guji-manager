# -*- coding: utf-8 -*-
"""交单预检：配置里写了目标 cv 已退役的参数键 → 拒交（#32022 脉经 2：页级开关表第 1 行 cell_shrink.manual_fit_clamp，
cv 0.12.46 起退役；到执行机准备段才报 RetiredParamError，旧版还被当环境失败自动重排，换哪台机器都过不去）。

规则同 cv `core/retired_params.check_layer`：键在退役表里，写的值**等于**登记值 → cv 静默丢掉（不拦）；
**不等于** → cv 报 RetiredParamError（这里拒交）。退役表按**单子所钉的 cv 提交**读（`core/retired_params.py` 里的
`RETIRED`），不拿本机 cv 的；读不到那一版的表（提交里没有这个文件＝机制出现前；解析不了）→ 只告警、不拦。

查三处：各层 `params:`（组、基础配置、册 yaml）、单子 `book_overrides.params`／`params`、册生效的页级开关表
`page_switches:` 指的 jsonl（取自中心库整理本，本册的行；取不到只告警）。"""
from __future__ import annotations

import json
from collections.abc import Iterable


def _literal(node, consts: dict):
    """AST 节点 → 字面量；能解析成常量、元组／列表／字典、或登记过的字符串常量名。解析不了抛 ValueError。"""
    import ast
    if isinstance(node, ast.Name) and node.id in consts:
        return consts[node.id]
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError):
        raise ValueError(ast.dump(node)[:80]) from None


def _table_from_ast(src: str) -> dict | None:
    """不 exec：从源码的语法树里读出 `RETIRED`（`RETIRED = {…}`／`RETIRED.update({…})`／`RETIRED[k] = …`，
    值是 `Retired(登记值, in_dump, step_version, since, why)`）。`why` 只是说明，解析不了记「?」；
    登记值、since 解析不了、或出现不认识的写法（推导式、`**`、别的构造函数）→ None（调用方退回 exec）。"""
    import ast
    tree = ast.parse(src)
    consts: dict = {}
    out: dict = {}

    def entry(call):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "Retired"):
            raise ValueError("不是 Retired(...)")
        names = ["value", "in_dump", "step_version", "since", "why"]
        got = dict(zip(names, call.args))
        got.update({k.arg: k.value for k in call.keywords if k.arg})
        if "value" not in got or "since" not in got:
            raise ValueError("缺 value／since")
        return _literal(got["value"], consts), str(_literal(got["since"], consts))

    def merge(d):
        if not isinstance(d, ast.Dict) or any(k is None for k in d.keys):
            raise ValueError("字典里有 ** 或不是字典")
        for k, v in zip(d.keys, d.values):
            out[str(_literal(k, consts))] = entry(v)

    for st in tree.body:
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
            n = st.targets[0].id
            if n == "RETIRED":
                merge(st.value)
            else:
                try:
                    consts[n] = ast.literal_eval(st.value)
                except (ValueError, SyntaxError, TypeError):
                    pass
        elif isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name) and st.target.id == "RETIRED":
            if st.value is not None:
                merge(st.value)
        elif (isinstance(st, ast.Expr) and isinstance(st.value, ast.Call) and isinstance(st.value.func, ast.Attribute)
              and isinstance(st.value.func.value, ast.Name) and st.value.func.value.id == "RETIRED"):
            if st.value.func.attr != "update" or len(st.value.args) != 1 or st.value.keywords:
                raise ValueError("RETIRED 的别的调用")
            merge(st.value.args[0])
        elif isinstance(st, (ast.For, ast.While, ast.With, ast.If, ast.Try)) and "RETIRED" in ast.dump(st):
            raise ValueError("RETIRED 在控制流里")
        elif isinstance(st, ast.Assign) and any("RETIRED" in ast.dump(t) for t in st.targets):
            raise ValueError("RETIRED 的下标赋值")
    return out


def _table_from_exec(blob: bytes) -> dict | None:
    """语法树读不了时的退路：把 cv 这个文件当模块 exec（只有 dataclass 和字面量表；是 cv 自己的文件，不是外来输入）。"""
    import sys
    import types
    name = "_guji_retired_params_probe"
    mod = types.ModuleType(name)
    sys.modules[name] = mod            # dataclass 要按 __module__ 找到模块
    try:
        exec(compile(blob.decode("utf-8"), "retired_params.py", "exec"), mod.__dict__)
        return {k: (r.value, getattr(r, "since", "?")) for k, r in (getattr(mod, "RETIRED", None) or {}).items()}
    except (Exception, SystemExit):  # noqa: BLE001
        return None
    finally:
        sys.modules.pop(name, None)


def load_table(blob: bytes | None) -> dict | None:
    """从 cv 提交里的 `core/retired_params.py` 取 `RETIRED`：`{"步.键": (登记值, since)}`。
    先按语法树读（不执行代码）；读不了才退回 exec。文件不存在（没有这套机制）→ `{}`；都读不了 → None（只告警）。"""
    if blob is None:
        return {}
    try:
        return _table_from_ast(blob.decode("utf-8"))
    except (ValueError, SyntaxError, UnicodeDecodeError):
        return _table_from_exec(blob)


def _same(a, b) -> bool:
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return list(a) == list(b)
    return a == b


def scan_params(params, table: dict, where: str) -> list[dict]:
    """一层 `{步: {键: 值}}` 里写了退役键且值不等于登记值的。"""
    out: list[dict] = []
    if not table or not isinstance(params, dict):
        return out
    for sid, kv in params.items():
        if not isinstance(kv, dict):
            continue
        for k, v in kv.items():
            r = table.get(f"{sid}.{k}")
            if r is None or v is None or _same(v, r[0]):
                continue
            out.append({"where": where, "key": f"{sid}.{k}", "value": v, "fixed": r[0], "since": r[1]})
    return out


def scan_switches(text: str, table: dict, book: str, where: str) -> list[dict]:
    """页级开关表 jsonl（每行 `{book, step, pages, set:{键:值}}`）里本册的行。"""
    out: list[dict] = []
    if not table or not text:
        return out
    for ln, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or str(r.get("book")) != str(book):
            continue
        step, kv = r.get("step"), r.get("set")
        if step and isinstance(kv, dict):
            out += scan_params({str(step): kv}, table, f"{where} 第 {ln} 行")
    return out


def fetch_corpus_text(ws: str, rel: str, client=None) -> str | None:
    """中心库整理本里 `corpus/<rel>` 的正文（Worker 只读接口 GET /v1/files）；取不到 → None。"""
    try:
        if client is None:
            from ..datastore import packs
            client = packs._client()
        r = client._call("GET", "/v1/files", query={"ws": ws, "src_path": f"corpus/{rel}"})
    except Exception:  # noqa: BLE001
        return None
    return str(r["text"]) if isinstance(r, dict) and "text" in r else None


def fix_hint(hits: Iterable[dict]) -> str:
    return "；".join(f"{h['where']}：{h['key']}={h['value']!r}（cv {h['since']} 起退役，固定为 {h['fixed']!r}）"
                     for h in hits)


def check(res, *, table, vol: str, ref: str, layers, ov: dict, extra, ws: str | None, gws: str | None,
          fetch=fetch_corpus_text) -> list[dict]:
    """核一单；问题记进 `res.problems`（键名＋改法），读不到的记 `res.warnings`。→ 命中列表。"""
    if table is None:
        res.warnings.append(f"{vol}：读不到目标 cv {ref} 的退役参数表，退役键没核")
        return []
    if not table:
        return []
    hits: list[dict] = []
    for name, ly in layers:
        hits += scan_params((ly or {}).get("params"), table, f"{name} 的 params")
    for name, ly in extra:
        p = ly.get("params") if name == "单子 override" else ly
        hits += scan_params(p, table, name)
    rel, src = None, ""                      # 顶层键的生效值：层低→高，单子 override 最高（同 submit_gate.effective，不 import 它免成环）
    for name, ly in layers:
        if isinstance(ly, dict) and "page_switches" in ly:
            rel, src = ly["page_switches"], name
    if "page_switches" in (ov or {}):
        rel, src = ov["page_switches"], "单子 override"
    if rel and isinstance(rel, str) and not rel.startswith("/"):
        text = None
        for w in (ws, gws):
            if w and text is None:
                text = fetch(w, rel)
        if text is None:
            res.warnings.append(f"{vol}：页级开关表 {rel}（{src}）从中心库取不到，里面的退役键没核")
        else:
            hits += scan_switches(text, table, vol, rel)
    for h in hits:
        res.problems.append(
            f"{vol}：{h['where']} 写了已退役的键 {h['key']}={h['value']!r}（cv {h['since']} 起退役，行为固定为 {h['fixed']!r}，"
            f"目标 cv {ref} 读到会报 RetiredParamError）；改法：删掉这一行；确实要别的值请找 CV0。书的配置由书线自己改")
    if not hits:
        res.checked.append("退役参数键")
    return hits

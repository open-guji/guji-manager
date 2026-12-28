# -*- coding: utf-8 -*-
"""归一键四处一致性检查（GUJI-906 ①，GM2 12-28）。

归一键（{另一码位: 本书码位}，如 別→别）在四处各有一份：
  ① 中心库工作区 config/codepoints.yaml（cv 读、写入闸读；**真源**，book-text 自己的说明里写明「真源是工作区 config/codepoints.yaml 与册 yaml，scripts/codepoints.json 是副本」）
  ② 工作区 config/book_defaults.yaml 的 codepoints
  ③ 册 yaml（books/<册>.yaml）的 codepoints
  ⑤ 配置组（book_defaults.groups.config＝wenyuange@27 → 中心库 group-wenyuange 的 config/group/v27.yaml）的 codepoints，优先级最低（12-28 实测 v27／v28 带 別→别）
  ④ book-text scripts/codepoints.json（default＋books.<书id>，null＝本书去掉，``_vols``＝只对这些册生效；local_check F-OV-19 据它拒收键字）
①②③ 叠加（后者覆盖前者）＝ cv／manager 认的本书归一表；④ 是书文检查认的表。两边不一样就会出现：书文里的键被 local_check 拒、而 cv 不认为要改；或 cv 归一了、书文检查却放过。

本模块只做纯函数比较（``compare``）与读本地副本的 CLI；取数（读库、读 book-text raw）由调用方做。**以工作区（①②③叠加）为准**：④ 与它不同＝④ 该改（``expected_booktext_section`` 给出应写的 books.<书id> 段）。
退出码：有不一致 1；没有 0。只读。

用法：python -m guji_manager.ops.norm_consistency --ws-json <{ws:{src_path:raw}}> --booktext <scripts/codepoints.json> [-o 报告.tsv]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _cps(raw: str | None) -> dict[str, str]:
    import yaml
    if not raw:
        return {}
    y = yaml.safe_load(raw) or {}
    cp = y.get("codepoints") if isinstance(y, dict) else None
    return {str(k): str(v) for k, v in cp.items()} if isinstance(cp, dict) else {}


def _group_ref(files: dict[str, str]) -> str | None:
    import yaml
    try:
        y = yaml.safe_load(files.get("config/book_defaults.yaml") or "") or {}
    except yaml.YAMLError:
        return None
    g = (y.get("groups") or {}) if isinstance(y, dict) else {}
    return str(g["config"]) if isinstance(g, dict) and g.get("config") else None


def workspace_layers(files: dict[str, str], vol: str | None = None, groups: dict[str, str] | None = None) -> list[tuple[str, dict[str, str]]]:
    """[(层名, 该层的表)]，次序＝优先级由低到高：组 < codepoints.yaml < book_defaults < 册 yaml（前三者同 charnorm.codepoints_of；组层该函数不读，见 README）。
    ``groups``＝{"wenyuange@27": 组版本文件 raw}。"""
    layers = []
    ref = _group_ref(files)
    if ref and groups and ref in groups:
        layers.append((f"组 {ref}", _cps(groups[ref])))
    layers += [("config/codepoints.yaml", _cps(files.get("config/codepoints.yaml"))),
              ("config/book_defaults.yaml", _cps(files.get("config/book_defaults.yaml")))]
    if vol:
        layers.append((f"books/{vol}.yaml", _cps(files.get(f"books/{vol}.yaml"))))
    else:
        for p in sorted(files):
            if p.startswith("books/") and p.endswith(".yaml"):
                layers.append((p, _cps(files[p])))
    return layers


def workspace_map(files: dict[str, str], vol: str | None = None, groups: dict[str, str] | None = None) -> dict[str, str]:
    m: dict[str, str] = {}
    for _, t in workspace_layers(files, vol, groups):
        m.update(t)
    return m


def booktext_map(cp: dict, book_id: str, vol: str | None = None) -> dict[str, str]:
    """同 book-text validate_text_format.codepoint_map_for：default < books[book_id]；值 null＝本书去掉；``_vols`` 给了册号时，该册不在其中则本书段不生效。"""
    m = dict(cp.get("default") or {})
    sec = (cp.get("books") or {}).get(book_id) or {}
    vols = sec.get("_vols")
    if vols and vol is not None and not any(str(vol).startswith(str(x)) for x in vols):
        return m
    for k, v in sec.items():
        if k == "_vols":
            continue
        if v is None:
            m.pop(k, None)
        else:
            m[k] = v
    return m


def layer_conflicts(layers: list[tuple[str, dict[str, str]]]) -> list[dict]:
    """同一个键在不同层写了不同的值（上层覆盖下层）。"""
    seen: dict[str, tuple[str, str]] = {}
    out = []
    for name, t in layers:
        for k, v in t.items():
            if k in seen and seen[k][1] != v:
                out.append({"类": "层间覆盖", "键": k, "值A": f"{seen[k][0]}:{seen[k][1]}", "值B": f"{name}:{v}"})
            seen[k] = (name, v)
    return out


def chain_problems(m: dict[str, str]) -> list[dict]:
    """甲→乙 而乙又是键（链）、或自指。"""
    out = []
    for k, v in m.items():
        if k == v:
            out.append({"类": "自指", "键": k, "值A": v, "值B": ""})
        elif v in m:
            out.append({"类": "链", "键": k, "值A": v, "值B": m[v]})
    return out


def compare(ws_map: dict[str, str], bt_map: dict[str, str]) -> list[dict]:
    """工作区叠加表（准）对书文副本。类：只在工作区（书文检查不拦这个键）／只在书文（cv 不归一它，书文检查却拒）／值不同。"""
    out = []
    for k in sorted(set(ws_map) | set(bt_map)):
        a, b = ws_map.get(k), bt_map.get(k)
        if a == b:
            continue
        out.append({"类": "只在工作区" if b is None else "只在书文副本" if a is None else "值不同", "键": k, "值A": a or "", "值B": b or ""})
    return out


def expected_booktext_section(ws_map: dict[str, str], default: dict[str, str]) -> dict:
    """book-text books.<书id> 应写的段（相对 default：多的写值、default 有而工作区没有的写 null）。不含 ``_vols``。"""
    sec: dict = {k: v for k, v in ws_map.items() if default.get(k) != v}
    for k in default:
        if k not in ws_map:
            sec[k] = None
    return dict(sorted(sec.items()))


def report(ws_files: dict[str, dict[str, str]], cp: dict, groups: dict[str, str] | None = None) -> list[dict]:
    """逐书（有任何码位表的工作区，或书文副本里有的书）出不一致行。书文没有 books.<书id> 段＝只吃 default。"""
    rows = []
    books = {w for w, f in ws_files.items() if f.get("config/codepoints.yaml") or any(_cps(r) for r in f.values())
             or (_group_ref(f) in (groups or {}) and _cps((groups or {}).get(_group_ref(f))))} | set((cp.get("books") or {}))
    for w in sorted(books):
        files = ws_files.get(w) or {}
        layers = workspace_layers(files, None, groups)
        wm = workspace_map(files, None, groups)
        for r in layer_conflicts(layers) + chain_problems(wm):
            rows.append({"书": w, **r})
        bm = booktext_map(cp, w)
        sec = (cp.get("books") or {}).get(w) or {}
        extra = "（书文副本 _vols 只覆盖 %d 册，其余册只吃 default）" % len(sec["_vols"]) if sec.get("_vols") else ""
        for r in compare(wm, bm):
            rows.append({"书": w, **r, "备注": extra})
    return rows


KNOWN_FILE = Path(__file__).resolve().parent.parent.parent / "tools" / "dianjiao" / "canon_hold" / "归一键不一致已知.tsv"
BOOKTEXT_RAW = "https://raw.githubusercontent.com/open-guji/book-text/dev/scripts/codepoints.json"


def load_known(f: Path = KNOWN_FILE) -> list[dict]:
    """已知不一致（带原因、负责人、到期日）。列：书 类 键 值A 值B 原因 负责人 到期。"""
    out = []
    if not f.exists():
        return out
    for ln in f.read_text(encoding="utf-8").splitlines():
        c = ln.split("\t")
        if not ln.strip() or ln.startswith("#") or c[0] == "书" or len(c) < 8:
            continue
        out.append(dict(zip(("书", "类", "键", "值A", "值B", "原因", "负责人", "到期"), c[:8])))
    return out


def apply_known(rows: list[dict], known: list[dict], today: str) -> tuple[list[dict], list[dict], list[dict]]:
    """→（新增的不一致＝红, 已知且没过期＝只列, 已知但已不存在或已过期＝红：登记要删／续）。"""
    k = {(r["书"], r["类"], r["键"], r["值A"], r["值B"]): r for r in known}
    seen, new, ok = set(), [], []
    for r in rows:
        key = (r["书"], r["类"], r["键"], r["值A"], r["值B"])
        kr = k.get(key)
        if kr and kr["到期"] >= today:
            ok.append(r)
            seen.add(key)
        else:
            new.append({**r, "备注": (r.get("备注", "") + " 已知行已过期（%s）" % kr["到期"]) if kr else r.get("备注", "")})
            seen.add(key)
    stale = [r for key, r in k.items() if key not in seen]
    return new, ok, stale


def load_central(ws: str | None) -> dict[str, dict[str, str]]:
    """中心库 files 表里的码位表（只读，按工作区取；ws 缺省＝所有有 book_defaults.yaml 的工作区）。"""
    from ..card_state import _d1, q
    db = _d1()
    wss = [ws] if ws else [r["ws"] for r in q(db, "SELECT ws FROM workspaces")]
    out = {}
    for w in wss:
        rows = q(db, "SELECT src_path, raw FROM files WHERE ws = ? AND (src_path IN ('config/codepoints.yaml','config/book_defaults.yaml') OR src_path LIKE 'books/%.yaml')", [w])
        out[w] = {r["src_path"]: r["raw"] for r in rows}
    return out


def load_groups(wss: dict[str, dict[str, str]]) -> dict[str, str]:
    """book_defaults.groups.config 引用到的组版本文件（中心库 group-<组名> 工作区的 config/group/v<N>.yaml）。"""
    from ..card_state import _d1, q
    db = _d1()
    out = {}
    for ref in sorted({r for r in (_group_ref(f) for f in wss.values()) if r and "@" in r}):
        name, _, ver = ref.partition("@")
        rows = q(db, "SELECT raw FROM files WHERE ws = ? AND src_path = ?", [f"group-{name}", f"config/group/v{ver.lstrip('v')}.yaml"])
        if rows:
            out[ref] = rows[0]["raw"]
    return out


def run(args) -> int:
    import datetime
    import os
    import urllib.request
    os.environ.setdefault("GUJI_ACTOR", "norm-check")
    if args.booktext:
        cp = json.loads(Path(args.booktext).read_text(encoding="utf-8"))
    else:
        with urllib.request.urlopen(urllib.request.Request(BOOKTEXT_RAW, headers={"User-Agent": "guji-norm-check"}), timeout=60) as r:
            cp = json.load(r)
    files = load_central(args.workspace)
    rows = report(files, cp, load_groups(files))
    new, ok, stale = apply_known(rows, load_known(), datetime.date.today().isoformat())
    cols = ["书", "类", "键", "值A", "值B", "备注"]
    for title, rs in (("新增不一致（红）", new), ("已知、没到期（只列）", ok), ("登记已不对应现状或过期（红：删行或续期）", stale)):
        print(f"## {title}：{len(rs)} 行")
        for r in rs[:80]:
            print("\t".join(str(r.get(c, "")) for c in cols))
    print("\n以工作区（config/codepoints.yaml < book_defaults < 册 yaml 叠加）为准；book-text scripts/codepoints.json 是副本，不同＝改副本（expected_booktext_section 给出应写的段）。")
    return 1 if (new or stale) else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ws-json", required=True, help="{ws:{src_path:raw}}：中心库 files 表里 config/codepoints.yaml、config/book_defaults.yaml、books/*.yaml")
    ap.add_argument("--booktext", required=True, help="book-text scripts/codepoints.json")
    ap.add_argument("-o", help="写 tsv")
    a = ap.parse_args(argv)
    rows = report(json.loads(Path(a.ws_json).read_text(encoding="utf-8")), json.loads(Path(a.booktext).read_text(encoding="utf-8")))
    cols = ["书", "类", "键", "值A", "值B", "备注"]
    txt = "\t".join(cols) + "\n" + "".join("\t".join(str(r.get(c, "")) for c in cols) + "\n" for r in rows)
    if a.o:
        Path(a.o).write_text(txt, encoding="utf-8")
    print(f"不一致 {len(rows)} 行；涉及 {len({r['书'] for r in rows})} 本书", file=sys.stderr)
    for r in rows[:60]:
        print("\t".join(str(r.get(c, "")) for c in cols))
    return 1 if rows else 0


if __name__ == "__main__":
    raise SystemExit(main())

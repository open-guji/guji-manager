# -*- coding: utf-8 -*-
"""形近字配置解析器（形近字线 12-28，方案第二期）：一本书＋一对字 → 这对字在这本书里最终怎么判、每个值出自哪层、缺什么。

只读、只解释，不改任何判法。**值**一律调现行代码算（cv 的收尾参数、登记表读口、本仓的多数票与写入闸），**出处**由各层配置逐层比对得出，
两边对不上会报 ``warnings``，所以不会出现「解释和实际不一样」而没人知道。不进任何 Step 的 ``code_deps``，不影响产物指纹。

层（低 → 高）：全局登记表（cv ``config/near_groups``）< 套书缺省（书仓 ``code/defaults.yaml``）< 系列（配置组 ``<组>@N``）< 书（``book_defaults.yaml``）< 册 yaml。
字典那层（两个字是不是同一个字）只在登记表的 ``dict.class`` 与 ``type`` 里体现，书与册改不了。

入口 ``resolve``（要先有工作区环境）；``central_snapshot`` 从中心库只读拉一份临时配置，``book_env`` 把它摆成当前工作区。命令行：``guji policy near``。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
from datetime import date
from pathlib import Path
from typing import Callable

ADMIT = "char_decide"
REG_LAYER = "全局登记表"
WENYI_LAYER = "混用字组登记表"
STEP_DEFAULT = "代码缺省"
SET_LAYER = "套书缺省"
#: 大于这个字节数的文件不下载，只放占位（解析只看在不在；指纹类信息用中心库记的 sha）
BIG = 400_000
#: 系列内各书本该一样的模型文件（与书无关的那些）；``pair_clf.json`` 是各书自己的，``book_prompt.json`` 只有要改措辞的书才放，都不比
SHARED_PREFIXES = ("config/groups/l2model/", "config/groups/ids/", "config/groups/family/")
_UNSET = object()


# ---------------------------------------------------------------- 取配置

def _query() -> Callable:
    from .char_track import _http_query
    return _http_query


def central_snapshot(ws: str, home: Path, vol: str | None = None, query: Callable | None = None) -> str:
    """把 ``ws`` 与形近字有关的配置从中心库只读拉进 ``home``（布局同 ``GUJI_DATA_HOME``）→ 用的册号。不碰本机真在整理的那份。
    只拉现行机器会拉到的东西：配置组只取它钉的那一版 yaml，加书在 ``groups.model`` 里点了名的那套共用模型。"""
    q = query or _query()
    d, w = Path(home) / "main" / ws, Path(home) / "ws" / ws
    for x in (d / "config", d / "books", w):
        x.mkdir(parents=True, exist_ok=True)
    (w / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
    rows = q("select src_path, bytes, body_r2 from files where ws=? and (src_path like 'config/groups/%' or src_path in "
             "('config/book_defaults.yaml','config/codepoints.yaml'))", [ws])
    for path, size, r2 in rows:
        f = d / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("{}" if r2 or size > BIG else q("select raw from files where ws=? and src_path=?", [ws, path])[0][0], encoding="utf-8")
    if vol is None:
        got = q("select book from books where ws=? order by book limit 1", [ws])
        if not got:
            raise KeyError(f"中心库里没有这本书的册：{ws}")
        vol = got[0][0]
    raw = q("select raw from books where ws=? and book=?", [ws, vol])
    if not raw:
        raise KeyError(f"中心库里没有 {ws} 的册 {vol}")
    (d / "books" / f"{vol}.yaml").write_text(raw[0][0], encoding="utf-8")
    from ._cv import book_config_mod as BC
    dft = BC.load_defaults(d / "books" / "_.yaml")
    ref = BC.book_groups(dft)["config"]
    group_yaml = None
    if ref:
        name, ver = ref
        rel = f"config/group/v{ver}.yaml"
        got = q("select raw from files where ws=? and src_path=?", [f"group-{name}", rel])
        if got:
            f = Path(home) / "main" / ".borrowed" / f"group-{name}" / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(got[0][0], encoding="utf-8")
            group_yaml = f
    if hasattr(BC, "group_model_refs"):          # 组共用模型（cv 12-28 起；旧 cv 没有这层）：书点名的，加所钉组配置自带的
        from .datastore.shared_pins import group_shared_models, model_refs
        refs = model_refs(d)
        if group_yaml is not None and ref[0] not in {n for n, _ in refs} and (n := group_shared_models(group_yaml)) is not None:
            refs.append((ref[0], n))
    else:
        refs = []
    for name, ver in refs:
        pre = f"config/group/models/v{ver}/"
        for path, size, r2 in q("select src_path, bytes, body_r2 from files where ws=? and src_path like ?", [f"group-{name}", pre + "%"]):
            f = Path(home) / "main" / ".borrowed" / f"group-{name}" / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("{}" if r2 or size > BIG else q("select raw from files where ws=? and src_path=?", [f"group-{name}", path])[0][0], encoding="utf-8")
    return vol


@contextlib.contextmanager
def book_env(home: Path, ws: str):
    """把 ``central_snapshot`` 拉的那份摆成当前工作区；退出时还原环境变量。"""
    want = {"GUJI_DATA_HOME": str(home), "GUJI_WORKSPACE": str(Path(home) / "ws" / ws),
            "GUJI_BOOK_CONFIG_DIR": str(Path(home) / "main" / ws), "GUJI_DATA_BRANCH": "main"}
    old = {k: os.environ.get(k) for k in want}
    os.environ.update(want)
    try:
        yield
    finally:
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


# ---------------------------------------------------------------- 出处

#: 列表参数的加减写法 ``{"+": [甲], "-": [乙]}``（cv ``book_config.LIST_ADD／LIST_DROP``，12-28）：在下层列表上加减，不整个盖
LIST_ADD, LIST_DROP = "+", "-"


def is_list_delta(v) -> bool:
    """与 cv ``book_config.is_list_delta`` 同口径；这里自带一份，旧 cv 没有那个名字时解析器照样能用。"""
    return isinstance(v, dict) and bool(v) and set(v) <= {LIST_ADD, LIST_DROP}


def apply_delta(below, delta: dict) -> list:
    """先去后加、已有的不重复加；下层没有的项照减不误（合不合法由 cv 合并时报错，这里只解释）。"""
    out = [x for x in below if x not in (delta.get(LIST_DROP) or ())]
    return out + [x for x in delta.get(LIST_ADD) or () if x not in out]


def param_layers(book_yaml: Path, ws_dir: Path | None = None) -> tuple[list[tuple[str, dict]], list[str]]:
    """→ ([(层名, 该层 params，收尾步新旧名已并认)] 低→高, 提示)。套书缺省只在本机有书仓 ``code/defaults.yaml`` 时读得到，读不到写进提示。"""
    from ._cv import book_config_mod as BC, fold_admit_params
    out, notes = [], []
    f = Path(ws_dir) / "code" / "defaults.yaml" if ws_dir else None
    if f and f.is_file():
        import yaml
        out.append((SET_LAYER, dict((yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("params") or {})))
    else:
        notes.append("没读到套书缺省（书仓 code/defaults.yaml，不在中心库）：那里若写了形近字参数，这里看不见；要全就在书仓里用 -w 查")
    for name, ly in BC.layers(book_yaml):
        label = {"基础配置": "书"}.get(name, name)
        out.append((f"系列 {name[2:]}" if name.startswith("组 ") else label, dict(ly.get("params") or {})))
    return [(n, fold_admit_params(p)) for n, p in out], notes


def origin(layers: list[tuple[str, dict]], *path: str) -> tuple[object, str | None, list[tuple[str, object]]]:
    """``params`` 里一个键的生效值、来自哪层、被它盖掉的下层值 [(层, 值)]。没有哪层写过 → (``_UNSET``, None, [])。
    加减写法不算盖：值在下层列表上加减，来自哪层写成「下层＋本层」。
    叠法同 cv ``book_config.merge``：映射逐键叠、列表与标量整个盖、写 null＝删下层；套书缺省那层例外，上层写了同名字段就整个字段盖掉。"""
    val: object = _UNSET
    src: str | None = None
    under: list[tuple[str, object]] = []
    for name, params in layers:
        cur: object = params
        for k in path:
            if not isinstance(cur, dict) or k not in cur:
                cur = _UNSET
                break
            cur = cur[k]
            if cur is None:
                break
        if cur is _UNSET:
            # 上层写了同一个字段（path[:2]）但没写到这个子键：下层若来自套书缺省，整个字段已被盖掉
            fld = params.get(path[0]) if isinstance(params, dict) else None
            if src == SET_LAYER and len(path) > 2 and isinstance(fld, dict) and path[1] in fld:
                under.append((src, val))
                val, src = _UNSET, None
            continue
        if is_list_delta(cur) and isinstance(val, (list, tuple)):
            val, src = apply_delta(val, cur), f"{src}＋{name}"
            continue
        if src is not None:
            under.append((src, val))
        val, src = (_UNSET, None) if cur is None else (cur, name)
    return val, src, under


def lost_by_override(layers: list[tuple[str, dict]], step: str, key: str) -> list[str]:
    """列表参数整个盖掉下层时，下层写了、生效值里却没有的项（漢書 ``group_flow_exclude`` 丢 ry 就是这么来的）。"""
    val, src, under = origin(layers, step, key)
    if not isinstance(val, (list, tuple)) or not under:
        return []
    return [f"{step}.{key}：{ly} 写了 {x}，被 {src} 整个盖掉" for ly, v in under if isinstance(v, (list, tuple)) for x in v if x not in val]


def find_file(rel: str) -> tuple[str, str]:
    """书的数据文件在哪层找得到 → (层, 路径)；找不到层为空串。次序同 cv ``glyph_stages._resolve``：书 → 系列 → cv 仓。"""
    from ._cv import book_config_mod as BC, near_registry_mod, data_root
    own = data_root()
    for r in BC.data_roots():
        if (Path(r) / rel).is_file():
            return ("书" if own is not None and Path(r) == Path(own) else "系列"), str(Path(r) / rel)
    p = Path(near_registry_mod.REPO) / rel
    return ("cv 仓", str(p)) if p.is_file() else ("", "")


# ---------------------------------------------------------------- 一本书

class BookView:
    """一本书（一册）的形近字配置。要在 ``book_env`` 里（或真工作区里）建与用。"""

    def __init__(self, book_id: str, vol: str):
        from ._cv import SeedAdmitParams, book_config_mod as BC, data_root, near_registry_mod, rehome_params, wenyi_groups_for
        from .charnorm import CharNorm, codepoints_of
        from .collect import WENYI_BOOK_NAMES, carve_pairs_env
        self.id, self.vol = book_id, vol
        self.reg = near_registry_mod.load()
        root = Path(data_root())
        yml = root / "books" / f"{vol}.yaml"
        self.layers, self.notes = param_layers(yml, Path(os.environ["GUJI_WORKSPACE"]) if os.environ.get("GUJI_WORKSPACE") else None)
        base = {}
        if self.layers and self.layers[0][0] == SET_LAYER:
            base = rehome_params(self.layers[0][1])
        eff = rehome_params(BC.effective_book_dict(yml).get("params") or {})
        kv = {**(base.get(ADMIT) or {}), **(eff.get(ADMIT) or {})}
        self.params = eff
        self.admit = SeedAdmitParams(**{k: v for k, v in kv.items() if v is not None})      # 真参数：与收尾跑批同一个类
        self.wenyi_name = WENYI_BOOK_NAMES.get(book_id)
        self.wenyi = wenyi_groups_for(self.wenyi_name)
        self.norm = CharNorm(codepoints_of(root, vol))
        self.carve = carve_pairs_env(book=book_id, vol=vol)
        self._clf: dict | None | bool = False

    # -- 组

    def groups_of(self, a: str, b: str) -> list[str]:
        """两个字同在的登记组；注册字组在前、单立字对在后（同 ``groups_of`` 的次序）。"""
        return [g.id for g in self.reg.groups_of(a) if b in g.chars]

    def pair_rec(self, gid: str, a: str, b: str) -> dict:
        prs = self.reg.get(gid).pairs
        return dict(prs.get(a + b) or prs.get(b + a) or {})

    # -- 按对分类器（3a 末段）

    def clf(self) -> dict | None:
        """生效的按对分类器 {layer, src, path, final, final_pairs, model}；这本书没配 → None。"""
        if self._clf is False:
            val, src, _ = origin(self.layers, "glyph_match", "stages", "pair")
            if not isinstance(val, dict):
                self._clf = None
            else:
                rel = str(val.get("model") or "config/groups/pair_clf.json")
                where, path = find_file(rel)
                model = json.loads(Path(path).read_text(encoding="utf-8")) if path else {}
                self._clf = {"src": src, "model_path": rel, "where": where, "final": bool(val.get("final")),
                             "final_pairs": {"".join(sorted(x)) for x in val.get("final_pairs") or ()},
                             "pairs": {"".join(sorted(k)): v.get("tier") for k, v in (model.get("pairs") or {}).items()},
                             "context": {"".join(sorted(k)) for k in model.get("context") or ()}}
        return self._clf or None


def _show(v) -> object:
    return None if v is _UNSET else v


def _handling(bv: BookView, gid: str) -> dict:
    """一组的处理方式，逐键带出处：书配置 ``group_decision.handling.<组>`` 盖过登记表。"""
    reg = bv.reg.handling_of(gid)
    out = {}
    for k in ("methods", "context", "aspect", "action", "threshold"):
        v, src, _ = (_UNSET, None, []) if k == "methods" else origin(bv.layers, "group_decision", "handling", gid, k)
        out[k] = {"value": reg[k], "from": REG_LAYER} if src is None else {"value": v, "from": src}
    return out


def _flow(bv: BookView, gid: str) -> dict:
    """第四步字组流程：这组进不进、为什么。"""
    ex, ex_src, _ = origin(bv.layers, ADMIT, "group_flow_exclude")
    gf, gf_src, _ = origin(bv.layers, ADMIT, "group_flow")
    on = gid in bv.admit.group_flow
    ex_l = list(ex) if isinstance(ex, (list, tuple)) else []
    if on:
        src = gf_src or STEP_DEFAULT
    elif gid in ex_l:
        src = ex_src
    elif not bv.reg.get(gid).registered:
        src = "单立字对，没有第四步判法"
    else:
        src = gf_src or STEP_DEFAULT
    return {"value": on, "from": src}


def _context_model(bv: BookView, gid: str) -> dict:
    """第四步文意：小模型（l2model）与大模型在线问，各自有没有、缺什么。"""
    from ._cv import groups_registry_mod
    from .feedback import majority  # noqa: F401 —— 先装好，免得下面的读口绕回来成环
    spec = groups_registry_mod.FLOW_GROUPS.get(gid)
    if spec is None or "ctx" not in spec.flow.solvers:
        return {"used": False}
    a = bv.admit
    head = a.group_flow_models.get(gid)
    prompt = find_file(f"{spec.config_dir}/prompt.md")[1] if spec.config_dir else ""
    from ._cv import book_prompt_vars
    vars_at = find_file("config/groups/book_prompt.json")[0] or ("书名" if book_prompt_vars().get("book_desc") else "")
    llm = bool(a.group_flow_llm_model) and gid in a.group_flow_llm_groups and bool(prompt)
    return {"used": gid in a.group_flow, "small_model": find_file(f"config/groups/l2model/{gid}.json")[0] if head else "",
            "llm": llm and bool(vars_at), "llm_wanted": llm, "book_prompt": vars_at}


def _near_methods(bv: BookView, gid: str) -> list[dict]:
    """识字附带的近形方法（3b）：书配置挂了哪些、登记表许不许。"""
    out = []
    val, src, _ = origin(bv.layers, "glyph_near", "groups")
    allowed = set(bv.reg.handling_of(gid)["methods"])
    for name, spec in (val if isinstance(val, dict) else {}).items():
        try:
            hit = bv.reg.registry_group_of(name, spec) == gid
        except Exception:  # noqa: BLE001
            hit = False
        for m in sorted((spec or {}).get("methods") or {}) if hit else ():
            _, at, _ = origin(bv.layers, "glyph_near", "groups", name)
            out.append({"method": m, "from": at or src, "allowed": m in allowed})
    return out


RELEASE_CASES = ("机器首选同", "整理本同", "两者都同", "整理本空")
#: 文意放行的两条写入路：多数票（三票，``feedback.majority``）、两路（两个不同模型，``wenyi_batch``）
ROUTES = ("多数票", "两路")


def release_probe(bv: BookView, a: str, b: str) -> dict:
    """文意判得一致、高把握时放不放：按 ``RELEASE_CASES`` 各拿一格试算，直接过现行多数票 ``plan`` 与写入闸 ``check_event``（含 ``final_hold``），
    不另写判法。放行字＝机器首选（整理本是另一字）、＝整理本字（机器首选是另一字）、两者都＝、＝机器首选而整理本没字；候选总是这两个字。
    → {"group": 多数票授权组, "cells": {字: {情形: None 或 原因}}, "two": 同形，两路那条}，None＝会放。"""
    from .feedback import majority as M
    from .near_pairs import registry_variant_pairs
    from .release_write_guard import check_event
    gid = next((g for g, cs in M.GROUPS.items() if a in cs and b in cs), None)
    ctx = {"left": "試" * 10, "right": "算" * 10}
    out: dict = {"group": gid, "cells": {}, "two": {}}
    carve_of = lambda _v: bv.carve  # noqa: E731
    hold = M.final_hold(carve_of, registry_variant_pairs(), norm=bv.norm, ws=bv.id)
    for ch, other in ((a, b), (b, a)):
        three, two = {}, {}
        for label, machine, ref in zip(RELEASE_CASES, (ch, other, ch, ch), (other, ch, ch, None)):
            row = {"cell": f"{bv.vol}:1:1:1", "u": 1, "book": bv.vol, "book_id": bv.id, "group": gid, "machine": machine, "ref": ref, "cand": a + b, "ctx": ctx,
                   "ref_src": "chars" if ref else "empty", "trials": [{"char": ch, "conf": "high", "model": m} for m in ("claude-opus-5-6", "claude-sonnet-5-6", "claude-opus-5-6")]}
            ev = M.build_event(row, ch, {ch: 3}, batch="probe", seq=1, source_rev=None, release=True, norm=None, model="claude-opus-5-6")
            ev.payload.update(ref=ref or "", ref_src=row["ref_src"], book_id=bv.id)
            if gid is None:
                three[label] = "没有授权按多数票放的字组"
            else:
                ok, skipped = M.plan([row], {}, vision_reads={}, carve_of=carve_of, carve_book=bv.id)
                three[label] = check_event(ev, norm=bv.norm, hold=hold) if ok else skipped[0][1]
            ev.payload.update(basis="wenyi_2lu", routes=[{"char": ch, "conf": "high", "model": m} for m in ("claude-opus-5-6", "claude-sonnet-5-6")])
            two[label] = check_event(ev, norm=bv.norm, hold=hold)
        out["cells"][ch], out["two"][ch] = three, two
    return out


# ---------------------------------------------------------------- 一对字

def provisional_expiry() -> dict[str, dict]:
    """暂归一兜底表逐组的到期登记 {组 id: {to, by, basis, expires, …}}（cv ``config/provisional_expiry.json``）；旧 cv 没这个文件 → 空。"""
    from ._cv import near_registry_mod
    f = Path(near_registry_mod.REPO) / "config" / "provisional_expiry.json"
    return (json.loads(f.read_text(encoding="utf-8")).get("groups") or {}) if f.is_file() else {}


def clf_power(clf: dict, pk: str, top: str) -> str:
    """字形首位是 ``top`` 时，按对分类器凭 ``pk`` 这一对能做到哪步（同 cv ``pair_clf.decide`` 的定字条件）：
    ``改``＝可以改成另一字，``认``＝只能确认首位（首位还牵着别的对，别的对给不出这另一字），空串＝只留证据、不定字。"""
    rows = {k: t for k, t in clf["pairs"].items() if top in k and k not in clf["context"] and t != 0}
    if any(top in k for k in clf["context"]) or any(t not in (2, 3) for t in rows.values()):
        return ""                                    # 首位牵着归文意的对、或刻例不够的对：整格不定字
    allowed = clf["final"] and not clf["final_pairs"] or pk in clf["final_pairs"]
    if rows.get(pk) != 3 or not allowed:
        return ""
    return "改" if len(rows) == 1 else "认"


def resolve(bv: BookView, a: str, b: str) -> dict:
    """一对字在这本书里的最终判法。"""
    from ._cv import groups_registry_mod
    from . import book_policy
    if a == b or len(a) != 1 or len(b) != 1:
        raise ValueError(f"要给两个不同的字，收到 {a!r} {b!r}")
    gids = bv.groups_of(a, b)
    miss, warn = [], []
    out: dict = {"book": bv.id, "vol": bv.vol, "pair": a + b, "groups": gids}
    na, nb = bv.norm.map.get(a, a), bv.norm.map.get(b, b)
    out["codepoint"] = {"merged": na == nb, "to": na if na == nb else None}
    rel = next((bv.pair_rec(g, a, b) for g in gids if bv.pair_rec(g, a, b)), {})
    cls = (rel.get("dict") or {}).get("class")
    types = {bv.reg.get(g).type for g in gids}
    same = "variant" in types or cls == "same"
    out["relation"] = {"value": "同字异体" if same else ("不同的字" if gids else "没登记"), "class": cls, "from": REG_LAYER}
    if gids and "variant" in types and "near" in types:
        warn.append(f"同一对字在登记表里既算异体又算形近：{'、'.join(gids)}")
    pk = "".join(sorted((a, b)))
    mix = {g: e for g, e in bv.wenyi.items() if a in e["chars"] and b in e["chars"]}
    out["mixed"] = next(({"group": g, "value": e["wenyi_kind"], "from": f"{WENYI_LAYER}（{e['layer']}）", "human_page": e["human_page"]} for g, e in mix.items()), None)
    out["by_group"] = {}
    for g in gids:
        pv = groups_registry_mod.PROVISIONAL.get(g)
        rec = {"type": bv.reg.get(g).type, "handling": _handling(bv, g), "group_flow": _flow(bv, g), "context": _context_model(bv, g),
               "near_methods": _near_methods(bv, g), "provisional": None}
        if pv is not None:
            skip = g in (bv.admit.group_flow_provisional_skip or ())
            reg = provisional_expiry().get(g) or {}
            due = reg.get("expires")
            rec["provisional"] = {"to": pv.to, "active": not skip, "expires": due, "by": reg.get("by"), "basis": reg.get("basis"),
                                  "overdue": bool(due) and due < date.today().isoformat()}
            if not skip:
                if rec["provisional"]["overdue"]:
                    warn.append(f"{g} 组暂时统一放成「{pv.to}」已于 {due} 到期：该复核（续期、拆组或转真归一）")
        c = rec["context"]
        if c.get("used"):
            if c["llm_wanted"] and not c["book_prompt"]:
                miss.append(f"{g} 组的文意提问跳过：书层没写 book_title，也没有 config/groups/book_prompt.json")
            if not c["small_model"] and g in ("jys", "rm", "ry"):
                miss.append(f"{g} 组缺文意小模型 config/groups/l2model/{g}.json")
        for m in rec["near_methods"]:
            if not m["allowed"]:
                warn.append(f"{g} 组挂了登记表不许的方法 {m['method']}（{m['from']}），跑批时会跳过")
        out["by_group"][g] = rec
    clf = bv.clf()
    if clf is None:
        out["pair_clf"] = None
        miss.append("没配按对分类器（glyph_match.stages.pair）")
    else:
        tier = "context" if pk in clf["context"] else clf["pairs"].get(pk)
        out["pair_clf"] = {"model": clf["model_path"], "where": clf["where"], "from": clf["src"], "tier": tier,
                           "when_top": {t: clf_power(clf, pk, t) for t in (a, b)}}
        if not clf["where"]:
            miss.append(f"按对分类器文件找不到：{clf['model_path']}")
        elif tier is None and gids and not mix:
            miss.append("按对分类器里没有这一对")
        if tier not in (None, "context") and any(e["wenyi_kind"] == "mixed" for e in mix.values()):
            warn.append("这对只按文意判，按对分类器里却有字形判法")
    out["single_form"] = [c for c in (a, b) if c in (book_policy.behavior(bv.id).get("near.single_form") or "")]
    out["carved"] = b in bv.carve.get(a, ()) or a in bv.carve.get(b, ())
    with contextlib.redirect_stderr(io.StringIO()):      # 试算格会触发写入闸的提醒行，不是真事件，不打出来
        out["release"] = release_probe(bv, a, b)
    if out["release"]["group"]:
        w3, w2 = _when(out["release"]["cells"]) or "不放", _when(out["release"]["two"]) or "不放"
        if w3 != w2:
            warn.append(f"文意放行的两条写入路口径不同：多数票「{w3}」，两路「{w2}」")
    na_ = book_policy.behavior(bv.id).get("near_wenyi.no_apply")
    if na_:
        warn.append(f"near-wenyi 命令对这本书只出结果不写：{na_}")
    for k in ("group_flow_exclude", "group_flow"):
        warn += [w for w in lost_by_override(bv.layers, ADMIT, k) if any(w.split(" 写了 ")[1].startswith(g + "，") for g in gids)]
    out["verdict"] = verdict(out)
    out["missing"], out["warnings"] = list(dict.fromkeys(miss)), list(dict.fromkeys(warn))
    return out


def _when(cells: dict) -> str:
    """一条写入路的四种情形 → 一句话。"""
    free = {k: all(c[k] is None for c in cells.values()) for k in RELEASE_CASES}
    if not any(v is None for c in cells.values() for v in c.values()):
        return ""
    if all(free.values()):
        return "文意判出就放"
    if free["整理本同"] and free["两者都同"]:
        return "文意判的字与整理本不冲突才放" if free["整理本空"] else "文意判的字与整理本相同才放"
    if free["机器首选同"] and free["两者都同"]:
        return "文意判的字与机器首选相同才放"
    return "文意判的字与整理本、机器首选都相同才放" if free["两者都同"] else "文意只在个别情形放"


def verdict(r: dict) -> str:
    """一句话判法。只从 ``resolve`` 已算出的值归纳；文意以多数票那条路为准，没授权的看两路那条。"""
    if r["codepoint"]["merged"]:
        return f"本书统一写成「{r['codepoint']['to']}」，不必区分"
    pv = next((g["provisional"] for g in r["by_group"].values() if g["provisional"] and g["provisional"]["active"]), None)
    tail = f"（暂时统一放成「{pv['to']}」{'，' + pv['expires'] + ' 到期' if pv.get('expires') else ''}）" if pv else ""
    when = _when(r["release"]["cells"] if r["release"]["group"] else r["release"]["two"]) or "文意不放，留待审"
    head = ("只按文意判" if r["mixed"] and r["mixed"]["value"] == "mixed" else
            "按刻的是哪个形写" if r["relation"]["value"] == "同字异体" else "先看字形")
    one = f"；用户看图确认本书只写「{'」「'.join(r['single_form'])}」，整理本与库首位都是它就照写，不留空" if r.get("single_form") else ""
    return f"{head}；{when}{tail}{one}"


def table(bv: BookView, types: tuple = ("near", "variant")) -> list[dict]:
    """全部登记字对各解一遍（第四期统一标注用）。"""
    out, seen = [], set()
    for g in bv.reg.by_type(*types):
        cs = sorted(g.chars)
        for i, a in enumerate(cs):
            for b in cs[i + 1:]:
                if (a, b) not in seen:
                    seen.add((a, b))
                    out.append(resolve(bv, a, b))
    return out


# ---------------------------------------------------------------- 系列内共用文件一致

def shared_drift(files: dict[str, dict[str, str]], books=None) -> dict:
    """``{书: {路径: sha}}`` → {"diff": {路径: {sha: [书]}}, "absent": {路径: [缺它的书]}, "same": [路径]}。只看 ``SHARED_PREFIXES``；
    ``books``＝该有的书（缺省 ``files`` 里的），一个这类文件都没有的书也算缺。"""
    books = list(books or files)
    keep = {b: {p: s for p, s in (files.get(b) or {}).items() if p.startswith(SHARED_PREFIXES)} for b in books}
    out: dict = {"diff": {}, "absent": {}, "same": []}
    for p in sorted({p for fs in keep.values() for p in fs}):
        by: dict[str, list[str]] = {}
        for b in books:
            if p in keep[b]:
                by.setdefault(keep[b][p], []).append(b)
        lack = [b for b in books if p not in keep[b]]
        if len(by) > 1:
            out["diff"][p] = by
        if lack:
            out["absent"][p] = lack
        if len(by) == 1 and not lack:
            out["same"].append(p)
    return out


def central_shas(books: list[str], query: Callable | None = None) -> dict[str, dict[str, str]]:
    q = query or _query()
    return {b: dict(q("select src_path, sha256 from files where ws=? and src_path like 'config/groups/%'", [b])) for b in books}


def shared_books() -> dict[str, list[str]]:
    """{组名: [书 id]}：共用模型各存一份的书，登记在书性质 ``near.shared_models``（同系列其他书没配这些文件，加了会改它们的收尾指纹，
    所以名单要显式登记）。第三期把模型移到系列层后删。"""
    from . import book_policy
    out: dict[str, list[str]] = {}
    for b in book_policy.books_where("near.shared_models"):
        out.setdefault(book_policy.behavior(b)["near.shared_models"], []).append(b)
    return out


_BOOK_ID = re.compile(r"^9[0-9a-z]{9}$")


def book_id_of(book: str) -> str:
    """书名或书 id → 书 id；认不出 → KeyError。"""
    from . import book_policy
    if _BOOK_ID.match(book):
        return book
    nm = book_policy.names()
    if book in nm:
        return nm[book]
    raise KeyError(book)

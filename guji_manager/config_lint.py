# -*- coding: utf-8 -*-
"""配置体检：`guji config lint`（逐册配置静默无效／冗余的自查）与 `guji new-book check`（开书／首跑检查清单）。

起因（WYG 12-20 复盘 P0-H，前移清单第 7 行）：配置写了却**静默无效**，三本书各踩一遍——
  · 页开关行进了 `corpus/page_switches.jsonl`，但册 yaml 没写 `page_switches:`，开关一行也没生效；
  · `page_kinds: {roster_cols: …}` 没配 `params.row_segment.roster_em`，职名列字数不定，切分悄悄走偏；
  · 册 yaml 里抄了一份与组层同值的键，组一升版、册里的旧值反把新值压回去；
  · 册 `cv_version` 钉得比组要求的低，新键被当未知参数。
本模块只读：不改任何配置，也不依赖 cv 以外的东西。判定都是纯函数（入参是 `layers`：低→高的 [(层名, dict)]），
读文件的部分（册 yaml、组副本、页开关表）集中在 `load_vol` 里，单测靠合成 layers。

**零命中与没扫分开**：每条规则每册一定出一行，状态四选一——
  ok（扫了，零命中）／hit（命中 n 条）／skip（没扫，写原因，如组副本没拉）／na（不适用，如没有页开关行）。
退出码：0 无错误；1 有错误（hit 且级别 error）；2 一册都没读到。
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

#: 规则号 → (名称, 级别)
RULES = {
    "L1": ("页开关行已入库但册配置没声明 page_switches", "error"),
    "L2": ("页型缺必要参数", "error"),
    "L3": ("与下层同值的键（冗余，下层升版时会压回旧值）", "error"),
    "L3b": ("册层／基础层压了组层不同值的键", "info"),
    "L4": ("cv_version 低于组配置要求", "error"),
    "L5": ("period_prior 页级回拉会改到的页（主包估值偏离先验 >10%）没在 page_kinds.juanshou 点名", "error"),
}

#: 页型 → 必要参数：(页型所在的 page_kinds 键, 必须同写的 params 路径, 说明)。表可扩展。
REQUIRED_PARAMS = (
    ("roster_cols", ("params", "row_segment", "roster_em"), "职名列按整理本字数切，缺 roster_em 字数不定（脉经／汉书 03 起）"),
)
#: 键存在即须同写另一键（路径 → 路径）
COUPLED_KEYS = (
    (("period_prior",), ("params", "column_geometry", "period_prior_tol_kinds"),
     "period_prior 须同写 params.column_geometry.period_prior_tol_kinds（12-17 CV0：否则对全部页生效）"),
)
#: L3 不看的顶层键（身份、说明）
SKIP_TOP = frozenset({"meta", "groups", "notes", "note"})

_VER_RE = re.compile(r"(\d+(?:\.\d+)+)")
_CV_REQ_RE = re.compile(r"cv\s*(?:>=|≥)\s*(\d+(?:\.\d+)+)")


@dataclass
class Row:
    vol: str
    rule: str
    status: str            # ok / hit / skip / na
    n: int = 0
    note: str = ""
    items: list[str] = field(default_factory=list)
    allowed: bool = False          # 人看过、明确放行（--allow 清单）：仍列出，不计错误

    @property
    def level(self) -> str:
        return RULES[self.rule][1] if self.rule in RULES else "error"

    @property
    def is_error(self) -> bool:
        return self.status == "hit" and self.level == "error" and not self.allowed


def ver_tuple(v) -> tuple:
    """'0.11.28' / 'v0.11.28' → (0, 11, 28)；不认返回空元组。"""
    m = _VER_RE.search(str(v or ""))
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def group_cv_min(note_text: str) -> str | None:
    """从组配置的 meta.note／头注释里找「要 cv ≥X」；先找「要 cv≥」（明确要求），再退到任意 `cv≥X`，多处取最大。"""
    if not note_text:
        return None
    strict = re.findall(r"要\s*cv\s*(?:>=|≥)\s*(\d+(?:\.\d+)+)", note_text)
    pool = strict or _CV_REQ_RE.findall(note_text)
    if not pool:
        return None
    return ".".join(map(str, max(ver_tuple(x) for x in pool)))


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def flatten(d: dict, prefix: tuple = ()) -> dict[tuple, object]:
    """叶子展平：映射递归，列表／标量为叶；顶层 SKIP_TOP 不进。"""
    out: dict[tuple, object] = {}
    for k, v in (d or {}).items():
        if not prefix and k in SKIP_TOP:
            continue
        if isinstance(v, dict) and v:
            out.update(flatten(v, prefix + (k,)))
        else:
            out[prefix + (k,)] = v
    return out


def _get(d: dict, path: tuple):
    cur = d
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return cur


def _fmt(path: tuple) -> str:
    return ".".join(str(x) for x in path)


def merged(layers: list[tuple[str, dict]]) -> dict:
    d: dict = {}
    for _, ly in layers:
        d = deep_merge(d, ly or {})
    return d


# ───────────────────────── 规则 ─────────────────────────

def rule_l1(vol: str, eff: dict, switch_rows: int | None, file_ok: bool | None = None) -> Row:
    """L1：中心库页开关表里有本册的行，生效配置必须写 `page_switches:`（且指向的文件在）。"""
    if switch_rows is None:
        return Row(vol, "L1", "skip", note="没读到 corpus/page_switches.jsonl（没拉或不在数据目录）")
    declared = eff.get("page_switches")
    if not switch_rows:
        return Row(vol, "L1", "na", note="页开关表里没有本册的行" + ("（册配置已声明，文件空）" if declared else ""))
    if not declared:
        return Row(vol, "L1", "hit", 1, f"页开关表有 {switch_rows} 行本册开关，但生效配置没写 `page_switches:`——这些开关一行都没生效",
                   [f"在册 yaml 加 page_switches: page_switches.jsonl（现有 {switch_rows} 行）"])
    if file_ok is False:
        return Row(vol, "L1", "hit", 1, f"写了 page_switches: {declared}，但 corpus 下没有这个文件", [str(declared)])
    return Row(vol, "L1", "ok", note=f"{switch_rows} 行开关，已声明 {declared}")


def rule_l2(vol: str, layers: list[tuple[str, dict]]) -> Row:
    """L2：页型缺必要参数（按各层 page_kinds 与参数合并后的值查）。"""
    eff = merged(layers)
    from .page_kinds_of import kinds_of
    pk = kinds_of(eff)
    hits: list[str] = []
    checked = 0
    for kind, path, why in REQUIRED_PARAMS:
        if pk.get(kind):
            checked += 1
            if _get(eff, path) in (None, "", 0):
                hits.append(f"page_kinds.{kind} 已写，缺 {_fmt(path)}：{why}")
    for trig, need, why in COUPLED_KEYS:
        if _get(eff, trig) is not None:
            checked += 1
            if _get(eff, need) in (None, [], ""):
                hits.append(f"{_fmt(trig)} 已写，缺 {_fmt(need)}：{why}")
    if hits:
        return Row(vol, "L2", "hit", len(hits), "；".join(hits), hits)
    if not checked:
        return Row(vol, "L2", "na", note="没有需要配套参数的页型／键")
    return Row(vol, "L2", "ok", note=f"查了 {checked} 项配套，零命中")


def rule_l3(vol: str, layers: list[tuple[str, dict]]) -> tuple[Row, Row]:
    """L3：高层与其下各层合并值同值的叶子键（冗余）；L3b：册/基础层压了组层的不同值（信息）。"""
    same: list[str] = []
    diff: list[str] = []
    for i in range(1, len(layers)):
        name, ly = layers[i]
        if name == "运行覆盖":
            continue
        low = merged(layers[:i])
        for path, val in flatten(ly).items():
            if val is None:
                continue
            lv = _get(low, path)
            if lv is None:
                continue
            if lv == val:
                same.append(f"{name}：{_fmt(path)}＝{_short(val)}")
            elif not name.startswith("组 ") and any(n.startswith("组 ") and _get(l, path) is not None
                                                   for n, l in layers[:i]):
                diff.append(f"{name}：{_fmt(path)}＝{_short(val)}（压组层 {_short(lv)}）")
    r3 = (Row(vol, "L3", "hit", len(same), f"{len(same)} 个键与下层同值", same) if same
          else Row(vol, "L3", "ok", note=f"查了 {len(layers)} 层，零命中"))
    r3b = (Row(vol, "L3b", "hit", len(diff), f"{len(diff)} 个键压了组层的值", diff) if diff
           else Row(vol, "L3b", "ok", note="零命中"))
    return r3, r3b


def _short(v, n: int = 40) -> str:
    s = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
    return s if len(s) <= n else s[:n - 1] + "…"


def rule_l4(vol: str, eff: dict, group_cv: dict[str, str | None | bool]) -> Row:
    """L4：册／书 `cv_version` 不低于所用组配置要求的 cv。

    `group_cv`：{组层名: "0.11.28"（要求）| None（组没写要求）| False（组副本没拉，没扫）}。"""
    if not group_cv:
        return Row(vol, "L4", "na", note="没入配置组")
    pinned = eff.get("cv_version")
    notscanned = [n for n, v in group_cv.items() if v is False]
    if notscanned:
        return Row(vol, "L4", "skip", note=f"没扫：组副本没拉（{', '.join(notscanned)}）；`guji db pull` 后再查")
    need = {n: v for n, v in group_cv.items() if v}
    if not need:
        return Row(vol, "L4", "ok", note="组配置未写 cv 要求，零命中")
    if not pinned:
        return Row(vol, "L4", "skip", note=f"没扫：册／基础配置没钉 cv_version（组要求 {', '.join(f'{n} 要 ≥{v}' for n, v in need.items())}）")
    bad = [f"{n} 要 cv≥{v}，本册钉 {pinned}" for n, v in need.items() if ver_tuple(pinned) < ver_tuple(v)]
    if bad:
        return Row(vol, "L4", "hit", len(bad), "；".join(bad), bad)
    return Row(vol, "L4", "ok", note=f"cv_version {pinned} 满足 " + "、".join(f"{n}≥{v}" for n, v in need.items()))


def scan_period_deviation(products_vol: Path, prior: float, tol: float = 0.10) -> list[int] | None:
    """读本机主包 `<产物根>/<册>/cut_gate/p*.json`：页级周期估值（非先验兜底）偏离先验超 tol 的页号。没有 cut_gate 目录返回 None。"""
    d = products_vol / "cut_gate"
    if not d.is_dir():
        return None
    out: list[int] = []
    for f in sorted(d.glob("p*.json")):
        try:
            t = json.dumps(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
        m = re.search(r'"period": ([0-9.]+)', t)
        fp = re.search(r'"period_from_prior": (\w+)', t)
        if not m or (fp and fp.group(1) == "true"):
            continue
        if abs(float(m.group(1)) / prior - 1) > tol:
            try:
                out.append(int(f.stem[1:]))
            except ValueError:
                pass
    return out


def rule_l5(vol: str, eff: dict, deviating: list[int] | None) -> Row:
    """L5：`period_prior` 开着且 `period_prior_tol_kinds` 含 body 时，主包里页级周期估值偏离先验超 10% 的页会被回拉到先验
    （cut_gate period_from_prior）：卷末考證页／职名标题页因此槽号整体后移（后汉书 20 册 12-21）。这些页须在册 yaml
    `page_kinds.juanshou` 点名（cv period_tol_applies 对 juanshou 页不回拉），否则 P1 整册重放前就该拦住。

    `deviating`：本机主包扫出的偏离页；None＝没取主包（没扫，不当零命中）。"""
    prior = eff.get("period_prior")
    tol_kinds = _get(eff, ("params", "column_geometry", "period_prior_tol_kinds"))
    if not prior or not tol_kinds or "body" not in tol_kinds:
        return Row(vol, "L5", "na", note="没开 period_prior 回拉（或 tol_kinds 不含 body）")
    if deviating is None:
        return Row(vol, "L5", "skip", note="没扫：本机没有该册主包 cut_gate（先 `guji products pack fetch <册>`，再 lint）")
    named = set()
    from .page_kinds_of import kinds_of
    for x in (kinds_of(eff).get("juanshou") or []):
        try:
            named.add(int(x))
        except (TypeError, ValueError):
            pass
    miss = [p for p in deviating if p not in named]
    if miss:
        return Row(vol, "L5", "hit", len(miss), f"主包估值偏离先验 {prior:g} 超 10% 的页未点名 juanshou：{miss}", [str(p) for p in miss])
    return Row(vol, "L5", "ok", note=f"偏离页 {len(deviating)} 个，均已在 juanshou 点名")


def parse_allow(text: str) -> set[tuple[str, str]]:
    """`L1:02,L1:04-05,L3:*` 或每行一条（# 注释）→ {(规则, 册)}；册写 `*` 为该规则全册放行，`a-b` 为区间（数字册）。"""
    out: set[tuple[str, str]] = set()
    for tok in re.split(r"[,\s]+", re.sub(r"#.*", "", text or "")):
        if ":" not in tok:
            continue
        rule, _, v = tok.partition(":")
        rule = rule.strip().upper().replace("L3B", "L3b")
        if re.fullmatch(r"\d+-\d+", v):
            a, b = v.split("-")
            w = len(a)
            out |= {(rule, f"{n:0{w}d}") for n in range(int(a), int(b) + 1)}
        elif v:
            out.add((rule, v))
    return out


def apply_allow(rows: list[Row], allow: set[tuple[str, str]]) -> None:
    for r in rows:
        if r.status == "hit" and ((r.rule, r.vol) in allow or (r.rule, "*") in allow):
            r.allowed = True


def lint_vol(vol: str, layers: list[tuple[str, dict]], *, switch_rows: int | None = None,
             switch_file_ok: bool | None = None, group_cv: dict | None = None,
             deviating: list[int] | None = None) -> list[Row]:
    eff = merged(layers)
    r3, r3b = rule_l3(vol, layers)
    return [rule_l1(vol, eff, switch_rows, switch_file_ok), rule_l2(vol, layers), r3, r3b,
            rule_l4(vol, eff, group_cv or {}), rule_l5(vol, eff, deviating)]


# ───────────────────────── 读文件 ─────────────────────────

def data_dir(ws: Path | None) -> Path | None:
    from ._cv import data_root
    d = data_root(ws) if ws is not None else data_root()
    return Path(d) if d else None


def list_vols(books_dir: Path, only: list[str] | None = None) -> list[str]:
    vols = sorted(p.stem for p in books_dir.glob("*.yaml") if not p.stem.startswith("_"))
    if only:
        want = {v.lstrip("0") or "0" for v in only} | set(only)
        vols = [v for v in vols if v in want or (v.lstrip("0") or "0") in want]
    return vols


def switch_counts(corpus_dir: Path, book_id: str | None) -> dict[str, int] | None:
    """`corpus/page_switches.jsonl` → {册: 行数}；文件不存在返回 None（没扫）。行里 book 字段可写 '06' 或 '988g…/06'。"""
    p = corpus_dir / "page_switches.jsonl"
    if not p.is_file():
        return None
    out: dict[str, int] = {}
    for ln in p.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        try:
            b = str(json.loads(ln).get("book", ""))
        except ValueError:
            continue
        b = b.split("/")[-1]
        out[b] = out.get(b, 0) + 1
    return out


def group_requirement(layer_name: str) -> str | None | bool:
    """层名 '组 wenyuange@24' → 该组版本文件里的 cv 要求；副本没拉返回 False。"""
    from ._cv import group_config_path
    m = re.match(r"组\s+(\S+?)@(\d+)", layer_name)
    if not m:
        return None
    p = group_config_path(m.group(1), int(m.group(2)))
    if not p.is_file():
        return False
    txt = p.read_text(encoding="utf-8")
    head = "\n".join(ln for ln in txt.splitlines() if ln.lstrip().startswith("#"))
    meta_note = ""
    try:
        import yaml
        meta_note = str(((yaml.safe_load(txt) or {}).get("meta") or {}).get("note") or "")
    except Exception:
        pass
    return group_cv_min(meta_note + "\n" + head)


def load_vol(books_dir: Path, vol: str, sw: dict[str, int] | None, corpus_dir: Path):
    """读一册：返回 (layers 或 None, 错误, 页开关行数, 文件在不在, 组要求)。"""
    from ._cv import book_config_layers
    try:
        layers = book_config_layers(books_dir / f"{vol}.yaml", apply_override=False)
    except Exception as e:     # 组副本没拉、旧语法等：配置读不到就是没扫
        return None, f"{type(e).__name__}: {e}", None, None, {}
    n = None if sw is None else sw.get(vol, sw.get(vol.lstrip("0") or "0", 0))
    decl = merged(layers).get("page_switches")
    file_ok = None if not decl else (corpus_dir / str(decl)).is_file()
    gc = {nm: group_requirement(nm) for nm, _ in layers if nm.startswith("组 ")}
    return layers, "", n, file_ok, gc


def run_lint(ws: Path | None, vols: list[str] | None = None) -> tuple[list[Row], list[str], list[str]]:
    """跑全册：返回 (行, 读到的册, 读不到的册:原因)。"""
    d = data_dir(ws)
    if d is None or not (d / "books").is_dir():
        return [], [], ["没有工作区／数据目录（设 GUJI_WORKSPACE 或加 -w，并 `guji db pull`）"]
    books = d / "books"
    corpus = d / "corpus"
    sw = switch_counts(corpus, None)
    rows: list[Row] = []
    seen: list[str] = []
    bad: list[str] = []
    for v in list_vols(books, vols):
        layers, err, n, fok, gc = load_vol(books, v, sw, corpus)
        if layers is None:
            bad.append(f"{v}: {err}")
            for r in RULES:
                rows.append(Row(v, r, "skip", note=f"没扫：配置读不到（{err[:80]}）"))
            continue
        seen.append(v)
        dev = None
        prior = merged(layers).get("period_prior")
        if prior and ws is not None:
            dev = scan_period_deviation(Path(ws) / "products" / v, float(prior))
        rows += lint_vol(v, layers, switch_rows=n, switch_file_ok=fok, group_cv=gc, deviating=dev)
    return rows, seen, bad


# ───────────────────────── 开书／首跑检查清单 ─────────────────────────

DEFAULT_GROUP_MIN = "wenyuange@24"
DEFAULT_CV_MIN = "0.11.28"


@dataclass
class Check:
    name: str
    status: str            # pass / fail / skip
    note: str = ""


def new_book_checks(layers: list[tuple[str, dict]], *, group_min: str = DEFAULT_GROUP_MIN, cv_min: str = DEFAULT_CV_MIN,
                    pins_file_exists: bool | None = None, ws_borrow: list | None = None,
                    lint_errors: int | None = None) -> list[Check]:
    """开书／首跑清单（纯函数）。ws_borrow＝workspace.yaml 的 glyph_lib.borrow（None＝没读到）。"""
    eff = merged(layers)
    out: list[Check] = []
    gname, _, gver = group_min.partition("@")
    gref = ((eff.get("groups") or {}).get("config")) if isinstance(eff.get("groups"), dict) else None
    if not gref:
        out.append(Check("组配置已钉", "fail", f"基础配置没写 groups.config（应 ≥{group_min}）"))
    else:
        nm, _, ver = str(gref).partition("@")
        if nm != gname:
            out.append(Check("组配置已钉", "fail", f"钉的是 {gref}，本清单按 {group_min} 查；换组请 --group-min"))
        elif (int(ver.lstrip("v") or 0) if ver.lstrip("v").isdigit() else 0) < int(gver):
            out.append(Check("组配置已钉", "fail", f"钉 {gref} 低于 {group_min}（新书首跑默认带上已验证的修复）"))
        else:
            out.append(Check("组配置已钉", "pass", f"{gref} ≥ {group_min}"))
    cv = eff.get("cv_version")
    if not cv:
        out.append(Check("cv_version 已钉", "fail", f"没钉 cv_version（应 ≥{cv_min}）"))
    elif ver_tuple(cv) < ver_tuple(cv_min):
        out.append(Check("cv_version 已钉", "fail", f"钉 {cv} 低于 {cv_min}"))
    else:
        out.append(Check("cv_version 已钉", "pass", f"{cv} ≥ {cv_min}"))
    refs = eff.get("references")
    if not refs:
        out.append(Check("参校本逐页钉位 page_pins", "skip", "没写 references（无参校本）"))
    else:
        pp = _get(eff, ("params", "align_ref", "page_pins"))
        if not pp:
            out.append(Check("参校本逐页钉位 page_pins", "fail", "有 references 但没声明 params.align_ref.page_pins（对位错行主因，汉书 7078 个半叶头钉法）"))
        elif pins_file_exists is False:
            out.append(Check("参校本逐页钉位 page_pins", "fail", f"声明了 {pp}，corpus 下没有该文件（没拉的话先 guji db pull）"))
        else:
            out.append(Check("参校本逐页钉位 page_pins", "pass" if pins_file_exists else "skip",
                             f"{pp}" + ("" if pins_file_exists else "（没读到 corpus 目录，文件在不在没查）")))
    gl = ((eff.get("groups") or {}).get("glyph")) if isinstance(eff.get("groups"), dict) else None
    if gl:
        pinned = bool(eff.get("glyph_pin") or eff.get("pin"))
        borrow = bool(ws_borrow)
        if not pinned and ws_borrow is None:
            out.append(Check("借库已定", "skip", f"groups.glyph={gl}；没读到 workspace.yaml（-w 指书仓），glyph_pin 也没钉，借库没法核对"))
        elif pinned or borrow:
            out.append(Check("借库已定", "pass", f"groups.glyph={gl}" + ("，glyph_pin 已钉" if pinned else "，workspace.yaml 写了 glyph_lib.borrow")))
        else:
            out.append(Check("借库已定", "fail", f"groups.glyph={gl}，但没钉 glyph_pin／没写 glyph_lib.borrow（借库一变 glyph_match 整步过期，首跑前定死）"))
    else:
        out.append(Check("借库已定", "fail", "没写 groups.glyph（要借字形库的书首跑前必须定）；确实不借请在开书经验里写明"))
    out.append(Check("page_switches 已声明", "pass" if eff.get("page_switches") else "skip",
                     str(eff.get("page_switches") or "未声明（没用页级开关可忽略；有开关行时 config lint L1 会报错）")))
    if lint_errors is None:
        out.append(Check("config lint 无错误", "skip", "没跑"))
    else:
        out.append(Check("config lint 无错误", "pass" if lint_errors == 0 else "fail", f"{lint_errors} 条错误"))
    return out


# ───────────────────────── 渲染 ─────────────────────────

_MARK = {"ok": "零命中", "hit": "命中", "skip": "没扫", "na": "不适用"}


def _vol_span(vols: list[str]) -> str:
    """['01','02','03','07'] → '01–03、07'（册号全是数字时压成区间）。"""
    if len(vols) > 1 and all(v.isdigit() for v in vols):
        ns = sorted(int(v) for v in vols)
        w = max(len(v) for v in vols)
        spans, a, b = [], ns[0], ns[0]
        for n in ns[1:]:
            if n == b + 1:
                b = n
                continue
            spans.append((a, b))
            a = b = n
        spans.append((a, b))
        return "、".join(f"{a:0{w}d}" if a == b else f"{a:0{w}d}–{b:0{w}d}" for a, b in spans)
    return "、".join(vols)


def render_lint(rows: list[Row], seen: list[str], bad: list[str]) -> str:
    out = [f"# config lint：读到 {len(seen)} 册" + (f"，读不到 {len(bad)} 册" if bad else ""), ""]
    out.append("| 规则 | 零命中 | 命中 | 没扫 | 不适用 |")
    out.append("|---|---|---|---|---|")
    for r in RULES:
        c = {k: sum(1 for x in rows if x.rule == r and x.status == k) for k in _MARK}
        out.append(f"| {r} {RULES[r][0]}（{RULES[r][1]}） | {c['ok']} | {c['hit']} | {c['skip']} | {c['na']} |")
    out.append("")
    # 同一规则、同样内容的命中（常见于基础配置层，整书一份）合并成「册 a、b、c 同」一条，免得 53 册刷 53 遍
    groups: dict[tuple, list[Row]] = {}
    for x in rows:
        if x.status in ("hit", "skip"):
            groups.setdefault((x.rule, x.status, x.note if x.status == "skip" else "", tuple(x.items), x.allowed), []).append(x)
    for (rule, status, _, items, _al), xs in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[1][0].vol)):
        vols = _vol_span([x.vol for x in xs])
        tag = "，已放行" if all(x.allowed for x in xs) else ""
        out.append(f"- {rule} {_MARK[status]}{tag}（册 {vols}）：{xs[0].note}")
        if status == "hit":
            for it in items[:6]:
                out.append(f"    · {it}")
            if len(items) > 6:
                out.append(f"    · …另 {len(items) - 6} 条")
    nerr = sum(1 for x in rows if x.is_error)
    out.append("")
    out.append(f"错误级命中 {nerr} 项" + ("，退出 1" if nerr else "，无错误"))
    return "\n".join(out)


def render_checks(vol: str, checks: list[Check]) -> str:
    sym = {"pass": "✓", "fail": "✗", "skip": "－"}
    return "\n".join([f"册 {vol}"] + [f"  {sym[c.status]} {c.name}：{c.note}" for c in checks])

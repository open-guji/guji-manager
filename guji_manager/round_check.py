"""收轮检查（`guji round-check`，任务库单型 `roundcheck`；A31 2026-11-20，QTW 要，口径照 QTW 收轮脚本
ai-team `domain/CV/新书登记/全唐文/收轮脚本/`：tot.py、cls36.py、gate3.sh）。

一轮跑完、标 main 之前每册要做的只读检查，一条命令跑完（原来各书在自己容器里手跑，45 册约 1.5 小时，容器一重启就断）：

  1. 取对照包（`--main`，缺省 ★main）、候选包（`--pack`）各到 <out>/_m、<out>/_c（`pack fetch --to`，不动工作区产物）
  2. 两份各 `guji seg check`（同页范围、同开关；缺省 `--no-defect`，书级可开）→ seg-main/、seg-new/
  3. `guji seg gate seg-new --base seg-main [--ledger 台账 --book 书名] [--nonbody-yaml 册 yaml]` → seg-gate/（gate.md、gate.json、切分未定.tsv）；
     册配置 page_kinds 声明的非正文页（roster／table／cover）上的结构列不挡（12-14）；
     换图页（两包 `_raw_index.json` 原图 sha 不同：重拆页／换图源）对照包不查（旧几何对新图再生不出列图），
     闸收 `--resourced`：结构列不算回退、页级错照挡（12-14，后汉书 21／22／28 重拆页）
  4. `guji products diff`（候选对 main）→ diff/（report.md、summary.json 里的翻转数）
  5. `guji seg premain <册> --products <候选>` [--allow 放行.tsv] → premain.tsv（同一份放行清单也给第 3 步的闸：册页列写死的回退列算「看图放行」）
  6. 候选包待审格（seed_admit `admit` 假且 `channel` 不是 excluded，同 QTW tot.py）：
       - 按四层分层（同 QTW cls36.py，判序与阈值书级可配，见 `LayerConfig`）→ layers.tsv（逐格）
       - 按 `pending_reason` 计数（同出单判法 `review/reasons`）→ pending_by_reason.tsv
  7. 空跑检查：候选包与 main 各步产物 manifest 一字不差（存包前一页都没重跑、旧包换名）→ 不能标 main
  8. summary.json：以上各项的结论与数，外加可复现用的中心库 rev、字形库刻例数指纹
  9. `--body`（缺省关）：按册配置 `page_kinds` 扣掉非正文页（roster 职名、table 表格、cover 书衣），
     另出正文口径 `pending_body`（正文格、正文待审、正文放行率、扣掉的页）；缺省口径 `pending` 一字不变（GM1／GM2 12-03，Book 定）
  10. cells.tsv：逐格待审表，列与 `pending-stats` 的 cells.tsv 同名同义（vol、cell、pending_reason、key、conc、ref、top、tok…），
     `guji start suggest --cells` 直接吃包口径（GM1 G1，Book 12-04 定）；开了 `--body` 时 kind 列标出非正文页
  11. pages.tsv：页级体检（前移登记 F-GM4-1206f，GM2 12-07）：页内正文待审 ≥5 格的页，按格数排；summary.json `dense_pages`
     记页数、格数。出 v0.1 前这些页整页回 2b 切分／1d 对位复核，别逐格送审

只读：不推库、不标 main、不存包。

    guji round-check 046 -w <书仓> --pack <候选包> [--main main] --ledger auto --ledger-book 全唐文 --out rc/046

退出码：0 全过；3 gate 挡或 premain 有命中（`--job` 时一律 0，结论看 summary.json）；其它是出错。
任务库单型见 `jobs/spec.py`（kind=roundcheck）：交单时台账从 ai-team main 取最新版随单带上，执行机不用连 ai-team。
`--collect <任务号段>`：把任务库里一批 roundcheck 单的结果收成一份汇总 tsv。
"""
from __future__ import annotations
from .products_io import decide_pages, is_decide_step, layer_strict

import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

LAYERS = ("1 切分", "2 库缺样本", "3 形近字组", "4 其余")


# ── 四层分层（QTW cls36.py）──
@dataclass
class LayerConfig:
    """书级可配（workspace.yaml 的 `round_check:` 段）。缺省＝QTW cls36（全唐文 11-20）。

    order      判序，先中先归；元素是 seg（1 切分）、group（3 形近字组）、lib（2 库缺样本），都不中归 4 其余
    cov_min    glyph_match 首位候选分低于它算切分（有候选时）
    lib_min    本书字形库刻例数低于它算库缺样本
    seg_defect seg check 跑不跑同字对照切坏检测（慢，要读全册字块；QTW 缺省关）"""
    order: list[str] = field(default_factory=lambda: ["seg", "group", "lib"])
    cov_min: float = 0.90
    lib_min: int = 5
    seg_defect: bool = False

    @classmethod
    def from_ws(cls, ws: str | Path | None, overrides: dict | None = None) -> "LayerConfig":
        """工作区 workspace.yaml 的 `round_check:` 段，再叠 ``overrides``（单子带的 ``roundcheck.config``、命令行 ``--set``）。

        注意：执行机准备时 `guji db pull` 会用**中心库**的 workspace.yaml 覆盖书仓检出里的那份，
        所以执行机上读到的是中心库版本；只改书仓不推库不生效（史記 #5968，11-20）。"""
        try:
            import yaml
            d = (yaml.safe_load((Path(ws) / "workspace.yaml").read_text(encoding="utf-8")) or {}).get("round_check") or {}
        except Exception:  # noqa: BLE001 —— 没有或写坏了照缺省跑，summary 里记着用的是什么
            d = {}
        if not isinstance(d, dict):
            d = {}
        try:
            d = parse_config(d)
        except ValueError:
            d = {k: v for k, v in d.items() if _try_parse(k, v)}
        return cls.from_dict({**d, **parse_config(overrides or {})})

    @classmethod
    def from_dict(cls, d: dict) -> "LayerConfig":
        c = cls()
        for k, v in parse_config(d).items():
            setattr(c, k, v)
        return c

    def as_dict(self) -> dict:
        return {"order": self.order, "cov_min": self.cov_min, "lib_min": self.lib_min, "seg_defect": self.seg_defect}


CONFIG_KEYS = ("order", "cov_min", "lib_min", "seg_defect")


def parse_config(d: dict) -> dict:
    """校验、规整分层配置（workspace.yaml `round_check:`、单子 `roundcheck.config`、`--set` 共用）；不认识的键、坏值报 ValueError。"""
    if not isinstance(d, dict):
        raise ValueError("round_check 配置要是对象")
    bad = set(d) - set(CONFIG_KEYS)
    if bad:
        raise ValueError(f"round_check 配置只认 {', '.join(CONFIG_KEYS)}（不认 {', '.join(sorted(bad))}）")
    out: dict = {}
    for k, v in d.items():
        if v is None:
            continue
        if k == "order":
            if isinstance(v, str):
                v = [x.strip() for x in v.split(",") if x.strip()]
            if not (isinstance(v, list) and v and set(map(str, v)) <= {"seg", "group", "lib"} and len(set(v)) == len(v)):
                raise ValueError(f"order 是 seg／group／lib 的排列：{v!r}")
            out[k] = [str(x) for x in v]
        elif k == "cov_min":
            try:
                out[k] = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"cov_min 要是数：{v!r}") from None
            if not 0 <= out[k] <= 1:
                raise ValueError(f"cov_min 在 0–1：{v!r}")
        elif k == "lib_min":
            if isinstance(v, bool) or not str(v).strip().isdigit():
                raise ValueError(f"lib_min 要是非负整数：{v!r}")
            out[k] = int(v)
        elif k == "seg_defect":
            if isinstance(v, bool):
                out[k] = v
            elif str(v).strip().lower() in ("1", "true", "yes", "on"):
                out[k] = True
            elif str(v).strip().lower() in ("0", "false", "no", "off"):
                out[k] = False
            else:
                raise ValueError(f"seg_defect 要是 true／false：{v!r}")
    return out


def _try_parse(k, v) -> bool:
    try:
        parse_config({k: v})
        return True
    except ValueError:
        return False


def parse_sets(items: list[str] | None) -> dict:
    """命令行 ``--set KEY=VAL``（可多次）→ 规整后的配置。"""
    d = {}
    for it in items or []:
        k, eq, v = it.partition("=")
        if not eq:
            raise ValueError(f"--set 要写成 KEY=VAL：{it!r}")
        d[k.strip()] = v.strip()
    return parse_config(d)


_NAME = {"seg": "1 切分", "group": "3 形近字组", "lib": "2 库缺样本"}


def classify(f: dict, cfg: LayerConfig, group_chars: frozenset, near_form: frozenset, lib: Counter) -> str:
    """一格的事实 `f`（ref、top、cov、has_cands、r5、doubts、channel）→ 层。"""
    ds, ref, top, b = f["doubts"], f["ref"], f["top"], (f["r5"][0] if f["r5"] else "")
    tests = {
        "seg": lambda: "occluded" in ds or f["channel"] == "seal" or (f["has_cands"] and f["cov"] < cfg.cov_min),
        "group": lambda: (ref in group_chars or top in group_chars or b in group_chars or ref in near_form
                          or "near_form" in ds),
        "lib": lambda: lib[b or ref] < cfg.lib_min or lib[ref] < cfg.lib_min or not f["has_cands"],
    }
    for k in cfg.order:
        if tests[k]():
            return _NAME[k]
    return "4 其余"


def _layer(root: Path, step: str):
    return (d for _f, d in _layer_files(root, step))


def _layer_files(root: Path, step: str):
    """(页文件, 该步内容)；读不了的页跳过。"""
    files = decide_pages(root) if is_decide_step(step) else sorted((root / step).glob("p*.json"))
    for f in files:
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
            yield f, (layer_strict(doc) if is_decide_step(step) else doc[step])
        except (OSError, ValueError, KeyError):
            continue


def _align_layer(root: Path):
    """align_ref 各页（改用备选切法的列换成 alt_draft 那份，见 alt_cut.align_ref_alt）。"""
    from .alt_cut import align_ref_alt
    for f in sorted((root / "align_ref").glob("p*.json")):
        d = align_ref_alt(root, f.name)
        if d:
            yield d


def _top(cd: list) -> tuple[str, float]:
    if not cd:
        return "", 0.0
    x = cd[0]
    if isinstance(x, (list, tuple)):
        return str(x[0]), float(x[1])
    if isinstance(x, dict):
        return str(x.get("char", "")), float(x.get("score", x.get("cov", 0)) or 0)
    return str(x), 0.0


def pending_facts(products: Path, book: str) -> tuple[int, dict[str, dict]]:
    """(全册非 excluded 格数, {格号: 事实})；待审＝seed_admit `admit` 假且 `channel` 不是 excluded（同 QTW tot.py）。"""
    from .alt_cut import glyph_match_columns
    root = Path(products) / book
    n, pend = 0, {}
    for sa in _layer(root, "seed_admit"):
        for col in sa.get("columns") or []:
            for c in col.get("chars") or []:
                if c.get("channel") == "excluded":
                    continue
                n += 1
                if not c.get("admit"):
                    pend[c["id"]] = {"char": c.get("char") or "", "channel": c.get("channel"),
                                     "doubts": " ".join(map(str, c.get("doubts") or []))}
    r5, gm, al = {}, {}, {}
    for d in _layer(root, "rare_candidates"):
        for col in d.get("columns") or []:
            for c in col.get("chars") or []:
                if c.get("id") in pend and c.get("candidates"):
                    r5[c["id"]] = [x["char"] for x in c["candidates"][:3]]
    for f, d in _layer_files(root, "glyph_match"):
        for col in glyph_match_columns(d, root, int(f.stem[1:])):       # 备选切法列取那一份，读主切法会取到同号的邻格
            for c in col.get("chars") or []:
                if c.get("id") in pend:
                    gm[c["id"]] = c.get("candidates") or []
    for d in _align_layer(root):
        from .ref_read import ref_chars
        for _id, _ch in ref_chars(d).items():
            if _id in pend:
                al[_id] = _ch
    out = {}
    for i, p in pend.items():
        cd = gm.get(i) or []
        top, cov = _top(cd)
        out[i] = {"ref": al.get(i, p["char"]), "top": top, "cov": cov, "has_cands": bool(cd), "r5": r5.get(i) or [],
                  "doubts": p["doubts"], "channel": p["channel"]}
    return n, out


def _cells(root: Path) -> dict[str, dict]:
    """seed_admit 每格 {char, admit, channel, unbound(绑丢的人裁状态)}。"""
    out = {}
    for sa in _layer(root, "seed_admit"):
        for col in sa.get("columns") or []:
            for c in col.get("chars") or []:
                hu = (c.get("evidence") or {}).get("human_unbound") or {}
                out[c["id"]] = {"char": c.get("char") or "", "admit": bool(c.get("admit")), "channel": c.get("channel") or "",
                                "unbound": hu.get("status") if (hu or "human_unbound" in map(str, c.get("doubts") or [])) else None,
                                "hchar": hu.get("char") or ""}
    return out


def _refs(root: Path, ids: set[str]) -> dict[str, str]:
    out = {}
    for d in _align_layer(root):
        from .ref_read import ref_chars
        for _id, _ch in ref_chars(d).items():
            if _id in ids:
                out[_id] = _ch
    return out


def human_and_admit_changes(pm: Path, pc: Path, book: str) -> tuple[list[dict], list[dict]]:
    """两张表（11-20 痛点 K5／K6，殿本 PUA 线）：
    - 人裁掉格：候选包里 human_unbound（人裁绑不上：unanchored／被撤下标记作废…）而 main 里没有的格；
    - 放行字变：main、候选都放行、字不同；旧字有人裁（main 走 human 通道）或＝参校本的标「可疑」——新代码把对的字改错的多在这类。"""
    m, c = _cells(Path(pm) / book), _cells(Path(pc) / book)
    lost = [{"cell": i, "人裁字": v["hchar"], "状态": v["unbound"] or "?", "现字": v["char"], "放行": int(v["admit"])}
            for i, v in sorted(c.items()) if v["unbound"] and not (m.get(i) or {}).get("unbound")]
    ch = [i for i, v in c.items() if v["admit"] and (m.get(i) or {}).get("admit") and m[i]["char"] != v["char"]]
    ref = _refs(Path(pc) / book, set(ch))
    rows = []
    for i in sorted(ch):
        old, new = m[i], c[i]
        why = "旧字是人裁" if old["channel"].startswith("human") else ("旧字＝参校本" if ref.get(i) and ref[i] == old["char"] else "")
        rows.append({"cell": i, "旧字": old["char"], "新字": new["char"], "旧通道": old["channel"], "新通道": new["channel"],
                     "参校本": ref.get(i, ""), "可疑": why})
    return lost, rows


def lib_counter(path: Path | None) -> tuple[Counter, dict]:
    """本书字形库每字刻例数（glyph_store/exemplars.jsonl）＋指纹（行数、sha256 前 12 位，可复现用）。"""
    lib: Counter = Counter()
    if not path or not Path(path).is_file():
        return lib, {"path": str(path) if path else None, "rows": 0, "sha": None}
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for ln in fh:
            h.update(ln)
            if ln.strip():
                try:
                    lib[json.loads(ln)["char"]] += 1
                except (ValueError, KeyError):
                    pass
    return lib, {"path": str(path), "rows": sum(lib.values()), "sha": h.hexdigest()[:12]}


def selfcheck_state() -> dict:
    """库自检（4c）做过没有、是不是晚于最近一次入库：拿体检结果 summary.json 记的库指纹 `db_fp` 对当前本书库指纹。
    只提示不挡（Book 12-05 全唐文人审前移③）。state：none（没做过）｜fresh｜stale（体检后库又变了）｜unknown（读不到库）。"""
    try:
        from ._cv import clustering_glyph_selfcheck as G
        from ._cv import glyph_db_path
        db = Path(glyph_db_path())
        meta, _rows = G.load_findings()
        if not meta:
            return {"state": "none"}
        if not db.is_file():
            return {"state": "unknown", "created_at": meta.get("created_at")}
        cur = G._fingerprint(G.library_rows(db))
        rec = meta.get("db_fp")
        return {"state": "fresh" if rec and rec == cur else "stale", "created_at": meta.get("created_at"),
                "db_fp": rec, "now_fp": cur}
    except Exception as e:  # noqa: BLE001 —— 附带提示，算不出不挡收轮
        return {"state": "unknown", "error": f"{type(e).__name__}: {e}"[:200]}


def _cv_sets() -> tuple[frozenset, frozenset]:
    from ._cv import NEAR_FORM_CHARS, groups_registry
    return (frozenset(c for g in groups_registry.GROUPS.values() for c in g.members), frozenset(NEAR_FORM_CHARS))


def layer_rows(facts: dict[str, dict], cfg: LayerConfig, lib: Counter, sets=None) -> list[dict]:
    g, nf = sets or _cv_sets()
    rows = []
    for i, f in facts.items():
        rows.append({"cell": i, "层": classify(f, cfg, g, nf, lib), "参校本": f["ref"], "库首位": f["top"],
                     "cov": round(f["cov"], 3), "5b前三": "".join(f["r5"]),
                     "库例数": lib[(f["r5"][0] if f["r5"] else "") or f["ref"]], "疑问": f["doubts"][:80]})
    return rows


def _book_yaml(book: str, yaml_path: Path | None = None) -> Path | None:
    """册 yaml 路径（缺省工作区 `books/<册>.yaml`）；找不到返回 None（gate 就不扣非正文页）。"""
    if yaml_path is not None:
        return yaml_path if Path(yaml_path).exists() else None
    try:
        from ._cv import books_dir
        bd = books_dir()
    except Exception:  # noqa: BLE001 —— 读不到工作区就不扣
        return None
    f = Path(bd) / f"{book}.yaml" if bd is not None else None
    return f if f is not None and f.exists() else None


# ── 正文口径（--body）──
def nonbody_pages(book: str, yaml_path: Path | None = None) -> tuple[dict[str, str], str]:
    """册配置的非正文页 {页号(不带前导 0): 页型} 与出处。缺省读工作区 `books/<册>.yaml`（`guji db sync` 拉下的那份）。"""
    from .pending_stats import nonbody_of_yaml
    if yaml_path is None:
        from ._cv import books_dir
        bd = books_dir()
        if bd is None:
            raise FileNotFoundError("没设 GUJI_WORKSPACE，找不到册配置")
        yaml_path = Path(bd) / f"{book}.yaml"
    nb = nonbody_of_yaml(Path(yaml_path).read_text(encoding="utf-8"))
    return {str(int(k)): v for k, v in nb.items()}, str(yaml_path)


def body_counts(products: Path, book: str, nonbody: dict[str, str]) -> dict:
    """扣掉非正文页后的正文格数、正文待审数（口径同 `pending_facts`：非 excluded 格；待审＝admit 假）。"""
    root = Path(products) / book
    cells = pend = nb_cells = nb_pend = 0
    pages: set[str] = set()
    for sa in _layer(root, "seed_admit"):
        for col in sa.get("columns") or []:
            for c in col.get("chars") or []:
                if c.get("channel") == "excluded":
                    continue
                parts = str(c.get("id", "")).split(":")
                pg = str(int(parts[1])) if len(parts) > 1 and parts[1].isdigit() else None
                p = not c.get("admit")
                if pg in nonbody:
                    nb_cells += 1
                    nb_pend += p
                    pages.add(pg)
                else:
                    cells += 1
                    pend += p
    rate = round(1 - pend / cells, 6) if cells else None
    return {"cells": cells, "total": pend, "pass_rate": rate, "nonbody_cells": nb_cells, "nonbody_pending": nb_pend,
            "nonbody_pages": sorted(pages, key=int)}


def cover_lost(pm: Path, pc: Path, book: str, nonbody: dict[str, str]) -> list[dict]:
    """册配置 cover 名单页（书衣）：main 包里该页有放行字、候选新包该页 0 格＝新包把正文页当书衣丢了（三国志 P1 12-22）。
    返回 [{页, main格, main放行, 候选格}]，空表＝没有。只看 cover（roster／table 本来就是另一套切法，格数不同不奇怪）。"""
    pages = {k for k, v in nonbody.items() if v == "cover"}
    if not pages:
        return []

    def count(root: Path) -> dict[str, list[int]]:
        out: dict[str, list[int]] = {}
        for sa in _layer(Path(root) / book, "seed_admit"):
            for col in sa.get("columns") or []:
                for c in col.get("chars") or []:
                    parts = str(c.get("id", "")).split(":")
                    pg = str(int(parts[1])) if len(parts) > 1 and parts[1].isdigit() else None
                    if pg in pages:
                        n = out.setdefault(pg, [0, 0])
                        n[0] += 1
                        n[1] += bool(c.get("admit"))
        return out
    m, c = count(pm), count(pc)
    return [{"页": int(pg), "main格": m[pg][0], "main放行": m[pg][1], "候选格": c.get(pg, [0, 0])[0]}
            for pg in sorted(m, key=int) if m[pg][1] and not c.get(pg, [0, 0])[0]]


# ── pending_reason 计数 ──
def reason_map(products: Path, book: str, ids: list[str]) -> dict[str, tuple]:
    """这些待审格按出单判法（`review/reasons.reasons_for_pending`，带本机字形库算刻例数）→ {带册号的格号: (原因, 细节)}。"""
    from .review import reasons as R
    try:
        from ._cv import glyph_db_path
        gdb = glyph_db_path()
    except Exception:  # noqa: BLE001 —— 没有工作区字形库就不判「刻例太少」
        gdb = None
    doc = {"cells": [{"cell": _full(book, i)} for i in ids]}
    got = R.reasons_for_pending(doc, products, book, glyph_db=gdb, suspect=False)
    return {x["cell"]: got.get(x["cell"], (R.R.UNKNOWN, "")) for x in doc["cells"]}


def _full(book: str, i: str) -> str:
    return i if i.startswith(f"{book}:") else f"{book}:{i}"


def reason_counts(products: Path, book: str, ids: list[str], got: dict | None = None) -> list[dict]:
    """这些待审格的 pending_reason 计数（`got` 是已算好的 `reason_map`，不给就现算）。"""
    from .review.pending_reason import specs
    got = got if got is not None else reason_map(products, book, ids)
    n = Counter(got[_full(book, i)][0] for i in ids)
    sp = specs()
    return [{"码": sp[r].code, "pending_reason": r.value, "格数": k} for r, k in sorted(n.items(), key=lambda kv: sp[kv[0]].code)]


#: 逐格表的列，与 `guji feedback pending-stats` 的 cells.tsv 同名同义（GM1 G1 方案，Book 12-04 定），
#: `guji start suggest --cells` 可以直接吃包口径。
CELL_COLS = ["vol", "cell", "u", "pending_reason", "big", "sub", "key", "owner", "fix", "conc", "cause", "kind", "ref", "top",
             "tok", "detail", "reason_kind"]


def exit_4a(by_reason: list[dict] | None) -> dict | None:
    """4a 完成三数（用户 12-13 定：C01 与 unknown 清零、每码有落点）：C01 格数、unknown 格数、无落点码的格数。
    无落点＝该码在 pending_reasons.yaml 的 `next` 为空或已停用。`by_reason`＝`reason_counts` 的行；没算成（None）→ None。"""
    if by_reason is None:
        return None
    from .review.pending_reason import PendingReason, specs
    sp = specs()
    c01 = unk = nolanding = 0
    codes: list[str] = []
    for r in by_reason:
        try:
            reason = PendingReason(r["pending_reason"])
        except ValueError:
            reason = PendingReason.UNKNOWN
        n = int(r["格数"])
        if reason == PendingReason.STAGE_MISSING:
            c01 += n
        if reason == PendingReason.UNKNOWN:
            unk += n
        nx = (sp[reason].next or "").strip() if reason in sp else ""
        if not nx or nx.startswith("已停用"):
            nolanding += n
            codes.append(str(r["码"]))
    return {"c01": c01, "unknown": unk, "no_landing": nolanding, "no_landing_codes": codes,
            "pass": not (c01 or unk or nolanding)}


def cell_rows(book: str, facts: dict[str, dict], got: dict | None, lib: Counter | None = None,
              codepoints: dict | None = None, nonbody: dict | None = None) -> list[dict]:
    """包口径的逐格待审表：把候选包待审格（`pending_facts`）拼成待审单格的样子，交 `pending_stats.analyse` 分类，
    列与 pending-stats 一致。格号去掉册号（同 pending-stats：册号在 vol 列）；`got` 为 None（原因码没算成）时 pending_reason 记 unknown。"""
    from .pending_stats import analyse
    cells = []
    for i, f in facts.items():
        r, d = (got or {}).get(_full(book, i), (None, ""))
        cells.append({"cell": i.split(":", 1)[1] if i.startswith(f"{book}:") else i,
                      "ref": f.get("ref") or None, "lib_top": [f["top"]] if f.get("top") else [],
                      "why": [x for x in str(f.get("doubts") or "").split() if x],
                      "pending_reason": getattr(r, "value", r) or None, "pending_reason_detail": d or ""})
    lib_n = (lambda ch: lib.get(ch, 0)) if lib else None   # noqa: E731
    return analyse({book: {"cells": cells}}, codepoints or {}, lib_n=lib_n, nonbody={book: nonbody} if nonbody else None)


def ws_codepoints(ws: str | Path) -> dict:
    """工作区 `config/codepoints.yaml`（db pull 后与中心库同份）→ {另一码位: 本书码位}；没有就空。"""
    p = Path(ws) / "config" / "codepoints.yaml"
    if not p.is_file():
        return {}
    import yaml
    try:
        return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("codepoints") or {}
    except yaml.YAMLError:
        return {}


def _write_tsv(path: Path, header: list[str], rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=header, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


# ── 台账 ──
LEDGER_PATH = "domain/CV/A22/切分根因台账.tsv"


def filter_ledger(text: str, book: str) -> str:
    """只留表头和 `书` 等于 book（或 `*`、空）的行（同 `seg_gate.read_ledger` 的筛法），随单带的台账小一些。"""
    lines = text.splitlines()
    if not lines:
        return ""
    head = lines[0].split("\t")
    if "书" not in head:
        return text
    i = head.index("书")

    def bk(ln: str) -> str:
        cs = ln.split("\t")
        return cs[i].strip() if len(cs) > i else ""
    return "\n".join([lines[0]] + [ln for ln in lines[1:] if ln.strip() and bk(ln) in (book, "*", "")]) + "\n"


def fetch_ledger(ai_team: str | None = None) -> tuple[str, str]:
    """取 ai-team main 上最新的切分根因台账 → (全文, 来源说明)。先找本机 ai-team 克隆（`AI_TEAM_DIR`、~/ai-team、
    /home/user/ai-team），`git fetch` origin main 后从 FETCH_HEAD 读（不动工作树）；没有克隆就试 `gh api`。都不成抛 RuntimeError。"""
    cands = [ai_team, os.environ.get("AI_TEAM_DIR"), str(Path.home() / "ai-team"), "/home/user/ai-team"]
    errs = []
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    for d in dict.fromkeys(c for c in cands if c):
        if not (Path(d) / ".git").exists():
            continue
        try:
            subprocess.run(["git", "-C", d, "fetch", "-q", "--depth", "1", "origin", "main"], check=True,
                           capture_output=True, timeout=120, env=env)
            sha = subprocess.run(["git", "-C", d, "rev-parse", "FETCH_HEAD"], check=True, capture_output=True,
                                 text=True, timeout=30).stdout.strip()
            text = subprocess.run(["git", "-C", d, "show", f"FETCH_HEAD:{LEDGER_PATH}"], check=True,
                                  capture_output=True, timeout=60).stdout.decode("utf-8")
            return text, f"ai-team@{sha[:10]}"
        except (OSError, subprocess.SubprocessError) as e:
            errs.append(f"{d}: {type(e).__name__}")
    try:
        r = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github.raw",
                            f"repos/open-guji-core/ai-team/contents/{LEDGER_PATH}?ref=main"],
                           capture_output=True, timeout=120)
        if r.returncode == 0 and r.stdout:
            return r.stdout.decode("utf-8"), "ai-team@main(gh api)"
        errs.append(f"gh api 退出码 {r.returncode}")
    except (OSError, subprocess.SubprocessError) as e:
        errs.append(f"gh api: {type(e).__name__}")
    raise RuntimeError("取不到 ai-team 上的切分根因台账（" + "；".join(errs) + "）：克隆 ai-team 或给本地 TSV 文件")


# ── 跑命令 ──
def _guji() -> list[str]:
    exe = Path(sys.executable).with_name("guji")
    return [str(exe)] if exe.exists() else ["guji"]


def _sh(argv: list[str], ok=(0,), env: dict | None = None) -> str:
    print("$ " + " ".join(argv), flush=True)
    p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                       errors="replace", env={**os.environ, **(env or {})})
    sys.stdout.write(p.stdout)
    sys.stdout.flush()
    if p.returncode not in ok:
        tail = "\n".join(p.stdout.strip().splitlines()[-5:])
        raise RuntimeError(f"{' '.join(argv[1:3])} 退出码 {p.returncode}：{tail[-600:]}")
    return p.stdout


def _fetch(book: str, label: str, ws: str, to: Path) -> str:
    """取包到 `to`（不动工作区产物）→ 实际取到的包标签。main 取 ★main。"""
    args = [*_guji(), "products", "pack", "fetch", book, "--force", "--to", str(to), "-w", ws]
    if label != "main":
        args += ["--label", label]
    out = _sh(args)
    m = re.search(r"已取：(\S+)", out)
    return m.group(1).rsplit("/", 1)[-1] if m else label


def _raw_shas(vol_dir: Path) -> dict[int, str]:
    """包里 `_raw_index.json`（原图文件名 → sha256）→ {页: sha}；页号取文件名里最后一串数字。没有这张表返回空。"""
    f = Path(vol_dir) / "_raw_index.json"
    try:
        idx = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict[int, str] = {}
    for name, rec in (idx or {}).items():
        nums = re.findall(r"\d+", Path(name).stem)
        if nums and isinstance(rec, dict) and rec.get("sha256"):
            out[int(nums[-1])] = str(rec["sha256"])
    return out


def resourced_pages(pm: Path, pc: Path, book: str) -> list[int]:
    """换图页：两包都记了原图 sha 且不同的页（重拆页／换图源）。对照包在这些页的列几何是按旧图出的，
    拿本机（新）原图再生列图尺寸对不上（cv StaleRenderError），seg check 报「N 列没有列图」（后汉书 21:56，12-14）。"""
    a, b = _raw_shas(pm / book), _raw_shas(pc / book)
    return sorted(p for p in a.keys() & b.keys() if a[p] != b[p])


def _warp_sizes(vol_dir: Path) -> dict[int, list]:
    out: dict[int, list] = {}
    d = vol_dir / "column_warp"
    if not d.is_dir():
        return out
    for f in d.glob("p*.json"):
        m = re.match(r"p(\d+)$", f.stem)
        if not m:
            continue
        try:
            out[int(m.group(1))] = re.findall(r'"warped_size":\s*\[(\d+),\s*(\d+)\]', f.read_text(encoding="utf-8"))
        except OSError:
            continue
    return out


def warp_changed_pages(pm: Path, pc: Path, book: str) -> list[int]:
    """列几何变页：两包 column_warp 的 warped_size 不同的页（组配置换了 column_warp 参数，如 @25 head_extend；P1 整册重放常见）。
    对照包这些页的列图要按**现行**配置再生，尺寸对不上（cv StaleRenderError），seg check 报「N 列没有列图」拒跑
    （三国志 14 #30118 3 列、13 #30167 10 列，12-21）。同换图页处理：对照包这些页不查，闸里结构列不算回退、页级错照挡。
    只比尺寸，宁多不漏（多出的页只是对照包少查几页）。"""
    a, b = _warp_sizes(pm / book), _warp_sizes(pc / book)
    return sorted(p for p in a.keys() & b.keys() if a[p] != b[p])


def _ranges(pages: list[int]) -> str:
    out, i = [], 0
    while i < len(pages):
        j = i
        while j + 1 < len(pages) and pages[j + 1] == pages[j] + 1:
            j += 1
        out.append(str(pages[i]) if i == j else f"{pages[i]}-{pages[j]}")
        i = j + 1
    return ",".join(out)


def _page_nums(vol_dir: Path) -> list[int]:
    return sorted({int(m.group(1)) for f in decide_pages(vol_dir) if (m := re.match(r"p(\d+)", f.stem))})


def parse_pages_or_all(pages: str | None, vol_dir: Path) -> list[int]:
    if pages:
        from .seg_check import parse_pages
        return sorted(parse_pages(pages))
    return _page_nums(vol_dir)


def _seg_check(book: str, ws: str, products: Path, out: Path, pages: str | None, defect: bool) -> None:
    # 列图缓存按 (页,列) 取键、不含产物指纹：main 与候选包共用工作区 cache 时，后跑的会复用先跑的列图，
    # 几何不同（如 cv 0.7.x 对 0.10.x）就量出处处劈字的假结构列（QTW 091–098，12-05）。每次检查用自己的空缓存。
    cache = out.parent / ("_cache_" + out.name)
    shutil.rmtree(cache, ignore_errors=True)
    args = [*_guji(), "seg", "check", book, "-w", ws, "--out", str(out)]
    if not defect:
        args.append("--no-defect")
    if pages:
        args += ["--pages", pages]
    try:
        _sh(args, ok=(0, 3), env={"GUJI_PRODUCTS_DIR": str(products), "GUJI_CACHE_DIR": str(cache)})
    finally:
        shutil.rmtree(cache, ignore_errors=True)


def _central_rev() -> int | None:
    try:
        from ._cv import WorkerSource
        return int(WorkerSource().status())
    except Exception:  # noqa: BLE001
        return None


def _prompt_from_title(ws: Path, cv: Path | None) -> bool:
    """这份 cv 会不会由书层 `book_title` 自动填提示词（≥0.12.53）。"""
    from . import book_prompt
    f = ws / "config" / "book_defaults.yaml"
    v = cv / "pyproject.toml" if cv else None
    m = re.search(r"^version\s*=\s*[\"']([^\"']+)", v.read_text(encoding="utf-8"), re.M) if v and v.is_file() else None
    return f.is_file() and book_prompt.ok(False, f.read_text(encoding="utf-8"), m and m.group(1))


def preflight(ws: str | Path, cv_root: str | Path | None = None) -> list[dict]:
    """起跑前一次列全缺件（云端干净容器常见：语料、pair_clf、相似字模型），免得 seg check 里一件件撞（GM4 061，12-07）。
    只查不取、不拦：→ [{"缺": 说明, "取法": 命令}]；查不准的（cv 仓根找不到）就不查那一项。"""
    ws = Path(ws)
    cv = Path(cv_root) if cv_root else None
    if cv is None:
        try:
            from ._cv import cv_repo
            cv = cv_repo()
        except Exception:  # noqa: BLE001 —— 找不到 cv 仓根就不查依赖它的项
            cv = None
    miss: list[dict] = []
    if not any((d / "config" / "groups" / "pair_clf.json").is_file() for d in (ws, cv) if d):
        miss.append({"缺": "config/groups/pair_clf.json（形近字对分类器）",
                     "取法": f"guji db pull -w {ws} --only config/groups/pair_clf.json --no-rebuild"})
    if not any((d / "config" / "groups" / "book_prompt.json").is_file() for d in (ws, cv) if d) and not _prompt_from_title(ws, cv):
        miss.append({"缺": "config/groups/book_prompt.json（文意 L3 提示词变量；缺了 seed_admit 静默跳过所有文意组，待审偏高；cv ≥0.12.53 由 book_title 自动取，不用这个文件）",
                     "取法": f"guji db pull -w {ws} --only config/groups/book_prompt.json --no-rebuild（中心库也没有就要给本书写一份，参照同组已有书）"})
    # 册配置点名的字组文件缺了也是静默不跑（待办 #38／#39，文渊阁 24 部查出）：点名的 config/groups/*.json 要在，
    # 有 pair_clf.json 却没人挂 stages.pair（分类器在也不用）也提醒。读的是本机工作区 config/ 下的文本，只提醒不拦。
    cfgs = list((ws / "config").rglob("*.yaml")) + list((ws / "config").rglob("*.json")) if (ws / "config").is_dir() else []
    ctext = ""
    for f in cfgs:
        try:
            ctext += f.read_text(encoding="utf-8", errors="ignore") + "\n"
        except OSError:
            pass
    named = sorted(set(re.findall(r"config/groups/([\w./-]+\.json)", ctext)))
    gone_groups = [n for n in named if not any((d / "config" / "groups" / n).is_file() for d in (ws, cv) if d)]
    if gone_groups:
        miss.append({"缺": "册配置点名的字组文件：" + "、".join(f"config/groups/{n}" for n in gone_groups)
                    + "（缺了字组模型静默不跑，待审偏高）",
                     "取法": f"guji db pull -w {ws} --only config/groups/<文件> --no-rebuild（中心库也没有就从同组样板书拷一份并出册配置挂法）"})
    if (ws / "config" / "groups" / "pair_clf.json").is_file() and not re.search(r"stages:.*?\bpair\b|\bpair:\s*\{?\s*\n?\s*model", ctext, re.S):
        miss.append({"缺": "有 config/groups/pair_clf.json 但册配置没挂 params.glyph_match.stages.pair（分类器在也不用）",
                     "取法": "书配置加 stages.pair: {model: config/groups/pair_clf.json, final: false}（证据档；final:true 要 decide-bench 放错 0）"})
    cdir = ws / "corpus"
    if not cdir.is_dir() or not any(cdir.glob("*.txt")):
        miss.append({"缺": "corpus/ 下没有语料文件（册钉的语料文件名见起跑报错）",
                     "取法": f"guji db pull -w {ws} --only corpus/<报错里的文件名> --no-rebuild（单个文件，路径不带斜杠）"})
    if cv:
        names: set[str] = set()
        for f in list((ws / "config").rglob("*.yaml")) + list((ws / "config").rglob("*.json")) if (ws / "config").is_dir() else []:
            try:
                names |= set(re.findall(r"models/(glyph_sim_\w+)", f.read_text(encoding="utf-8", errors="ignore")))
            except OSError:
                pass
        gone = sorted(n for n in names if not (cv / "models" / n / "model.pt").is_file())
        if gone:
            miss.append({"缺": "相似字模型 " + "、".join(f"models/{n}/model.pt" for n in gone),
                         "取法": "guji model fetch（不带 -w：按 cv 自带的模型表补 models/；带 -w 要工作区有模型清单，云端常没有）"})
    return miss


def run(book: str, *, ws: str, out: Path, pack: str, main: str = "main", ledger: Path | None = None,
        ledger_book: str = "", ledger_src: str = "", allow: Path | None = None, pages: str | None = None,
        cfg: LayerConfig | None = None, keep_packs: bool = False, overrides: dict | None = None,
        body: str | None = None) -> dict:
    """`body`：None＝不算正文口径（缺省）；"auto"＝读工作区册 yaml；别的值＝册 yaml 路径。"""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    ws = str(Path(ws).resolve())
    os.environ["GUJI_WORKSPACE"] = ws
    cfg = cfg or LayerConfig.from_ws(ws, overrides)
    t0 = time.time()
    s: dict = {"book": book, "pack": pack, "main_req": main, "ledger_book": ledger_book or None,
               "ledger_src": ledger_src or (str(ledger) if ledger else None), "pages": pages or "all",
               "layer_config": cfg.as_dict(), "layer_overrides": parse_config(overrides or {}) or None,
               "central_rev": _central_rev()}
    s["preflight"] = preflight(ws)
    if s["preflight"]:
        print("⚠️ round-check 起跑前检查，下面这些本机可能缺（只提醒不拦；后面撞到同名报错就按取法补）：", file=sys.stderr)
        for m in s["preflight"]:
            print(f"   - {m['缺']}\n     取法：{m['取法']}", file=sys.stderr)
    pm_dir, pc_dir = out / "_m", out / "_c"
    for d in (pm_dir, pc_dir):
        shutil.rmtree(d, ignore_errors=True)
    s["main"] = _fetch(book, main, ws, pm_dir)
    s["pack_got"] = _fetch(book, pack, ws, pc_dir)
    s["unchanged"] = unchanged_vs_main(pm_dir, pc_dir, book, s["main"], s["pack_got"])
    rs = sorted(set(resourced_pages(pm_dir, pc_dir, book)) | set(warp_changed_pages(pm_dir, pc_dir, book)))
    if pages and rs:
        from .seg_check import parse_pages
        want = parse_pages(pages)
        rs = [p for p in rs if p in want]
    s["resourced_pages"] = rs
    if rs:
        print(f"ℹ️ {book}：{len(rs)} 页候选包与对照包的原图或列几何（column_warp 尺寸）不同（换图／重拆／组配置换了切列参数）：{_ranges(rs)}——对照包这些页不查，闸里结构列不算回退、页级错照挡",
              file=sys.stderr)
        base_pages = sorted(set(parse_pages_or_all(pages, pm_dir / book)) - set(rs))
        if base_pages:
            _seg_check(book, ws, pm_dir, out / "seg-main", _ranges(base_pages), cfg.seg_defect)
        else:                           # 要查的页全换了图：对照包一页不查，给闸一份空清单
            (out / "seg-main").mkdir(parents=True, exist_ok=True)
            (out / "seg-main" / "列清单.tsv").write_text("列\t类\t处置\t结构分\t装饰分\t各项\t例格\n", encoding="utf-8")
            (out / "seg-main" / "格几何.tsv").write_text("列\t格几何\n", encoding="utf-8")
    else:
        _seg_check(book, ws, pm_dir, out / "seg-main", pages, cfg.seg_defect)
    _seg_check(book, ws, pc_dir, out / "seg-new", pages, cfg.seg_defect)

    gate = [*_guji(), "seg", "gate", str(out / "seg-new"), "--base", str(out / "seg-main"), "--out", str(out / "seg-gate"),
            "--new-label", s["pack_got"], "--base-label", s["main"]]
    if ledger:
        gate += ["--ledger", str(ledger), "--book", ledger_book]
    yml = _book_yaml(book, None if body in (None, "auto") else Path(body))
    if yml is not None:                 # 册配置声明的非正文页（roster／table／cover）上的结构列不挡（seg_gate 模块头，12-14）
        gate += ["--nonbody-yaml", str(yml)]
    if allow:                           # 同一份放行清单：premain 与闸都读（闸只认册页列写死的行，12-21）
        gate += ["--allow", str(allow)]
    if rs:
        gate += ["--resourced", *(f"{book}:{r}" for r in _ranges(rs).split(","))]
    _sh(gate, ok=(0, 3))
    g = json.loads((out / "seg-gate" / "gate.json").read_text(encoding="utf-8"))
    s["gate"] = {k: g.get(k) for k in ("blocked", "n_regress", "n_geo_same", "n_bad_pages", "n_known", "n_fixed",
                                       "n_unregistered", "geometry")}

    n_pages = len(list(decide_pages(pc_dir / book)))
    diff = [*_guji(), "products", "diff", book, "--a", str(pm_dir), "--b", str(pc_dir), "-w", ws,
            "--pages", pages or (f"1-{n_pages}" if n_pages else "all"), "--out", str(out / "diff")]
    _sh(diff)
    try:
        ds = json.loads((out / "diff" / "summary.json").read_text(encoding="utf-8"))
        s["diff"] = {"review_main": (ds.get("a") or {}).get("review"), "review_new": (ds.get("b") or {}).get("review"),
                     "flips": ds.get("flips") or {}}
    except (OSError, ValueError):
        s["diff"] = None

    try:
        lost, changed = human_and_admit_changes(pm_dir, pc_dir, book)
        _write_tsv(out / "人裁掉格.tsv", ["cell", "人裁字", "状态", "现字", "放行"], lost)
        _write_tsv(out / "放行字变.tsv", ["cell", "旧字", "新字", "旧通道", "新通道", "参校本", "可疑"], changed)
        s["human_lost"] = len(lost)
        s["admit_changed"] = {"n": len(changed), "suspect": sum(1 for r in changed if r["可疑"])}
    except Exception as e:  # noqa: BLE001 —— 附带检查，算不出不挡别的
        s["human_lost"] = None
        s["admit_changed"] = None
        s["human_check_error"] = f"{type(e).__name__}: {e}"[:300]

    pm = [*_guji(), "seg", "premain", book, "--products", str(pc_dir), "--out", str(out / "premain.tsv")]
    if allow:
        pm += ["--allow", str(allow)]
    if pages:
        pm += ["--pages", pages]
    _sh(pm, ok=(0, 3))
    hits = [ln.split("\t") for ln in (out / "premain.tsv").read_text(encoding="utf-8").splitlines()[1:] if ln.strip()]
    s["premain"] = {"hits": len(hits), "cols": len({tuple(h[:3]) for h in hits}), "pass": not hits}

    n_cells, facts = pending_facts(pc_dir, book)
    try:
        from ._cv import glyph_store_path
        ex = Path(glyph_store_path()) / "exemplars.jsonl"
    except Exception:  # noqa: BLE001
        ex = None
    lib, s["glyph_lib"] = lib_counter(ex)
    s["glyph_selfcheck"] = selfcheck_state()
    rows = layer_rows(facts, cfg, lib)
    _write_tsv(out / "layers.tsv", ["cell", "层", "参校本", "库首位", "cov", "5b前三", "库例数", "疑问"], rows)
    by_layer = Counter(r["层"] for r in rows)
    got = None
    try:
        got = reason_map(pc_dir, book, list(facts))
        by_reason = reason_counts(pc_dir, book, list(facts), got)
        _write_tsv(out / "pending_by_reason.tsv", ["码", "pending_reason", "格数"], by_reason)
    except Exception as e:  # noqa: BLE001 —— 原因码是附带的，算不出不挡分层
        by_reason = None
        s["pending_reason_error"] = f"{type(e).__name__}: {e}"[:300]
    try:                                # 逐格表（同 pending-stats cells.tsv，给 suggest --cells 吃包口径）；附带，算不出不挡
        nb = None
        if body:
            try:
                nb = nonbody_pages(book, None if body == "auto" else Path(body))[0]
            except Exception:  # noqa: BLE001 —— 正文口径另在 pending_body 报错
                nb = None
        crows = cell_rows(book, facts, got, lib, ws_codepoints(ws), nb)
        _write_tsv(out / "cells.tsv", CELL_COLS, crows)
        from .diagnose import DENSE_PAGE_MIN, dense_pages      # 页级体检（F-GM4-1206f）：页内正文待审 ≥5 格的页
        dp = dense_pages(crows)
        _write_tsv(out / "pages.tsv", ["vol", "page", "n", "cols", "seg", "reasons", "to"], dp)
        s["dense_pages"] = {"min": DENSE_PAGE_MIN, "pages": len(dp), "cells": sum(d["n"] for d in dp)}
    except Exception as e:  # noqa: BLE001
        s["cells_error"] = f"{type(e).__name__}: {e}"[:300]
    s["pending"] = {"cells": n_cells, "total": len(rows), "by_layer": {k: by_layer.get(k, 0) for k in LAYERS},
                    "by_reason": by_reason}
    try:
        s["exit_4a"] = exit_4a(by_reason)
    except Exception as e:  # noqa: BLE001 —— 附带检查，算不出不挡别的
        s["exit_4a"] = None
        s["exit_4a_error"] = f"{type(e).__name__}: {e}"[:300]
    try:      # 线上待审单基于哪个包（land 记的包）≠ 现 main → 余项提示（只报不挡；补跑出包后常忘重新 land）
        from .online_lists import landed_pack
        lp = landed_pack(book, ws)
        s["land_stale"] = {"landed": lp, "main": s["main"]} if lp and s["main"] and lp != s["main"] else None
    except Exception:  # noqa: BLE001
        s["land_stale"] = None
    if body:
        try:
            nb, src = nonbody_pages(book, None if body == "auto" else Path(body))
            s["pending_body"] = {**body_counts(pc_dir, book, nb), "page_kinds_src": src}
        except Exception as e:  # noqa: BLE001 —— 正文口径是附带的，算不出不挡收轮
            s["pending_body"] = {"error": f"{type(e).__name__}: {e}"[:300]}
    try:      # cover 页在 main 有放行字、候选 0 格：只报不挡（落册前必须看图：有正文字→移出 cover 名单重放）
        s["cover_lost"] = cover_lost(pm_dir, pc_dir, book, nonbody_pages(book)[0])
    except Exception as e:  # noqa: BLE001 —— 附带检查，读不到册配置不挡
        s["cover_lost"] = None
        s["cover_lost_error"] = f"{type(e).__name__}: {e}"[:200]
    try:      # 整页漏切（0 格而原图有正文）挡标 main；半页漏切（格数<同册中位 30% 而墨量正常）只告警（汉书 14:141，12-22）
        from . import page_leak as PL
        nb_pages = nonbody_pages(book)[0]
        s["page_leak"] = PL.check_pack(pc_dir / book, ws, _book_yaml(book), nb_pages)
        if pages:                # 只查了部分页（页级重放）：只报这些页
            from .seg_check import parse_pages
            want = {str(x) for x in parse_pages(pages)}
            for k in ("block", "warn", "rejected_cols"):
                s["page_leak"][k] = [x for x in s["page_leak"].get(k, []) if str(x["页"]) in want]
            for k in ("uncovered_cols", "interior_zero_cols", "banxin_by_cut", "zero_cell_ink_pages", "edge_strip_pages"):
                if (s["page_leak"].get("col_leak") or {}).get(k):
                    s["page_leak"]["col_leak"][k] = [x for x in s["page_leak"]["col_leak"][k] if str(x["页"] if isinstance(x, dict) else x) in want]
        from . import col_leak as _CL
        s["col_leak_counts"] = _CL.counts((s["page_leak"] or {}).get("col_leak"))       # 指标口径的计数（SCADA／回归闸读这个；没读到原图的图像侧项是 null，不是 0）
    except Exception as e:  # noqa: BLE001 —— 附带检查，读不到原图／册配置不挡
        s["page_leak"] = None
        s["page_leak_error"] = f"{type(e).__name__}: {e}"[:200]
    s["pass"] = (not s["gate"]["blocked"] and s["premain"]["pass"] and not s.get("human_lost")   # 人裁掉格不许标 main（K6）
                 and not s.get("unchanged")   # 候选与 main 一字不差＝空跑换名，不许标 main
                 and not (s.get("page_leak") or {}).get("block")   # 整页漏切不许标 main
                 and not _col_leak_blocks(s.get("page_leak"), s.get("book")))     # 有墨 0 格列：阈值表 uncovered.mode＝block 才挡（缺省只报警）
    # 2d 判停：4a 三数非 0 不算过（单独一项，不改 pass＝能不能标 main）
    s["pass_2d"] = bool(s["pass"] and (s.get("exit_4a") or {}).get("pass"))
    s["secs"] = round(time.time() - t0, 1)
    if not keep_packs:
        for d in (pm_dir, pc_dir):
            shutil.rmtree(d, ignore_errors=True)
    (out / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    return s


def unchanged_vs_main(pm: Path, pc: Path, book: str, main: str, got: str) -> str | None:
    """候选包与对照包（main）各步产物 manifest 一字不差 → 一句说明；否则 None。

    manifest 只追加，跑过任何一页就多一行；一字不差说明候选包存包前本册一页都没重跑，是旧包换了个名字
    （史記 11/28/31/34 v0.2 整书轮 #16777/#16794/#16800/#16857：执行机复用准备后原图缺，每步 0 页仍记成功、存包、
    标了 main；原来靠书仓 jobs/README 收轮手查「每步页数非 0」，11-29 起程序查）。对照包就是候选包本身的不算。"""
    if not main or main == got:
        return None
    from .datastore.packs import products_digest
    if not any((Path(pc) / book).glob("*/_manifest.jsonl")):
        return None
    if products_digest(pm, book) != products_digest(pc, book):
        return None
    return f"候选包 {got} 与 {main} 各步产物一字不差（存包前一页都没重跑，多半是执行方空跑 0 页）"


def _col_leak_blocks(pl: dict | None, book: str | None = None) -> bool:
    from . import col_leak as CL
    cl = (pl or {}).get("col_leak") or {}
    return cl.get("mode") == "block" and bool(CL.blocking_cols(book or "", cl)[0])


def verdict_line(s: dict) -> str:
    g, p, ps, df = s["gate"], s["premain"], s["pending"], s.get("diff") or {}
    lay = "，".join(f"{k} {v}" for k, v in ps["by_layer"].items() if v)
    fl = df.get("flips") or {}
    return (f"收轮检查 {s['book']} {s['pack_got']} 对 {s['main']}：{'通过' if s['pass'] else '不能标 main'}"
            f"｜gate {'挡' if g['blocked'] else '过'}（回退 {g['n_regress']} 列、新页级错 {g['n_bad_pages']} 页、"
            f"已知未清 {g['n_known']} 列" + (f"其中未挂台账 {g['n_unregistered']}" if s.get("ledger_src") else "，没带台账")
            + "）"
            f"｜premain {'命中 ' + str(p['hits']) + ' 条（' + str(p['cols']) + ' 列）' if p['hits'] else '过'}"
            f"｜待审 {ps['total']}/{ps['cells']}（{lay or '无'}）"
            + (f"｜正文待审 {pb['total']}/{pb['cells']}" if (pb := s.get("pending_body") or {}).get("cells") is not None else "")
            + (f"｜放行字变 {fl.get('放行字变', 0)}、admit→review {fl.get('admit→review', 0)}、review→admit {fl.get('review→admit', 0)}"
               if df else "")
            + (f"｜人裁掉格 {s['human_lost']}" if s.get("human_lost") else "")
            + ((f"｜⚠cover 页丢格：" + "、".join(f"p{x['页']}（main {x['main格']} 格含放行 {x['main放行']}，候选 0 格）" for x in cl)
                + "——落册前必须看图，有正文字就移出 page_kinds.cover 重放")
               if (cl := s.get("cover_lost")) else "")
            + ((f"｜⛔整页漏切：" + "、".join(f"p{x['页']}" for x in pl["block"])
                + "（0 格而原图有正文，不是表页／非正文页）——看叠框图查断在哪一步，修好前不许标 main")
               if (pl := s.get("page_leak")) and pl.get("block") else "")
            + ((f"｜⚠半页漏切候选：" + "、".join(f"p{x['页']}（{x['格']} 格，同册中位 {x['中位格']}）" for x in pl["warn"][:12])
                + ("…" if len(pl["warn"]) > 12 else "") + "——落册前看图")
               if (pl := s.get("page_leak")) and pl.get("warn") else "")
            + ((f"｜⚠整列被闸拒 {len(rc)} 列（页:列 " + "、".join(f"{x['页']}:{x['列']}" for x in rc[:10]) + ("…" if len(rc) > 10 else "")
                + "，含 non_body_column 假竖线劈列）——该列字整列没进文本，落册前看图")
               if (rc := (s.get("page_leak") or {}).get("rejected_cols")) else "")
            + ((f"｜{'⛔' if cll['mode'] == 'block' and _col_leak_blocks(s.get('page_leak'), s.get('book')) else '⚠'}有墨 0 格列 {len(uc)} 列（页:列 "
                + "、".join(f"{x['页']}:{x['列']}" for x in uc[:10]) + ("…" if len(uc) > 10 else "")
                + "；原因 " + "、".join(sorted({x['原因'] for x in uc})) + "）——原图这列有字而一格没切，落册前看图")
               if (cll := ((s.get("page_leak") or {}).get("col_leak") or {})) and (uc := cll.get("uncovered_cols")) else "")
            + ((f"｜⚠页缘外有半列字未切 {len(es)} 页（" + "、".join(f"{x['页']}{x['缘']}缘" for x in es[:10]) + ("…" if len(es) > 10 else "")
                + "）——一侧最外列是空的，另一侧页缘外有字，落册前看图")
               if (es := ((s.get("page_leak") or {}).get("col_leak") or {}).get("edge_strip_pages")) else "")
            + (f"｜{_CLW['text']}" if s.get("page_leak") is not None and (_CLW := __import__("guji_manager.col_leak", fromlist=["x"]).three_way((s["page_leak"] or {}).get("col_leak")))
               and (_CLW["state"] != "ok" or _CLW.get("hit") or _CLW.get("odd_cols")) else "")
            + ((f"｜⚠有墨 0 格列已按页豁免 {len(wv)} 页（" + "、".join(f"{x['页']}（{(x['豁免'] or {}).get('原因', '')}）" for x in wv[:8]) + "）——豁免留痕，仍要在换图／重拆后复核")
               if (wv := __import__("guji_manager.col_leak", fromlist=["x"]).blocking_cols(s.get("book") or "", (s.get("page_leak") or {}).get("col_leak"))[1]) else "")
            + ("｜⚠漏列自检没跑（页漏切检查本身出错）——不代表没漏列" if s.get("page_leak") is None and s.get("page_leak_error") else "")
            + (f"｜空跑：{s['unchanged']}" if s.get("unchanged") else "")
            + (f"｜库自检{'没做过' if st == 'none' else '早于最近入库（库已变）'}，出人审页前先跑 guji glyph-db selfcheck"
               if (st := (s.get("glyph_selfcheck") or {}).get("state")) in ("none", "stale") else "")
            + (f"｜改字可疑 {s['admit_changed']['suspect']}" if (s.get("admit_changed") or {}).get("suspect") else "")
            + ((f"｜4a 未完：C01 {x['c01']}、unknown {x['unknown']}、无落点 {x['no_landing']}（2d 不算过）")
               if (x := s.get("exit_4a")) and not x["pass"] else "")
            + ((f"｜待审单落后：线上基于 {ls['landed']}，现 main {ls['main']}，补跑出包后要重新 land")
               if (ls := s.get("land_stale")) else ""))


# ── 收一批：把任务库里多条 roundcheck 单的结果合成一份 ──
SUMMARY_COLS = ["册", "任务", "状态", "候选包", "main", "结论", "gate", "回退列", "新页级错", "已知未清", "未挂台账",
                "premain命中", "premain列", "全册格", "待审", *LAYERS, "main待审", "放行字变", "admit→review", "review→admit",
                "人裁翻转", "人裁掉格", "空跑", "改字可疑", "中心库rev", "字形库指纹", "正文格", "正文待审", "C01", "unknown", "无落点", "2d", "待审单落后"]


def summary_row(job: dict, s: dict | None) -> dict:
    row = {"册": job.get("book") or "", "任务": job["id"], "状态": job["status"]}
    if not s:
        return row
    g, p, ps = s["gate"], s["premain"], s["pending"]
    df = s.get("diff") or {}
    fl = df.get("flips") or {}
    row.update({"候选包": s.get("pack_got"), "main": s.get("main"), "结论": "通过" if s.get("pass") else "不能标main",
                "gate": "挡" if g["blocked"] else "过", "回退列": g["n_regress"], "新页级错": g["n_bad_pages"],
                "已知未清": g["n_known"], "未挂台账": g["n_unregistered"], "premain命中": p["hits"], "premain列": p["cols"],
                "全册格": ps.get("cells"), "待审": ps["total"], **{k: ps["by_layer"].get(k, 0) for k in LAYERS},
                "main待审": df.get("review_main"), "放行字变": fl.get("放行字变", 0), "admit→review": fl.get("admit→review", 0),
                "review→admit": fl.get("review→admit", 0), "人裁翻转": fl.get("admit→human", 0) + fl.get("review→human", 0),
                "人裁掉格": s.get("human_lost"), "空跑": "是" if s.get("unchanged") else "", "改字可疑": (s.get("admit_changed") or {}).get("suspect"),
                "中心库rev": s.get("central_rev"), "字形库指纹": (s.get("glyph_lib") or {}).get("sha")})
    if (x := s.get("exit_4a")):
        row.update({"C01": x["c01"], "unknown": x["unknown"], "无落点": x["no_landing"],
                    "2d": "过" if s.get("pass_2d") else "不过"})
    if (ls := s.get("land_stale")):
        row["待审单落后"] = f"{ls['landed']}→{ls['main']}"
    if (pb := s.get("pending_body")) and "cells" in pb:      # 跑了 --body 才有；没跑留空
        row.update({"正文格": pb["cells"], "正文待审": pb["total"]})
    return row


def _data(r: dict) -> dict:
    d = r.get("data") or {}
    return json.loads(d) if isinstance(d, str) else d


#: 分段合并时求和的数值列（各段页范围不交叠时，合计就是整册的数）
_SUM_COLS = ["回退列", "新页级错", "已知未清", "未挂台账", "premain命中", "premain列", "全册格", "待审", *LAYERS, "放行字变",
             "admit→review", "review→admit", "人裁翻转", "人裁掉格", "正文格", "正文待审", "C01", "unknown", "无落点"]


def merge_segments(rows: list[dict], say=print) -> list[dict]:
    """同一册交了多张 roundcheck 单（`--pages` 分段交，SGW 12-20）→ 每册追加一行「合并」：数值列求和，
    结论＝所有段都成功且都「通过」才「通过」，否则「不能标main」。段与段页范围别交叠（交叠的页会重复计）。"""
    by: dict = {}
    for r in rows:
        by.setdefault(r["册"], []).append(r)
    out = []
    for book, rs in by.items():
        if len(rs) < 2:
            continue
        m: dict = {"册": book, "任务": "+".join(str(r["任务"]) for r in rs), "状态": "合并" + str(len(rs)) + "段"}
        for c in _SUM_COLS:
            vals = [r[c] for r in rs if isinstance(r.get(c), (int, float))]
            if vals:
                m[c] = sum(vals)
        ok = all(r.get("状态") == "succeeded" and r.get("结论") == "通过" for r in rs)
        m["结论"] = "通过" if ok else "不能标main"
        m["gate"] = "过" if all(r.get("gate") == "过" for r in rs) else "挡"
        m["候选包"] = "、".join(sorted({str(r.get("候选包")) for r in rs if r.get("候选包")}))
        m["main"] = "、".join(sorted({str(r.get("main")) for r in rs if r.get("main")}))
        out.append(m)
        say(f"册 {book} 分 {len(rs)} 段：合并结论 {m['结论']}（回退列 {m.get('回退列', 0)}，人裁掉格 {m.get('人裁掉格', 0)}，待审 {m.get('待审', 0)}）")
    return out


def collect(db, ids: list[int], out: Path, say=print) -> int:
    """任务库里这些 roundcheck 单的结果 → out/汇总.tsv、待审按原因-合计.tsv，各册 gate.md／切分未定.tsv／premain.tsv／pending_by_reason.tsv。"""
    from .jobs import store as S
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows, reason_tot = [], Counter()
    for i in ids:
        j = db(S.detail, i)
        if j is None:
            say(f"✗ 没有 #{i}")
            continue
        if j.get("kind") not in (None, "roundcheck"):
            continue
        res = {r["name"]: _data(r) for r in j.get("results") or []}
        s = res.get("roundcheck", {}).get("summary")
        rows.append(summary_row(j, s))
        if not s:
            continue
        d = out / (j.get("book") or str(i))
        d.mkdir(exist_ok=True)
        for name, fn in (("seg_gate", "gate.md"), ("seg_gate_undecided", "切分未定.tsv"), ("seg_premain", "premain.tsv"),
                         ("pending_by_reason", "pending_by_reason.tsv")):
            t = res.get(name, {}).get("text")
            if t:
                (d / fn).write_text(t, encoding="utf-8")
        for r in (s["pending"].get("by_reason") or []):
            reason_tot[(r["码"], r["pending_reason"])] += r["格数"]
    rows = rows + merge_segments(rows, say)
    _write_tsv(out / "汇总.tsv", SUMMARY_COLS, rows)
    _write_tsv(out / "待审按原因-合计.tsv", ["码", "pending_reason", "格数"],
               [{"码": c, "pending_reason": p, "格数": n} for (c, p), n in sorted(reason_tot.items())])
    bad = [r for r in rows if r.get("结论") != "通过"]
    say(f"{out}/汇总.tsv：{len(rows)} 册，通过 {len(rows) - len(bad)}，"
        f"不能标 main 或没结果 {len(bad)}" + (f"（{'、'.join(str(r['册']) for r in bad[:30])}）" if bad else ""))
    return 0 if not bad else 3


# ── 命令行 ──
def add_parser(sub) -> None:
    p = sub.add_parser("round-check", help="收轮检查（只读）：main 与候选包各 seg check → seg gate → products diff → seg premain → 待审分四层＋按 pending_reason 计数")
    p.add_argument("vol", nargs="?", help="册 id（参数名不叫 book：cv 会给带 book 的子命令再加一次 -w，冲突）")
    p.add_argument("-w", "--workspace", default=None)
    p.add_argument("--pack", default=None, help="候选包标签（必给）")
    p.add_argument("--main", default="main", help="对照包：main（缺省，取 ★main）或包标签")
    p.add_argument("--ledger", default="", help="切分根因台账 TSV；写 auto 从 ai-team main 取最新")
    p.add_argument("--ledger-book", default="", help="台账里的书名（殿本／史記／全唐文），给了 --ledger 必给")
    p.add_argument("--allow", default="", help="放行清单 TSV（册\\t页\\t列[\\t原因]）：seg premain 与 seg gate 共用；闸只认册页列写死的行")
    p.add_argument("--pages", default="", help="只查这些页（各步同范围）")
    p.add_argument("--out", default="", help="输出目录（缺省 ./round-check/<册>）")
    p.add_argument("--set", action="append", default=[], metavar="KEY=VAL",
                   help="覆盖 workspace.yaml round_check 段（可多次）：seg_defect=true、order=seg,group,lib、cov_min=0.9、lib_min=5")
    p.add_argument("--body", nargs="?", const="auto", default=None, metavar="册YAML",
                   help="另算正文口径：按册配置 page_kinds 扣非正文页（roster／table／cover），出 pending_body；"
                        "不给路径读工作区 books/<册>.yaml。缺省不算，原口径不变")
    p.add_argument("--keep-packs", action="store_true", help="留下取到 <out>/_m、_c 的两份包（缺省做完删）")
    p.add_argument("--job", action="store_true", help="任务单用：结论只看 summary.json，挡了也退出 0")
    p.add_argument("--collect", default="", help="不跑检查，把任务库里这些 roundcheck 单的结果收成一份：12,13,20-40")


def _ids(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        a, _, b = part.strip().partition("-")
        if a:
            out.extend(range(int(a), int(b or a) + 1))
    return out


def cmd(args) -> None:
    if args.collect:
        from .jobs import store as S
        raise SystemExit(collect(S.DB(), _ids(args.collect), Path(args.out or "round-check")))
    book = args.vol
    if not book or not args.pack:
        raise SystemExit("❌ 要给册和 --pack（候选包标签）")
    ws = args.workspace or os.environ.get("GUJI_WORKSPACE")
    if not ws:
        raise SystemExit("❌ 要给 -w 工作区")
    try:
        overrides = parse_sets(args.set)
    except ValueError as e:
        raise SystemExit(f"❌ {e}") from None
    ledger, src = None, ""
    out = Path(args.out or f"round-check/{book}")
    if args.ledger:
        if not args.ledger_book:
            raise SystemExit("❌ 给了 --ledger 就要给 --ledger-book（台账里的书名）")
        if args.ledger == "auto":
            text, src = fetch_ledger()
            out.mkdir(parents=True, exist_ok=True)
            ledger = out / "ledger.tsv"
            ledger.write_text(filter_ledger(text, args.ledger_book), encoding="utf-8")
        else:
            ledger = Path(args.ledger)
    s = run(book, ws=ws, out=out, pack=args.pack, main=args.main, ledger=ledger, ledger_book=args.ledger_book,
            ledger_src=src, allow=Path(args.allow) if args.allow else None, pages=args.pages or None,
            keep_packs=args.keep_packs, overrides=overrides, body=args.body)
    print(verdict_line(s))
    raise SystemExit(0 if (args.job or s["pass"]) else 3)


COMMANDS = {"round-check": (add_parser, cmd)}

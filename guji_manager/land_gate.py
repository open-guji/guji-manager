"""land_gate：写 book-text 的统一检查入口（GM4 规格 domain/GM/GM4/land_gate规格-初稿-1222.md）。

**现在是 shadow 模式：只记录、不拦。** 换包（swap）、land-web、collect、land --text 四条路都经 ``do_book``，
在那里调一次 ``land_gate()``：
  * 把旧闸这一次的结论（problems／notes）按规格第 2 节的检查名归类，原样记一行（旧闸照常生效，land_gate 不改它的结果）；
  * 并行跑几条新检查（pack_vs_text、simplified_in_text），只记录；
  * 规格里还没实现的检查名列在 ``PENDING_CHECKS``，写进记录头，shadow 回放时知道哪些没覆盖。

入参按「页集合」设计：``pages=None`` 即整册，给定集合时只统计集合内的页（按页换包 GUJI-810 未批准，只留口）。
输出 ``land_gate.jsonl``（追加）：第一行 ``{"kind":"run",...}``，之后每条检查一行 ``{gate, level(stop|review|note), cells, reason_code, waived_by}``。
转强制（GM4 12-31 前）才改成按 level=stop 拦；那之前任何异常都只吞掉、不得影响落库。
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

MODE = "shadow"
CELL_RE = re.compile(r"^(-?\d+):(-?\d+):(\d+)(\D*)$")
NOT_TEXT = set("□〓▣ 　")

#: 规格已列、这一版还没实现的检查（实现靠别的线先查清）
PENDING_CHECKS = {
    "jiazhu_ai_ctx": "等 GUJI-817 与 GM3 暂停令的口径",
    "multi_ruling_latest": "规则已定（CV0）：真源 open_guji_cv/feedback/lookup.py human_chars，同格人裁按 (ts,batch,seq) 取最新、不看 override_human，AI 压不过人裁；manager 只调用不另写。接法待做",
    "book_id_u_check": "要读身份账，等册号写法统一后接",
    "codepoint_table_read": "等换包落地统一用字线的读码位表接口",
    "keep_list_apply": "put_char／to_pending 现只解析和记录，落地等「让换包落地统一用字写法」线接（格式已按 keep_list.py 定）",
}

#: 旧闸结论（problems／notes 的中文原文）→ 规格检查名。按顺序匹配，先中先得
_CLASSIFY = [
    ("读不到整理本对位", "col_edge"),
    ("整列被切没", "col_edge"),
    ("有字格不删", "lost_chars"),
    ("正文字被删", "lost_chars"),
    ("零星旧格", "lost_chars"),
    ("单格放行删有字格", "lost_chars"),
    ("人裁账不平", "human_protect"),
    ("人裁格被改", "human_protect"),
    ("[新增格]", "add_cells"),
    ("新增格", "add_cells"),
    ("整页", "page_true_chars"),
    ("换包量闸", "char_change"),
    ("有依据", "char_change"),
    ("暂缓", "hold"),
    ("保留清单", "keep_list"),
    ("读者票", "human_protect"),
    ("AI", "ai_hold"),
]
_CELLS_IN_TEXT = re.compile(r"-?\d+:-?\d+:\d+[ab]{0,2}(?:\.\d+)?")


def classify(text: str) -> str:
    for kw, name in _CLASSIFY:
        if kw in text:
            return name
    return "other"


def _cells(char: dict | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for pg in (char or {}).get("pages", []):
        for col in pg.get("columns", []):
            for x in col.get("cells", []):
                out[x["a"]] = x.get("c") or ""
    return out


def changed_u_count(old_char: dict | None, new_char: dict | None) -> int:
    """同一个 u 前后字不同的格数（旧字是 □ 类占位、增删格不算）；和 text_change_audit.changed_cells 同口径，每日对账用。"""
    def by_u(ch):
        return {x["u"]: x.get("c") for pg in (ch or {}).get("pages", []) for col in pg.get("columns", []) for x in col.get("cells", []) if "u" in x}
    o, n = by_u(old_char), by_u(new_char)
    return sum(1 for u, c in n.items() if u in o and o[u] != c and o[u] not in ("□", "〓", "▣", None, ""))


def _page(a: str) -> int | None:
    m = CELL_RE.match(a)
    return int(m[1]) if m else None


def _in(pages, a: str) -> bool:
    if pages is None:
        return True
    p = _page(a)
    return p is not None and p in pages


def _row(gate: str, level: str, cells, reason_code: str, reason: str = "", waived_by: str | None = None) -> dict:
    return {"gate": gate, "level": level, "cells": list(cells)[:50], "n": len(list(cells)), "reason_code": reason_code,
            "reason": reason[:300], "waived_by": waived_by}


def check_pack_vs_text(old: dict[str, str], new: dict[str, str], pages, min_drop: int = 5) -> list[dict]:
    """按页比格数：新包这页比旧文本少 ≥min_drop 格（新包没有这页＝整页不换，不算）。题署／卷题列不排除，shadow 期看数。"""
    on, nn = {}, {}
    for a in old:
        p = _page(a)
        if p is not None and _in(pages, a):
            on[p] = on.get(p, 0) + 1
    for a in new:
        p = _page(a)
        if p is not None and _in(pages, a):
            nn[p] = nn.get(p, 0) + 1
    rows = []
    for p, n in sorted(on.items()):
        if p in nn and n - nn[p] >= min_drop:
            rows.append(_row("pack_vs_text", "review", [f"页{p}"], "page_cells_drop", f"页 {p}：旧文本 {n} 格，新包 {nn[p]} 格"))
    return rows


def check_simplified(old: dict[str, str], new: dict[str, str], pages, strong: frozenset[str]) -> list[dict]:
    """要落的字（新≠旧）落在强简体表：记 review。人裁／参校本依据 shadow 期不判，回放时 GM4 看误拦。"""
    if not strong:
        return []
    hit = [a for a, c in new.items() if _in(pages, a) and c in strong and old.get(a) not in (None, c)]
    return [_row("simplified_in_text", "review", hit, "strong_simplified", f"强简体字入正文 {len(hit)} 格")] if hit else []


def check_real_to_blank(old: dict[str, str], new: dict[str, str], pages, evidence=None) -> list[dict]:
    """旧文本有真字、同格号现在是占位符（□〓▣）：少字，规格总原则要有依据（原图／参校本／新包同位有字）才放。
    shadow 期不判依据，只列出（12-22 脉经 12 处「看不清恢复 □」手工提交就是这一类）。格号不变才比；换包格号变动由其它检查管。"""
    hit = [a for a, c in new.items() if _in(pages, a) and c in NOT_TEXT and old.get(a) and old[a] not in NOT_TEXT]
    if not hit:
        return []
    rows, rest = [], []
    from .evidence import FOR_RELEASE_LOSS, covers
    for a in hit:
        e = covers(evidence or [], a, FOR_RELEASE_LOSS)
        (rows if e else rest).append((a, e))
    out = []
    if rest:
        out.append(_row("real_to_blank", "review", [a for a, _ in rest], "real_char_to_blank", f"真字变占位符 {len(rest)} 格（无依据不放，转待审保旧字）"))
    if rows:
        out.append(_row("real_to_blank", "note", [a for a, _ in rows], "real_char_to_blank_with_evidence",
                        f"真字变占位符 {len(rows)} 格，有提交依据（{'、'.join(sorted({e.kind for _, e in rows}))}）", "提交依据"))
    return out


ANN_DROP_MIN_OLD = 5      # 旧标注层少于这个条数不查
ANN_DROP_RATIO = 0.5      # 新条数低于旧条数的一半记 review


def check_annotation_drop(old_n: int | None, new_n: int | None) -> list[dict]:
    """标注条数骤减（12-21 康熙 03 100→1、04 3766→无文件）：旧≥5 条且新＜旧一半，或旧有而新无文件，记一行 review。新旧任一未知不查。"""
    if old_n is None or new_n is None or old_n < ANN_DROP_MIN_OLD:
        return []
    if new_n < old_n * ANN_DROP_RATIO:
        return [_row("annotation_drop", "review", [], "annotation_drop", f"标注层条数骤减：{old_n} → {new_n}")]
    return []


def land_gate_annotation(book: str, source: str, old_n: int | None, new_n: int | None, *, out_dir: Path | str | None = None) -> list[dict]:
    """shadow：do_book 在标注层重建后调；只记不拦、永不抛。有 out_dir 时追加写 land_gate.jsonl（一行 check，不写 run 头）。"""
    try:
        rows = check_annotation_drop(old_n, new_n)
        if out_dir and rows:
            p = Path(out_dir) / "land_gate.jsonl"
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps({"kind": "check", "book": book, "source": source, **r}, ensure_ascii=False) + "\n")
        if rows:
            emit_run(book, "", source + "-ann", {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, rows, out_dir)
        return rows
    except Exception as e:  # noqa: BLE001
        import sys
        print(f"  ⚠ land_gate 标注检查跳过：{type(e).__name__}: {e}", file=sys.stderr)
        return []


SECTION = "land_gate"
_sink_fn = None          # 测试用：换掉写库函数


def set_sink(fn) -> None:
    global _sink_fn
    _sink_fn = fn


def _sink_d1(r: tuple) -> None:
    from ._cv import connect                     # 连接自带 x-guji-src；同 review.reopen_metrics 的写法，不 import 它（免进 import 环）
    with connect() as conn:
        conn.execute("SELECT progress.put_metric(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)", r)


def emit_run(book: str, vol: str, source: str, head: dict, rows: list[dict], out_dir=None, changed: int | None = None) -> bool:
    """每趟（land-web／收单／换包／land-text／五条旁路）至少一行汇总写中心库 progress_metric（section=land_gate，key 每趟唯一，不覆盖）：
    value＝会拦的格数（stop 级检查涉及的格去重）、detail＝来源、册、改几格、各检查（gate／level／原因码／格，逐格明细前 200 个）。
    不含会员号、人名；写不进只告警并落本机 reports/land_gate_unsynced.jsonl，**永不抛、不挡落字**。返回是否写进了中心库。"""
    import hashlib
    import socket
    import sys
    if _sink_fn is None and "pytest" in sys.modules:       # 测试里不连中心库
        return False
    try:
        stop_cells = sorted({c for r in rows if r.get("level") == "stop" for c in (r.get("cells") or [])})
        checks = [{"gate": r["gate"], "level": r["level"], "reason_code": r.get("reason_code"), "n": len(r.get("cells") or []),
                   "truncated": len(r.get("cells") or []) > 200, "cells": (r.get("cells") or [])[:200]} for r in rows]
        detail = {"source": source, "vol": vol, "ts": head.get("ts"), "old_cells": head.get("old_cells"), "new_cells": head.get("new_cells"),
                  "n_checks": len(rows), "changed_cells": changed, "stop_cells": len(stop_cells), "mode": MODE, "host": socket.gethostname()[:30], "checks": checks}
        ts = head.get("ts") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        salt = hashlib.sha1(f"{socket.gethostname()}{os.getpid()}{time.time_ns()}".encode()).hexdigest()[:6]
        src = re.sub(r"[^a-z0-9]+", "-", source.lower()).strip("-")[:20] or "x"
        key = f"lg-{src}-{re.sub(r'[^0-9]', '', ts)[:14]}-{salt}"
        r = (book or "", vol or "", SECTION, key, f"land_gate 一趟（{source}）", len(stop_cells), "count", "land_gate", None,
             json.dumps(detail, ensure_ascii=False), 20)
        try:
            (_sink_fn or _sink_d1)(r)
            return True
        except Exception as e:  # noqa: BLE001
            import sys
            print(f"  ⚠ land_gate 记录没写进中心库（{type(e).__name__}: {str(e)[:100]}），落本机 land_gate_unsynced.jsonl，不挡落字", file=sys.stderr)
            if out_dir:
                p = Path(out_dir) / "land_gate_unsynced.jsonl"
                p.parent.mkdir(parents=True, exist_ok=True)
                with p.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(list(r), ensure_ascii=False) + "\n")
            return False
    except Exception:  # noqa: BLE001
        return False
_SHADOW_NO_WS_WARNED = False


def shadow_file_write(path, new_text: str, source: str, *, book: str = "") -> None:
    """不经 swap／land-web／collect 的写书文旁路（char_replace、blank_to_cell、revert_blank_cells、opinions revise／revert）写 char.json 前调一次：
    读磁盘上现有的当旧文本，与要写的新文本一起过 land_gate（shadow：只记 land_gate.jsonl，永不抛、永不拦）。记在 $GUJI_WORKSPACE/reports/。"""
    try:
        p = Path(path)
        old = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
        new = json.loads(new_text) if isinstance(new_text, (str, bytes)) else new_text
        m = re.search(r"/([0-9a-z]{10})/default/", p.as_posix())
        ws = os.environ.get("GUJI_WORKSPACE")
        if ws:
            out = Path(ws) / "reports"
        else:       # 没设工作区：不许写 ./reports（会落进当前目录的仓里）；写临时目录并提示一次，记录不丢
            import tempfile
            out = Path(tempfile.gettempdir()) / "guji-land-gate-shadow"
            global _SHADOW_NO_WS_WARNED
            if not _SHADOW_NO_WS_WARNED:
                _SHADOW_NO_WS_WARNED = True
                import sys
                print(f"  ⚠ land_gate shadow：GUJI_WORKSPACE 没设，记录写到 {out}（正式落字请设好工作区，观察期的数才算得全）", file=sys.stderr)
        land_gate(book or (m.group(1) if m else p.parent.name), source, old, new, text_id=m.group(1) if m else "", out_dir=out,
                  vol=p.name[:-len(".char.json")] if p.name.endswith(".char.json") else "")
    except Exception:  # noqa: BLE001 —— shadow：旁路记录失败不得影响落库
        pass


def land_gate(book: str, source: str, old_char: dict | None, new_char: dict | None, *, text_id: str = "",
              pages: set[int] | frozenset[int] | None = None, problems=(), notes=(), out_dir: Path | str | None = None,
              waivers: dict[str, str] | None = None, strong: frozenset[str] | None = None,
              commit_message: str | None = None, event_exists=None, event_check=None, vol: str = "") -> list[dict]:
    """shadow：返回检查行并（有 out_dir 时）追加写 land_gate.jsonl。**永不抛、永不拦**。
    ``source``：swap／land-web／collect／land-text／手工。``problems``／``notes``：旧闸这次的结论（中文原文）。"""
    try:
        old, new = _cells(old_char), _cells(new_char)
        rows: list[dict] = []
        wv = waivers if waivers is not None else {k: os.environ[k] for k in os.environ
                                                  if k.startswith("GUJI_SWAP_") and k.endswith("WAIVE") and os.environ[k].strip()}
        waived = ",".join(sorted(wv)) or None
        for lvl, items in (("stop", problems), ("note", notes)):
            for t in items:
                cells = [c for c in _CELLS_IN_TEXT.findall(t) if _in(pages, c)]
                rows.append(_row(classify(t), lvl, cells, "legacy_gate", t, waived if lvl == "note" and waived else None))
        kl = os.environ.get("GUJI_SWAP_KEEP_LIST", "").strip()
        if kl:       # 保留清单只经 keep_list.parse_keep_list 读（唯一解析函数）；shadow 记各 action 数和解析错
            from .keep_list import parse_keep_list
            krows, kerrs = parse_keep_list(kl)
            cnt: dict[str, int] = {}
            for k in krows:
                cnt[k.action] = cnt.get(k.action, 0) + 1
            rows.append(_row("keep_list", "note", [], "keep_list_rows", f"保留清单 {len(krows)} 行：{cnt}；keep_human {sum(k.keep_human for k in krows)}"))
            rows += [_row("keep_list", "review", [], "keep_list_parse", e) for e in kerrs]
        rows += check_pack_vs_text(old, new, pages)
        evs = []
        if commit_message:
            from .evidence import parse, verify
            old_chars = {a: c for a, c in old.items()}
            evs = [verify(e, new_char=new_char, old_chars=old_chars, event_exists=event_exists, event_check=event_check) for e in parse(commit_message)]
            _n = {}
            for e in evs:
                if e.ok:
                    _n[f"{e.kind}:{e.checked}"] = _n.get(f"{e.kind}:{e.checked}", 0) + 1
            if _n:       # 只核了形状（format）的依据单独计数，回放时能看出有多少没真查
                rows.append(_row("evidence", "note", [], "evidence_checked", "依据核对层数：" + json.dumps(_n, ensure_ascii=False)))
            rows += [_row("evidence", "review", e.cells, "evidence_invalid", f"依据不成立：{e.why or '未核通'}（{e.raw[:80]}）") for e in evs if not e.ok]
        rows += check_real_to_blank(old, new, pages, evs)
        if strong is None:
            try:
                from .charnorm import strong_simplified
                strong = strong_simplified()
            except Exception:  # noqa: BLE001
                strong = frozenset()
        rows += check_simplified(old, new, pages, strong)
        if out_dir:
            p = Path(out_dir) / "land_gate.jsonl"
            p.parent.mkdir(parents=True, exist_ok=True)
            head = {"kind": "run", "mode": MODE, "book": book, "text_id": text_id, "source": source,
                    "pages": None if pages is None else sorted(pages), "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "old_cells": len(old), "new_cells": len(new), "n_checks": len(rows), "pending_checks": sorted(PENDING_CHECKS)}
            with p.open("a", encoding="utf-8") as f:
                f.write(json.dumps(head, ensure_ascii=False) + "\n")
                for r in rows:
                    f.write(json.dumps({"kind": "check", "book": book, "source": source, **r}, ensure_ascii=False) + "\n")
        emit_run(text_id or book, vol, source, {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "old_cells": len(old), "new_cells": len(new)}, rows, out_dir,
                 changed=changed_u_count(old_char, new_char))
        return rows
    except Exception as e:  # noqa: BLE001 —— shadow：任何错都不得影响落库
        import sys
        print(f"  ⚠ land_gate（shadow）跳过：{type(e).__name__}: {e}", file=sys.stderr)
        return []


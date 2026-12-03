"""收单遇坏事件跳过（2026-12-01，GM4 要、GM2 改、GM4 验）。

起因：MJ 写了 6 条 ``actor="MJ"`` 的事件进库，``guji collect`` 的 cellvotes draft 子步读全部事件时在 cv
``EventLog.read`` 的 ``Event.model_validate_json`` 处抛 ValidationError，整册 blocked、整轮停。

做法：设了环境变量 ``GUJI_EVENTS_SKIP_INVALID=1`` 的进程里，``install()`` 把 cv ``EventLog.read`` 换成逐行校验的版本：
不合 Event 模型的行**跳过**（下游当它不存在：不写 book-text、不算落定），其余照常（排序、页表 rev 闸照 cv 原样）；
每跳过一行往 ``GUJI_EVENTS_SKIP_REPORT``（jsonl）追加一条：批名、文件、行号、事件 id、格号／u、原因。
``guji collect`` 自己设这两个变量（子进程 cellvotes draft/write、并行子册都继承），趟末汇总打印并写报告。

只管「读」：写库入口另有 ``datastore.event_check`` 拦不合规的新行。cv 自己的 ``EventLog.read`` 以后若原生支持跳过，
这里检测到 ``EventLog.SKIPS_INVALID`` 就不再替换。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

SKIP_ENV = "GUJI_EVENTS_SKIP_INVALID"
REPORT_ENV = "GUJI_EVENTS_SKIP_REPORT"
_INSTALLED = False


def enabled() -> bool:
    return os.environ.get(SKIP_ENV, "").strip().lower() in ("1", "true", "yes", "on")


def _record(path: Path, n: int, line: str, exc: Exception) -> dict:
    try:
        d = json.loads(line)
    except ValueError:
        d = {}
    d = d if isinstance(d, dict) else {}
    t = d.get("target") if isinstance(d.get("target"), dict) else {}
    p = d.get("payload") if isinstance(d.get("payload"), dict) else {}
    try:
        errs = exc.errors()                      # pydantic ValidationError
        why = "；".join(f"{'.'.join(str(x) for x in e.get('loc', ())) or '（整条）'}：{e.get('msg')}"
                       + (f"（拿到 {e.get('input')!r}）" if isinstance(e.get("input"), (str, int, float)) else "")
                       for e in errs[:3])
    except Exception:  # noqa: BLE001
        why = f"{type(exc).__name__}: {str(exc).splitlines()[0][:200] if str(exc) else ''}"
    return {"batch": d.get("batch") or path.stem, "file": str(path), "line": n, "id": d.get("id"),
            "key": t.get("key"), "u": p.get("u") if p.get("u") is not None else t.get("u"), "actor": d.get("actor"),
            "why": why}


def _report(rec: dict) -> None:
    rp = os.environ.get(REPORT_ENV)
    if not rp:
        return
    try:
        Path(rp).parent.mkdir(parents=True, exist_ok=True)
        with open(rp, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


def install() -> bool:
    """环境变量开着就把 cv ``EventLog.read`` 换成跳过坏行的版本（幂等）。换了返回 True。"""
    global _INSTALLED
    if _INSTALLED:
        return True
    if not enabled():
        return False
    from .._cv import Event, EventLog
    if getattr(EventLog, "SKIPS_INVALID", False):
        return False
    seen: set[tuple[str, int]] = set()

    def read(self, batch: str, raw: bool = False):
        path = self.batch_path(batch)
        if not path.exists():
            return []
        out = []
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(Event.model_validate_json(line))
                except Exception as exc:  # noqa: BLE001  （ValidationError、坏 JSON）
                    k = (str(path), n)
                    if k not in seen:
                        seen.add(k)
                        _report(_record(path, n, line, exc))
        out.sort(key=lambda e: e.order)
        return out if raw else self._gate(batch, out)

    read.__doc__ = "（guji_manager.feedback.lenient_events 换上的）跳过不合 Event 模型的行，其余同 cv 原版。"
    EventLog.read = read
    _INSTALLED = True
    return True


def load_report(path) -> list[dict]:
    """读跳过报告，按（文件，行号）去重（多个子进程各读一遍会各记一次）。"""
    p = Path(path)
    if not p.exists():
        return []
    out: dict[tuple, dict] = {}
    for ln in p.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        out.setdefault((r.get("file"), r.get("line")), r)
    return sorted(out.values(), key=lambda r: (r.get("file") or "", r.get("line") or 0))


def render(rows: list[dict]) -> str:
    """TSV：批名、格号、u、事件 id、文件:行、原因。"""
    head = "批名\t格号\tu\t事件id\t文件:行\t原因"
    return "\n".join([head] + [f"{r.get('batch') or ''}\t{r.get('key') or ''}\t{'' if r.get('u') is None else r['u']}\t"
                               f"{r.get('id') or ''}\t{r.get('file')}:{r.get('line')}\t{r.get('why')}" for r in rows])

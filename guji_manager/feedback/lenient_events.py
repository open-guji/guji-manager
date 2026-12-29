"""收单遇坏事件跳过（2026-12-01，GM4 要、GM2 改、GM4 验）。

起因：MJ 写了 6 条 ``actor="MJ"`` 的事件进库，``guji collect`` 的 cellvotes draft 子步读全部事件时在 cv
``EventLog.read`` 的 ``Event.model_validate_json`` 处抛 ValidationError，整册 blocked、整轮停。

做法：设了环境变量 ``GUJI_EVENTS_SKIP_INVALID=1`` 的进程里，``install()`` 把 cv ``EventLog.read`` 换成逐行校验的版本：
不合 Event 模型的行**跳过**（下游当它不存在：不写 book-text、不算落定），其余照常（排序、页表 rev 闸照 cv 原样）；
每跳过一行往 ``_GUJI_EVENTS_SKIP_REPORT``（jsonl；collect 设给子进程用的内部传递，不是开关）追加一条：批名、文件、行号、事件 id、格号／u、原因。
``guji collect`` 自己设这两个变量（子进程 cellvotes draft/write、并行子册都继承），趟末汇总打印并写报告。

只管「读」：写库入口另有 ``datastore.event_check`` 拦不合规的新行。cv 自己的 ``EventLog.read`` 以后若原生支持跳过，
这里检测到 ``EventLog.SKIPS_INVALID`` 就不再替换。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

SKIP_ENV = "GUJI_EVENTS_SKIP_INVALID"
DEC_MAX_ENV = "GUJI_EVENTS_SKIP_DEC_MAX"      # 决定行（decisions/ 表行）跳过条数上限，缺省 20：超了整本照旧停，免得成片坏了没人知道
DEC_MAX_DEFAULT = 20
REPORT_ENV = "_GUJI_EVENTS_SKIP_REPORT"   # 父进程→子进程的内部传递（collect 自己设，不是给人设的开关；12-27 去掉 GUJI_ 前缀，同 waive.PASS_ENV）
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

    def _parse(path: Path):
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
        return out

    if hasattr(EventLog, "_read_file"):
        # cv 的 read＝_read_ungated（events 文件＋decisions/ 表行）＋换图源闸；只换「读 events 文件」这一层，
        # decisions/ 的合并、闸照 cv 原样。12-17 查出：原来整个换掉 read，collect 的 draft 看不见 decisions/ 里的人裁，
        # 网站票每趟都当新票重写（脉經第2册 H-web-2 重复批，12-14 起 11 批）。
        def _read_file(self, batch: str):
            path = self.batch_path(batch)
            return _parse(path) if path.exists() else []

        _read_file.__doc__ = "（guji_manager.feedback.lenient_events 换上的）跳过不合 Event 模型的行，其余同 cv 原版。"
        EventLog._read_file = _read_file
    else:                                           # 旧 cv（没有 _read_file）：退回整个换 read（不并 decisions/）
        def read(self, batch: str, raw: bool = False):
            path = self.batch_path(batch)
            if not path.exists():
                return []
            out = _parse(path)
            return out if raw else self._gate(batch, out)

        read.__doc__ = "（guji_manager.feedback.lenient_events 换上的）跳过不合 Event 模型的行，其余同 cv 原版。"
        EventLog.read = read
    _install_decision_events(EventLog, Event)
    _INSTALLED = True
    return True


def _dec_record(e: dict, exc: Exception) -> dict:
    t = e.get("target") if isinstance(e.get("target"), dict) else {}
    p = e.get("payload") if isinstance(e.get("payload"), dict) else {}
    try:
        why = "；".join(f"{'.'.join(str(x) for x in er.get('loc', ())) or '（整条）'}：{er.get('msg')}" for er in exc.errors()[:3])
    except Exception:  # noqa: BLE001
        why = f"{type(exc).__name__}: {str(exc).splitlines()[0][:200] if str(exc) else ''}"
    anc = t.get("anchor") if isinstance(t.get("anchor"), dict) else {}
    return {"batch": e.get("batch"), "file": "decisions/（中心库表行）", "line": None, "id": e.get("id"), "key": t.get("key"),
            "u": p.get("u") if p.get("u") is not None else anc.get("u"), "actor": e.get("actor"), "why": "决定行还原事件失败：" + why}


def _files_sig(dr, root, files) -> tuple:
    """同 cv 决定缓存的签名：新版有 decision_files_sig；旧版（0.10.x）是各文件 (路径, 大小, mtime_ns)。"""
    f = getattr(dr, "decision_files_sig", None)
    if f is not None:
        return f(root)
    return tuple((str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in files)


def _install_decision_events(EventLog, Event) -> None:
    """决定行（decisions/ 表行）还原成 Event 时，cv 的 ``_decision_events`` 一条校验不过就整个抛，整本书收单停（12-24 殿本 collect
    连败四次：某条决定的 ``extra._ev.target`` 只剩 ``{anchor: {u, source_rev}}``，EventTarget 缺 step／key）。
    这里包一层：原版成功就原样；原版抛 ValidationError 才改走逐条校验——坏的跳过、记进跳过报告、stderr 醒目报数；
    跳过超过 ``GUJI_EVENTS_SKIP_DEC_MAX``（缺省 20）条仍整本停（成片坏了要有人知道）。结果写回 cv 的决定缓存，下次不再重算。"""
    import sys
    from pydantic import ValidationError
    from .._cv import feedback_events_mod as fe
    orig = getattr(EventLog, "_decision_events", None)
    if orig is None or getattr(orig, "_gm4_lenient", False):
        return

    def _decision_events(self):
        try:
            return orig(self)
        except ValidationError:
            pass
        from .._cv import decision_rows as dr
        decision_events_by_file_name, decision_files = dr.decision_events_by_file_name, dr.decision_files
        files = decision_files(self.root)
        grouped = decision_events_by_file_name(self.root, files) if files else {}
        out: dict = {}
        skipped = []
        n_human = 0
        for name, evs in grouped.items():
            ok = []
            for _f, e in evs:
                # 写入端把「人」写成 actor=human（合法值是 user／model／align）：payload 明记人裁的按 user 读，不丢这条裁定
                # （12-29 史記 H-sj-cluster-62 的 62 条整簇点选让整本收单停）。别的坏值照旧跳过。
                if e.get("actor") == "human" and (e.get("payload") or {}).get("level") == "human":
                    e = {**e, "actor": "user"}
                    n_human += 1
                try:
                    ok.append(Event.model_validate(e))
                except ValidationError as exc:
                    skipped.append((_f, e, exc))
            out[name] = ok
        try:
            mx = int(os.environ.get(DEC_MAX_ENV, DEC_MAX_DEFAULT))
        except ValueError:
            mx = DEC_MAX_DEFAULT
        if n_human:
            print(f"⚠ 决定行 {n_human} 条 actor=human，按 user 读（写入端请改）", file=sys.stderr)
        for _f, e, exc in skipped:
            _report(_dec_record(e, exc))
        if len(skipped) > mx:
            raise RuntimeError(f"决定行有 {len(skipped)} 条还原事件失败（超过上限 {mx}，整本停；前 3 条 id："
                               f"{[str(e.get('id')) for _f, e, _x in skipped[:3]]}）：成片格式不全，先查是谁写的")
        if skipped:
            print(f"⚠⚠ 决定行 {len(skipped)} 条格式不全（还原事件失败），已跳过、已记进跳过报告：{[str(e.get('id')) for _f, e, _x in skipped[:5]]}",
                  file=sys.stderr)
        fe._DECISION_CACHE[str(self.root)] = (_files_sig(dr, self.root, files), out)
        return out

    _decision_events._gm4_lenient = True
    EventLog._decision_events = _decision_events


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

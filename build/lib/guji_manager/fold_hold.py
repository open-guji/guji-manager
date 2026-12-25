"""册名折叠名单（``config/volume_fold_hold.jsonl``）：点名的格，`before` 及以前的**旧票**不读、不落字。

名单本来只有 cv 读决定表时过滤（decision_rows._fold_hold）；manager 把网站票写成事件（collect／cellvotes）和 land-web 快道落字时
不看它，旧册名（001）会员旧票照样被写进库、落进书文（脉经 1:14:9:16b 摇，12-17 land-web 落字，MJ 12-23 报）。
三处共用这一个判断：收单写事件（cli_cellvotes）、land-web（classify 前）、cv 读口（cv 自己的同名函数，语义一致）。
对所有书生效；没有名单文件＝不挡。"""
from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path

HOLD_FILE = "volume_fold_hold.jsonl"
PULL_PATH = f"config/{HOLD_FILE}"


def load(data_dir) -> dict[str, str]:
    """``<数据目录>/config/volume_fold_hold.jsonl`` → {规范格号: before（ISO，空串＝一律挡）}；没有文件给空 dict。"""
    out: dict[str, str] = {}
    try:
        p = Path(data_dir) / "config" / HOLD_FILE
        if not p.is_file():
            return out
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("cell_key"):
                    out[str(r["cell_key"])] = str(r.get("before") or "")
    except OSError:
        pass
    return out


def vote_iso(ts) -> str:
    """票时间（毫秒、秒或 ISO 串）→ ISO 串（UTC，到秒）；认不出给空串。"""
    if ts in (None, ""):
        return ""
    if isinstance(ts, str) and not ts.strip().isdigit():
        return ts.strip()[:19]
    try:
        n = float(ts)
    except (TypeError, ValueError):
        return ""
    if n > 1e11:
        n /= 1000.0
    return _dt.datetime.fromtimestamp(n, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def cell_key(vol: str, a: str) -> str:
    return f"{str(vol).lstrip('0') or '0'}:{a}"


def blocks(hold: dict[str, str] | None, key: str, ts) -> bool:
    """这格在名单里、且这张票不晚于 `before`（没写 `before` 一律挡；票时间读不出时按挡）。"""
    if not hold or key not in hold:
        return False
    cut = hold[key]
    t = vote_iso(ts)
    return not cut or not t or t[:19] <= cut[:19]

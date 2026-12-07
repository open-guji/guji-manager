"""json／jsonl／tsv 读写。口径照包里已有的多数副本：一律 utf-8、``ensure_ascii=False``（中文原样）。

- ``read_json``：读不出、0 字节、写坏了都回 ``default``（原 ``land.read_json`` 的约定：状态文件坏了当没有，调用方重生成）。
- ``write_text_atomic``／``write_json_atomic``：先写 ``<名>.tmp`` 再 ``os.replace``，盘满写一半不留 0 字节文件（原 ``land.atomic_write``）。
- jsonl：一行一个对象，空行跳过；写时每行以 ``\\n`` 结尾。
- tsv：``csv`` 模块、制表符分隔、``newline=""`` 打开；读成 ``list[dict]``，写时多出的键忽略。
  ``lineterminator`` 默认用 csv 的 ``"\\r\\n"``（包里多数 ``write_tsv`` 副本没改它）；要纯 ``\\n`` 显式传。
"""
from __future__ import annotations

import csv
import json
import os
from collections.abc import Iterable
from pathlib import Path


def read_json(path: str | Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_text_atomic(path: str | Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def write_json_atomic(path: str | Path, obj, *, indent: int | None = 1, sort_keys: bool = False) -> None:
    write_text_atomic(path, json.dumps(obj, ensure_ascii=False, indent=indent, sort_keys=sort_keys) + "\n")


def read_jsonl(path: str | Path, *, missing_ok: bool = False) -> list:
    p = Path(path)
    if missing_ok and not p.exists():
        return []
    return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def write_jsonl(path: str | Path, rows: Iterable, *, sort_keys: bool = False) -> int:
    """写 jsonl，返回行数。父目录不在就建。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(r, ensure_ascii=False, sort_keys=sort_keys) + "\n" for r in rows]
    p.write_text("".join(lines), encoding="utf-8")
    return len(lines)


def read_tsv(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def write_tsv(path: str | Path, rows: Iterable[dict], cols: list[str] | None = None, *,
              lineterminator: str = "\r\n") -> None:
    """``cols`` 不给就取第一行的键（没有行就只建空文件）。父目录不在就建。"""
    rows = list(rows)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    cols = list(cols) if cols is not None else (list(rows[0]) if rows else None)
    with open(p, "w", encoding="utf-8", newline="") as f:
        if cols is None:
            return
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t", extrasaction="ignore", lineterminator=lineterminator)
        w.writeheader()
        w.writerows(rows)

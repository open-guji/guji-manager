# -*- coding: utf-8 -*-
"""排除名单按页图摘要生效的统一判断（GM2 12-26，CV0 v0.12.46 同口径）。

排除行顶层可带 ``page_sha256``＝该页原图 sha256 十六进制（同 book-text cord ``pages[].image.sha256``、
``ops/exclusion_audit.stamp``）。摘要和现行页图不符＝页图换过，旧行指的格地址套不到新图：

- 规则行（``origin`` 不是 human）：不再排除（``rule_off``）；
- 人裁行（``origin == human``）：仍挡住机器放行，但退待审，疑问码 ``excl_page_changed``（``human_pending``）；
- 没带摘要、或查不到现行摘要的行：照旧生效（``live``）。

名单读取处一律走 ``partition`` / ``effective_rows`` / ``changed_rows``，不要各写一份。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Iterable

DOUBT = "excl_page_changed"
ShaOf = Callable[[str, int], "str | None"]     # (册, 页) → 现行页图 sha256


def is_human_row(r: dict) -> bool:
    return str(r.get("origin") or "") == "human"


def split_id(iid: str) -> tuple[str, int] | None:
    """实例 id ``<册>:<页>:<列>:<格>`` → (册, 页)。"""
    p = str(iid).split(":")
    if len(p) < 2:
        return None
    try:
        return p[0], int(p[1])
    except ValueError:
        return None


def page_changed(r: dict, sha_of: ShaOf | None) -> bool:
    """行带了 page_sha256、查得到现行摘要、而且两者不符。"""
    s = r.get("page_sha256")
    if not s or sha_of is None:
        return False
    k = split_id(r.get("instance_id", ""))
    if not k:
        return False
    cur = sha_of(*k)
    return bool(cur) and str(cur).lower() != str(s).lower()


def partition(rows: Iterable[dict], sha_of: ShaOf | None) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {"live": [], "rule_off": [], "human_pending": []}
    for r in rows:
        if not page_changed(r, sha_of):
            out["live"].append(r)
        elif is_human_row(r):
            out["human_pending"].append(r)
        else:
            out["rule_off"].append(r)
    return out


def effective_rows(rows: Iterable[dict], sha_of: ShaOf | None) -> list[dict]:
    """还在排除（挡机器放行）的行：没换图的 ＋ 换图了的人裁行。规则行换图后不再排除。"""
    p = partition(rows, sha_of)
    return p["live"] + p["human_pending"]


def changed_rows(rows: Iterable[dict], sha_of: ShaOf | None) -> list[dict]:
    """换过图的行（规则行＋人裁行），只列清单用（apply_crop_exclusions 不撤这些）。"""
    p = partition(rows, sha_of)
    return p["rule_off"] + p["human_pending"]


def read_rows(path: Path | str) -> list[dict]:
    return [json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]


def sha_of_cord(book_text: Path | str, text_id: str) -> ShaOf:
    """从 book-text cord.json 取现行页图摘要（缓存按册）。"""
    cache: dict[str, dict[int, str]] = {}

    def f(vol: str, page: int) -> str | None:
        if vol not in cache:
            m: dict[int, str] = {}
            base = Path(book_text) / "Book" / text_id[-3] / text_id[-2] / text_id[-1] / text_id / "default"
            for name in (f"{int(vol):02d}", str(int(vol)), f"{int(vol):03d}"):
                fp = base / f"{name}.cord.json"
                if fp.is_file():
                    for pg in json.loads(fp.read_text(encoding="utf-8")).get("pages") or []:
                        s = (pg.get("image") or {}).get("sha256")
                        if s:
                            m[int(pg["page"])] = s
                    break
            cache[vol] = m
        return cache[vol].get(page)
    return f


def default_sha_of() -> ShaOf | None:
    """正式入口用：工作区 id 取自 GUJI_WORKSPACE/workspace.yaml，书文仓取自 GUJI_BOOK_TEXT；缺一个就返回 None（照旧）。"""
    import os
    import re
    bt, ws = os.environ.get("GUJI_BOOK_TEXT"), os.environ.get("GUJI_WORKSPACE")
    if not bt or not ws:
        return None
    y = Path(ws) / "workspace.yaml"
    if not y.is_file():
        return None
    m = re.search(r"^id:\s*['\"]?([0-9a-z]+)", y.read_text(encoding="utf-8"), re.M)
    return sha_of_cord(bt, m.group(1)) if m else None

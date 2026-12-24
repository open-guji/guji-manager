"""读一章网站待审（读者侧口径）的唯一入口：走 Worker ``/v1/web/pending-doc``，不再打网站的 ``/api/pending``（Web 12-24：只改读，
投票／提交／确认仍走原来的口）。字段与原口一致（``cells`` 等）。

- 没有待审条目时 Worker 回 200＋``{"found": false}``（不是 404）：本函数补成 ``cells: []``，调用方看 ``found`` 区分；
- 读失败（网络、非 200、令牌缺、不是 JSON）抛 ``PendingDocError``，**不能当成「没有待审」**；
- 口没有缓存，同一章别循环反复读；``/v1/web/pending-chapters``（每次约 156 万行，一天最多一次）、
  ``pending-live-index``（约 13 万行）别轮询，本文件不碰。
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

DIANBEN_ID = "96mid1ogzk"


class PendingDocError(RuntimeError):
    pass


def vol_of(text_id: str, n: int) -> str:
    """网站册号写法：殿本两位（超 99 自然三位），其余书三位。"""
    return f"{int(n):02d}" if text_id == DIANBEN_ID else f"{int(n):03d}"


def pending_doc_url(book: str, vol: str, base: str | None = None) -> str:
    b = (base or os.environ.get("GUJI_DATA_URL") or "https://data.open-guji.com").rstrip("/")
    return f"{b}/v1/web/pending-doc?" + urllib.parse.urlencode({"book": book, "vol": vol})


def fetch_pending_doc(book: str, vol: str, *, src: str | None = None, script: str = "guji-manager-pending-doc", timeout: float = 60, opener=None) -> dict:
    """读一章待审文档。``vol`` 是网站册号字符串（用 `vol_of` 或自己给）。返回 dict，必含 ``found``（bool）与 ``cells``（list）。"""
    tok = os.environ.get("GUJI_DATA_TOKEN_READ") or os.environ.get("GUJI_DATA_TOKEN") or ""
    if not tok:
        raise PendingDocError("缺 GUJI_DATA_TOKEN_READ，读不了待审（不能当成没有待审）")
    if src is None:
        from .datastore.d1conn import query_src
        src = query_src()
    req = urllib.request.Request(pending_doc_url(book, vol), headers={
        "Authorization": "Bearer " + tok, "x-guji-src": src, "User-Agent": script})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
            doc = json.load(r)
    except Exception as e:  # noqa: BLE001
        raise PendingDocError(f"读待审失败 {book}/{vol}：{type(e).__name__}: {str(e)[:150]}") from e
    if not isinstance(doc, dict):
        raise PendingDocError(f"待审返回不是对象 {book}/{vol}")
    if doc.get("found") is False:
        return {**doc, "found": False, "cells": []}
    doc.setdefault("found", True)
    return doc


def probe_site(text_id: str, vol: str, worker_doc: dict, *, site: str = "https://www.openguji.com", timeout: float = 30) -> str | None:
    """站点探测（每次发站只抽一章）：读网站 /api/pending，和 Worker 那份比 cells 的格号集合；一致返回 None，
    不一致或读不到返回一句告警。**只告警、不拦收单**，本函数不抛异常。"""
    try:
        req = urllib.request.Request(f"{site}/api/pending?" + urllib.parse.urlencode({"book": text_id, "vol": vol}),
                                     headers={"User-Agent": "guji-manager-pending-probe"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            site_doc = json.load(r)
        key = lambda d: {str(c.get("cell") or c.get("id")) for c in (d.get("cells") or []) if isinstance(c, dict)}  # noqa: E731
        a, b = key(site_doc), key(worker_doc)
        if a == b:
            return None
        return (f"站点探测 {text_id}/{vol}：网站 {len(a)} 格、Worker {len(b)} 格，不一致"
                f"（只在网站 {sorted(a - b)[:5]}；只在 Worker {sorted(b - a)[:5]}）")
    except Exception as e:  # noqa: BLE001
        return f"站点探测 {text_id}/{vol} 失败（只告警）：{type(e).__name__}: {str(e)[:120]}"

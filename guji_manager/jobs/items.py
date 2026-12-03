"""bench 单的逐条结果（items.jsonl）写回任务结果的打包／解包。

结果行 data 里：``items_head``（前 200 KB 原文，人看）、``items_total``（行数）；
超过 200 KB 时整份 gzip＋base64 放 ``items_gz``（12-02 史記 decide 2951 行只回了 1527 行，CV0 要逐格比全）。
``items_truncated`` 只在整份也放不下（压缩后仍超 ``GZ_MAX``）时为真——这时只有前 200 KB。
metrics 一直是 bench 在执行方按全量 items 算好的，与这里存多少无关。
"""
from __future__ import annotations

import base64
import gzip

HEAD = 200_000
GZ_MAX = 1_200_000          # base64 后的字节；任务库 D1 一行上限 2 MB，连 items_head（200 KB）、report（20 KB）、result 留余量


def pack(txt: str) -> dict:
    d = {"items_head": txt[:HEAD], "items_total": txt.count("\n"), "items_truncated": False}
    if len(txt) > HEAD:
        gz = base64.b64encode(gzip.compress(txt.encode("utf-8"), 9, mtime=0)).decode("ascii")
        if len(gz) <= GZ_MAX:
            d["items_gz"] = gz
        else:
            d["items_truncated"] = True
    return d


def unpack(data: dict) -> tuple[str, bool]:
    """→ (逐条结果原文, 是否完整)。旧单（v0.7.78 前）超 200 KB 的只有前 200 KB。"""
    if data.get("items_gz"):
        return gzip.decompress(base64.b64decode(data["items_gz"])).decode("utf-8"), True
    head = data.get("items_head") or ""
    return head, len(head) < HEAD and not data.get("items_truncated")

"""B 级交书线前核：候选包在重算页上的定字结果与铺底包（现行 main）逐格比，一格没变就不交书线（GM2 12-06）。

缘起：字形库触发首批（𡨥 刻例改，#22533–22539）4 册候选包与 main 逐格相同，白占书线过闸。
只比定字步（char_decide／老 cv 的 seed_admit）每格的 (字, 放行)；读不到包、页或格式不认识 → None（照旧交书线）。"""
from __future__ import annotations

import io
import json
import tarfile

DECIDE_DIRS = ("char_decide", "seed_admit")


def _pages(ws: str, vol: str, label: str, pages, src=None) -> dict[int, dict] | None:
    from ..datastore import packs as P
    src = src or P._client()
    name = f"{P._prefix(ws, vol)}/{label}"
    man, bucket = P._read_manifest(src, name)
    buf = io.BytesIO()
    for chunk in (P._parts_in_order(src, name, man["parts"], bucket) if bucket
                  else P._parts_in_order(src, name, man["parts"])):
        buf.write(chunk)
    buf.seek(0)
    want = {f"{vol}/{d}/p{int(p):04d}.json": int(p) for d in DECIDE_DIRS for p in pages}
    out: dict[int, dict] = {}
    with tarfile.open(fileobj=buf, mode="r:gz") as tf:
        for m in tf.getmembers():
            p = want.get(m.name)
            if p is None or not m.isfile():
                continue
            doc = json.load(tf.extractfile(m))
            body = next((doc[k] for k in DECIDE_DIRS if k in doc), None)
            if not isinstance(body, dict):
                return None
            out[p] = {x.get("id"): (x.get("char"), x.get("admit"))
                      for c in body.get("columns") or [] for x in (c.get("cells") or c.get("chars") or [])}
    return out if set(out) == {int(p) for p in pages} else None


def changed_cells(ws: str, vol: str, pages, base: str | None, cand: str | None, src=None) -> list | None:
    """→ 变了的格 [(格号, 旧, 新)]；空表＝逐格相同；None＝核不了（照旧交书线）。"""
    if not base or not cand or not pages:
        return None
    try:
        a = _pages(ws, vol, base, pages, src)
        b = _pages(ws, vol, cand, pages, src)
    except Exception:  # noqa: BLE001 —— 取不到包：核不了，不拦
        return None
    if a is None or b is None:
        return None
    out = []
    for p in sorted(b):
        for k in sorted(set(a[p]) | set(b[p]), key=str):
            if a[p].get(k) != b[p].get(k):
                out.append((k, a[p].get(k), b[p].get(k)))
    return out

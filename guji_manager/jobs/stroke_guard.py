"""笔画归属表守卫：册的现行 main 包带 ``stroke_move`` 旗（row_segment 的 alt_columns[].flags，说明出包时读了本机的
``corpus/stroke_moves/<册>.jsonl``），而中心库里没有这张表时，从 row_segment 起的局部重跑会在没有表的机器上静默少挪格界
（12-28：晋书 25 册、宋书 25 册的现行包都是这样）。交单预检拦这种单；整册从头到尾跑不拦（出表那步会重出）。
读不出（包读不到、库读不到）只警告，不拦。"""
from __future__ import annotations

import gzip
import io
import json
import re
import tarfile

TABLE = "corpus/stroke_moves/{vol}.jsonl"
_CACHE: dict[tuple[str, str, str], int] = {}


def _has_flag(o) -> bool:
    if isinstance(o, dict):
        for k, v in o.items():
            if k == "flags" and isinstance(v, list) and any(str(x).startswith("stroke_move") for x in v):
                return True
            if _has_flag(v):
                return True
    elif isinstance(o, list):
        return any(_has_flag(x) for x in o)
    return False


def main_flag_pages(ws: str, vol: str, src=None) -> int | None:
    """现行 main 包里带 stroke_move 旗的页数；册没有 main 包 → 0；读不出 → None。"""
    try:
        from ..datastore import packs as PK
        src = src or PK._client()
        ptr = PK.main_pointer(vol, src, ws=ws)
        if ptr is None:
            return 0
        key = (ws, vol, ptr[1])
        if key in _CACHE:
            return _CACHE[key]
        name = f"{PK._prefix(ws, vol)}/{ptr[1]}"
        man, bucket = PK._read_manifest(src, name)
        parts = PK._parts_in_order(src, name, man["parts"], bucket) if bucket else PK._parts_in_order(src, name, man["parts"])
        buf = io.BytesIO()
        for chunk in parts:
            buf.write(chunk)
        buf.seek(0)
        n = 0
        with tarfile.open(fileobj=buf, mode="r:gz") as tf:
            for m in tf:
                if m.isfile() and re.fullmatch(rf"{re.escape(vol)}/row_segment/p\d+\.json", m.name):
                    try:
                        if _has_flag(json.loads(tf.extractfile(m).read().decode("utf-8"))):
                            n += 1
                    except (ValueError, OSError):
                        continue
        _CACHE[key] = n
        return n
    except BaseException:  # noqa: BLE001 —— 没配连库（SystemExit）也接住
        return None


def check(spec: dict, ws: str, vol: str, table_in_db, res, flag_pages=main_flag_pages) -> None:
    """``table_in_db(rel) -> bool|None``（None＝读不出）。只在 steps.from 是 row_segment 时核。"""
    frm = (spec.get("steps") or {}).get("from")
    if frm != "row_segment":
        return
    rel = TABLE.format(vol=vol)
    have = table_in_db(rel)
    if have:
        res.checked.append("笔画归属表在库")
        return
    n = flag_pages(ws, vol)
    if n is None or have is None:
        res.warnings.append(f"{vol}：从 row_segment 起跑，读不出现行 main 包有没有 stroke_move 旗、或库里有没有 {rel}，笔画归属表预检没做")
        return
    if n > 0:
        res.problems.append(
            f"{vol}：现行 main 包有 {n} 页带 stroke_move 旗（出包时读了笔画归属表），但中心库里没有 {rel}；"
            f"从 row_segment 起跑会在没有表的机器上少挪格界，产物与现行包不一致。要么整册从头到尾跑（出表那步会重出），要么等 GM2 把表推进中心库后重交（推表前别交这类单）")
    else:
        res.checked.append("笔画归属表：现行包不带旗")

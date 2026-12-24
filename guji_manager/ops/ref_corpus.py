"""参校本全文自动取：缺 ``corpus/*_wyg_daizhige.txt`` 时，从殆知阁 jsonl 分片现拼（GM2 12-24）。

中心库每个工作区的 ``corpus/daizhige/<NNNN>.jsonl``（一叶一条记录）就是参校本原料；``*_wyg_daizhige.txt`` 是
``gen_corpus.py`` 用同一批记录拼的读序文本。这里按同一读序拼汉字串（半叶先右后左、注文右列先于左列、只留汉字），
对列首缺字（口径 F）这种「只要连续字串」的检查够用。

``ref_text(data, ws)``：本机有 jsonl 就拼；没有就从中心库取（Worker ``GET /v1/files``，read 令牌；单文件 >30 MB 取不到）；
都不行返回 None（调用方印「未核」，写明原因见 ``LAST_WHY``）。
书名过滤：取记录里最多的书名的主名（``__`` 前），收主名本身和 ``主名__*``，不收「…補注」之类别的书。
"""
from __future__ import annotations

import collections
import glob
import json
import re
from pathlib import Path

LAST_WHY = ""
_SKIP = {"layout_slots", "page_map"}
_KEEP = re.compile(r'[\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003ffff\U000f0000-\U000fffff□○]')


def _jsonl_files(data: str, ws: str) -> list[str]:
    return sorted(f for f in glob.glob(f"{data}/{ws}/corpus/daizhige/*.jsonl") if Path(f).stem not in _SKIP)


def fetch_missing(data: str, ws: str) -> bool:
    """本机没有 jsonl 分片时，从中心库取（只读）。取到返回 True。"""
    global LAST_WHY
    try:
        from ..datastore.connect import connect
        from ..datastore.d1conn import query_source
        from .._cv import WorkerSource
        with query_source("manager/ref-corpus"):
            cur = connect().cursor()
            cur.execute("SELECT src_path FROM corpus_files WHERE ws = %s AND src_path LIKE %s", [ws, "corpus/daizhige/%.jsonl"])
            paths = [r[0] for r in cur.fetchall() if Path(r[0]).stem not in _SKIP]
        if not paths:
            LAST_WHY = "中心库没有 corpus/daizhige 分片"
            return False
        src = WorkerSource()
        for x in paths:
            r = src._call("GET", "/v1/files", query={"ws": ws, "src_path": x})
            if not isinstance(r, dict) or "text" not in r:
                LAST_WHY = f"{x} 取不到（>30 MB 或接口不支持）"
                return False
            out = Path(data) / ws / x
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(r["text"], encoding="utf-8")
        return True
    except (Exception, SystemExit) as e:        # noqa: BLE001  连库没令牌是 SystemExit，也当「取不到」
        LAST_WHY = f"取分片失败（{type(e).__name__}）"
        return False


def build(files: list[str]) -> str | None:
    recs = []
    for f in files:
        for line in open(f, encoding="utf-8"):
            if line.strip():
                recs.append(json.loads(line))
    names = collections.Counter(((r.get("book") or {}).get("name") or "") for r in recs if r.get("cols") and not r.get("cover"))
    if not names:
        return None
    base = names.most_common(1)[0][0].split("__")[0]
    out = []
    for d in recs:
        n = (d.get("book") or {}).get("name") or ""
        if (n != base and not n.startswith(base + "__")) or d.get("cover") or not d.get("cols"):
            continue
        ncol = (d.get("geom") or {}).get("ncol", 8)
        by = {c["no"]: c for c in d["cols"]}
        for h in (0, 1):
            for k in range(h * ncol, (h + 1) * ncol):
                for run in (by.get(k) or {}).get("runs", []):
                    if run.get("t") == "note":
                        for side in ("r", "l"):
                            out.extend(s for _off, s in run.get(side) or [])
                    else:
                        out.append(run.get("s", ""))
    return "".join(_KEEP.findall("".join(out))) or None


def ref_text(data: str, ws: str) -> str | None:
    global LAST_WHY
    LAST_WHY = ""
    files = _jsonl_files(data, ws)
    if not files and not fetch_missing(data, ws):
        return None
    files = _jsonl_files(data, ws)
    if not files:
        LAST_WHY = LAST_WHY or "没有 corpus/daizhige 分片"
        return None
    t = build(files)
    if not t:
        LAST_WHY = "分片里没有可用的正文记录"
    return t

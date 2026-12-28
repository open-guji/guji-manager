"""跑单收尾把笔画归属表 ``corpus/stroke_moves/<册>.jsonl`` 推上中心库（GM2 12-28，GM4 五条条件，CV0 定）。

cv 的 ``core/stroke_moves.py`` 写「随 corpus 进中心库，换机器重跑不用重出」，但执行机跑单只把它留在本机副本，库里一个都没有，
副本因此一直报「有没推」。这里补上推库那一步：

- 本册没有表：什么都不做。
- 库里没有同名表：推。库里的和本机一样：不推。库里的和本机不同：本机若是从库里那一版改出来的（状态基准 sha＝库里的 sha）就推（正常更新），
  否则（库里被别人改过）**不覆盖**，写警告，由人核。
- 推后读回：库里 sha 必须等于本机 sha；不等就抛错，单子算失败（没推成不算成功）。
- 只在会标 main 的正式单做（调用方判），试跑／回放／no-main 的表不进库。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Callable

DIR = "corpus/stroke_moves"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    h.update(Path(p).read_bytes())
    return h.hexdigest()


def candidate_rels(book: str) -> list[str]:
    b = str(book)
    names = list(dict.fromkeys([b, b.lstrip("0") or "0", b.zfill(2), b.zfill(3)]))
    return [f"{DIR}/{n}.jsonl" for n in names]


def run(data: Path, book: str, db_sha: Callable[[str], str | None], push: Callable[[str], int], say: Callable[..., None],
        base_sha: Callable[[str], str | None]) -> dict:
    """返回 {status, rel, lines, bytes, sha}；status ∈ none／same／pushed／conflict。推失败或读回不一致抛 RuntimeError。"""
    rel = next((r for r in candidate_rels(book) if (Path(data) / r).is_file()), None)
    if rel is None:
        return {"status": "none"}
    f = Path(data) / rel
    sha = _sha(f)
    raw = f.read_bytes()
    lines = sum(1 for ln in raw.splitlines() if ln.strip())
    info = {"rel": rel, "lines": lines, "bytes": len(raw), "sha": sha}
    have = db_sha(rel)
    if have == sha:
        return {**info, "status": "same"}
    if have is not None and base_sha(rel) != have:
        say(f"笔画归属表 {rel}：库里已有同名表且内容不同（库 {have[:12]}，本机 {sha[:12]}，本机不是从库里那一版改出来的），不覆盖，请人核", level="warn")
        return {**info, "status": "conflict", "db_sha": have}
    rc = push(rel)
    if rc:
        raise RuntimeError(f"笔画归属表 {rel} 推中心库失败（返回码 {rc}）")
    back = db_sha(rel)
    if back != sha:
        raise RuntimeError(f"笔画归属表 {rel} 推后读回不一致：库里 {str(back)[:12]}，本机 {sha[:12]}")
    say(f"笔画归属表 {rel} 已推中心库并读回一致：{lines} 行、{len(raw)} 字节")
    return {**info, "status": "pushed"}

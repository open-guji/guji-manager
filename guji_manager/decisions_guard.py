"""git 模式书：本机 ``feedback/decisions`` 缓存有没有把中心库 text_decision 的人裁都带上。

git 书的单字决定真源仍在中心库（D1 text_decision），书仓里没有它；收单、落字、对账都靠 cv 读本机缓存判断「这格有没有人裁」。
缓存落错地方或落后，就会把读者票落到人裁上（2027-01-01 康熙 03：9 格人裁「增」被票「増」盖掉）。
这里在落字前直接问中心库这册 level=human 的行 id，对本机缓存逐条核：缺任何一条、或问不到中心库，都拒落（不许当没有）。
只对 git 模式的书生效（别的书走 db pull 的旧保证）。
"""
from __future__ import annotations

import json
from pathlib import Path


class DecisionsStale(RuntimeError):
    """本机决定缓存比中心库少（或中心库问不到）：不能判断谁是最新人裁。"""


def central_human_ids(ws: str, book: str, *, branch: str = "main", client=None) -> set[str]:
    from .decisions_client import DecisionsClient
    dc = client or DecisionsClient(branch=branch)
    ids: set[str] = set()
    seq = 0
    while True:
        rows, seq, more = dc.rows_page(ws, since_seq=seq, level="human", book=book)
        ids |= {str(r["id"]) for r in rows if r.get("id")}
        if not more:
            return ids


def local_ids(data: Path, book: str) -> set[str]:
    from .human_follow import spelling_files
    out: set[str] = set()
    for f, _ in spelling_files(data, book):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    out.add(str(json.loads(line).get("id")))
                except ValueError:
                    continue
    return out


def check(ws_dir: Path, book: str, *, branch: str = "main", client=None) -> None:
    """git 模式书落字前核本机决定缓存；不是 git 模式直接返回。有问题抛 ``DecisionsStale``。"""
    from .datastore import gitmode
    if not gitmode.is_git_mode(ws_dir):
        return
    from ._cv import workspace_id
    from .datastore.workcopy import data_dir
    ws = str(workspace_id(Path(ws_dir)))
    try:
        central = central_human_ids(ws, book, branch=branch, client=client)
    except Exception as e:  # noqa: BLE001
        raise DecisionsStale(f"册 {book}：问不到中心库决定表（{type(e).__name__}: {str(e)[:150]}），无法确认最新人裁，不落字") from e
    have = local_ids(Path(data_dir(ws_dir)), book)
    missing = sorted(central - have)
    if missing:
        raise DecisionsStale(
            f"册 {book}：中心库有 {len(central)} 条人裁，本机决定缓存（feedback/decisions）缺 {len(missing)} 条"
            f"（如 {missing[:3]}）：git 书的决定没拉到书仓里，先 guji db pull（等 cv0/git-decisions 那版落点修复）再收；不落字")

"""异体字对分类器放行通道 ``pair_clf`` 的 manager 侧口径（CV4 12-24 cv 988b3b65，协调者 22:33Z 定口径；非用户原话）。

三条：
1. 没登记的通道名一律不放：lib_backfill 只收 ``channels`` 里列的通道，本模块只管 ``pair_clf`` 与 ``pair_clf_admit_conflict`` 这两个新名字。
2. 同义异体对只有用户点选，或**用户验收过**的分类器能定：验收前 ``pair_clf`` 的格一律当待审（本模块 ``unaccepted``）。
   验收记在 ``config/pair_clf_accepted.json``：``{"clf": "<pair_clf.json 权重指纹>", "accepted": {"<书id>": ["髙高", …]}}``（缺省空＝没有任何书、任何对验收过）。
   只认 ``evidence.pair_clf_admit.clf`` 与 ``clf`` 相同的格，权重换了旧验收作废（CV4 22:35Z）；名单是 cv 侧过关清单（``config/groups/pair_clf_admit.yaml``）的**子集**，不一致以 manager 为准，``subset_problems`` 报不是子集的条目。
3. 这类字不进字形库（CV3 57d9fa40 口径；``ops.lib_backfill.released_by_pair_form`` 已挡，本模块的 ``is_pair_clf`` 是同一判法）。
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

PAIR_CLF_CHANNEL = "pair_clf"
PAIR_CLF_CONFLICT_CODE = "pair_clf_admit_conflict"      # 待审疑问码：整理本字／坐标对位字／库首位是该对另一个字，留审（evidence.pair_clf_admit_conflict）
_CFG = Path(__file__).with_name("config") / "pair_clf_accepted.json"


def is_pair_clf(rec: dict | None) -> bool:
    """这格是不是靠异体分类器放行的（通道名，或 evidence 里带 pair_clf_admit）。rec＝产物 char_decide 的一格记录。"""
    r = rec or {}
    ev = r.get("evidence") or {}
    return bool(r.get("channel") == PAIR_CLF_CHANNEL or ev.get("pair_clf_admit"))


@lru_cache(maxsize=1)
def _cfg() -> dict:
    try:
        d = json.loads(_CFG.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _accepted() -> dict[str, frozenset]:
    d = _cfg().get("accepted") or {}
    return {str(b): frozenset(str(p) for p in (ps or [])) for b, ps in d.items()}


def _accepted_clf() -> str | None:
    return _cfg().get("clf") or None


def accepted(book: str | None, pair: str | None, clf: str | None = None) -> bool:
    """这本书、这一对、这版权重的分类器放行是不是用户验收过。读不到配置、没列、没给权重指纹或指纹不同＝没验收。"""
    fp = _accepted_clf()
    return bool(book and pair and fp and clf == fp and str(pair) in _accepted().get(str(book), frozenset()))


def subset_problems(mine: dict, cv_admit: dict) -> list[str]:
    """manager 验收名单 ``mine``（{"clf","accepted"}）是不是 cv 过关清单 ``cv_admit``（pair_clf_admit/1：clf、pairs{对:{books:{书:{…}}}}）的子集。
    返回问题列表（空＝是子集）：权重指纹不同、某书某对不在 cv 清单里。"""
    out: list[str] = []
    acc = (mine or {}).get("accepted") or {}
    if acc and (mine or {}).get("clf") != (cv_admit or {}).get("clf"):
        out.append(f"权重指纹不同：manager {(mine or {}).get('clf')!r} ≠ cv {(cv_admit or {}).get('clf')!r}")
    pairs = (cv_admit or {}).get("pairs") or {}
    for b, ps in sorted(acc.items()):
        for p in ps or []:
            if b not in ((pairs.get(p) or {}).get("books") or {}):
                out.append(f"{b} 的 {p} 不在 cv 过关清单里")
    return out


def _pair_of(rec: dict) -> str | None:
    p = ((rec.get("evidence") or {}).get("pair_clf_admit") or {}).get("pair")
    return "".join(p) if isinstance(p, (list, tuple)) else (str(p) if p else None)


def unaccepted(rec: dict | None, book: str | None = None) -> bool:
    """靠分类器放行、但用户还没验收（这本书这一对）：按待审处理，不落书文、不算已放行。非 pair_clf 的格恒为 False。"""
    clf = (((rec or {}).get("evidence") or {}).get("pair_clf_admit") or {}).get("clf")
    return is_pair_clf(rec) and not accepted(book, _pair_of(rec or {}), clf)

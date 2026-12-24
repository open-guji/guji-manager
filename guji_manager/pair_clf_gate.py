"""异体字对分类器放行通道 ``pair_clf`` 的 manager 侧口径（CV4 12-24 cv 988b3b65，协调者 22:33Z 定口径；非用户原话）。

三条：
1. 没登记的通道名一律不放：lib_backfill 只收 ``channels`` 里列的通道，本模块只管 ``pair_clf`` 与 ``pair_clf_admit_conflict`` 这两个新名字。
2. 同义异体对只有用户点选，或过关的分类器能定：验收前 ``pair_clf`` 的格一律当待审（本模块 ``unaccepted``）。
   验收只读 CV3 的过关清单（真源一份，cv 与 manager 都读它，不另存名单；CV0 22:37Z 定稿，依据是 KX 转述的用户的话）：只认 ``evidence.pair_clf_admit.clf`` 与清单指纹相同的格；
   读不到、缺列、指纹不一致一律不放；每个「字对×书」考题≥30 格零错，开通的对合并上界≤1%；被停放的书×对不放。
   每个字对×书第一次落书文前先把放行清单报协调者（流程，不在代码里）。
3. 这类字不进字形库（CV3 57d9fa40 口径；``ops.lib_backfill.released_by_pair_form`` 已挡，本模块的 ``is_pair_clf`` 是同一判法）。
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

PAIR_CLF_CHANNEL = "pair_clf"
PAIR_CLF_CONFLICT_CODE = "pair_clf_admit_conflict"      # 待审疑问码：整理本字／坐标对位字／库首位是该对另一个字，留审（evidence.pair_clf_admit_conflict）


def is_pair_clf(rec: dict | None) -> bool:
    """这格是不是靠异体分类器放行的（通道名，或 evidence 里带 pair_clf_admit）。rec＝产物 char_decide 的一格记录。"""
    r = rec or {}
    ev = r.get("evidence") or {}
    return bool(r.get("channel") == PAIR_CLF_CHANNEL or ev.get("pair_clf_admit"))


#: 过关清单（CV3 用脚本出，真源只此一份；CV0 22:37Z 定稿，依据是 KX 转述的用户的话，非用户在本项目所说）：
#: TSV，表头必须有这七列，缺一列整份不收：权重指纹 clf、字对 pair、书 book（工作区 id）、考题数 n_exam、错数 n_wrong、上界 upper（95%，0~1）、考题清单位置 exam_path。
#: 位置：环境变量 GUJI_PAIR_CLF_PASSLIST（缺省关＝没有任何对过关）。验收只看没拿来训练的用户点选。
PASSLIST_COLS = ("clf", "pair", "book", "n_exam", "n_wrong", "upper", "exam_path")
MIN_EXAM = 30            # 每个「字对×书」至少这么多格考题、零错
MAX_MERGED_UPPER = 0.01  # 开通的对合并错率上界
#: 书×对停放名单（落过后用户点出不同的字，该对在该书自动停放并退回本批；``GUJI_PAIR_CLF_STOPPED`` 指向的 JSON：{"<书>": ["髙高", …]}）
STOPPED_ENV = "GUJI_PAIR_CLF_STOPPED"


def _read_passlist(path: str | None) -> tuple[str | None, dict]:
    """→ (权重指纹, {(书, 对)}) 通过项；读不到、缺列、指纹不止一个、行不合格＝都不放（返回空）。"""
    import csv, os
    path = path or os.environ.get("GUJI_PAIR_CLF_PASSLIST")
    if not path:
        return None, {}
    try:
        with open(path, encoding="utf-8", newline="") as f:
            rd = csv.DictReader(f, delimiter="\t")
            if not rd.fieldnames or any(c not in rd.fieldnames for c in PASSLIST_COLS):
                return None, {}
            rows = [r for r in rd if r.get("clf")]
    except OSError:
        return None, {}
    fps = {r["clf"] for r in rows}
    if len(fps) != 1:
        return None, {}
    ok: dict = {}
    for r in rows:
        try:
            n, w, up = int(r["n_exam"]), int(r["n_wrong"]), float(r["upper"])
        except (ValueError, TypeError):
            continue
        if any(not (r.get(c) or "").strip() for c in PASSLIST_COLS) or n < MIN_EXAM or w != 0 or not (0 <= up <= 1):
            continue
        ok[(r["book"].strip(), r["pair"].strip())] = n
    # 合并：全部开通的对 0 错、合并 95% 上界 = 1-0.05^(1/N) 须 ≤ 1%（N≥299）；不够就一对都不开
    N = sum(ok.values())
    if not ok or 1 - 0.05 ** (1 / N) > MAX_MERGED_UPPER:
        return next(iter(fps)), {}
    return next(iter(fps)), ok


def _stopped(book: str | None, pair: str | None) -> bool:
    import os
    p = os.environ.get(STOPPED_ENV)
    if not p:
        return False
    try:
        return str(pair) in {str(x) for x in (json.loads(Path(p).read_text(encoding="utf-8")).get(str(book)) or [])}
    except (OSError, ValueError, AttributeError):
        return False


def accepted(book: str | None, pair: str | None, clf: str | None = None, passlist: str | None = None) -> bool:
    """这本书、这一对、这版权重的分类器放行是不是过关（CV3 过关清单）。读不到清单、缺列、指纹不一致、该对没过关、合并上界超 1%、该对被停放＝没验收。"""
    if not (book and pair and clf) or _stopped(book, pair):
        return False
    fp, ok = _read_passlist(passlist)
    return bool(fp and clf == fp and (str(book), str(pair)) in ok)


def _pair_of(rec: dict) -> str | None:
    p = ((rec.get("evidence") or {}).get("pair_clf_admit") or {}).get("pair")
    return "".join(p) if isinstance(p, (list, tuple)) else (str(p) if p else None)


def unaccepted(rec: dict | None, book: str | None = None) -> bool:
    """靠分类器放行、但用户还没验收（这本书这一对）：按待审处理，不落书文、不算已放行。非 pair_clf 的格恒为 False。"""
    clf = (((rec or {}).get("evidence") or {}).get("pair_clf_admit") or {}).get("clf")
    return is_pair_clf(rec) and not accepted(book, _pair_of(rec or {}), clf)

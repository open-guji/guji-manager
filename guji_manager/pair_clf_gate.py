"""异体字对分类器放行通道 ``pair_clf`` 的 manager 侧口径（CV4 12-24 cv 988b3b65，协调者 22:33Z 定口径；非用户原话）。

三条：
1. 没登记的通道名一律不放：lib_backfill 只收 ``channels`` 里列的通道，本模块只管 ``pair_clf`` 与 ``pair_clf_admit_conflict`` 这两个新名字。
2. 同义异体对只有用户点选，或过关的分类器能定：验收前 ``pair_clf`` 的格一律当待审（本模块 ``unaccepted``）。
   验收只读 CV3 的过关清单（cv 仓 config/groups/pair_clf_pass.json，真源一份，不另存名单；CV0 22:37Z 定稿，依据是 KX 转述的用户的话）：只认 ``evidence.pair_clf_admit.clf`` 与清单指纹相同的格；
   读不到、缺列、指纹不一致一律不放；每个「字对×书」考题≥30 格零错，开通的对合并上界≤1%；被停放的书×对不放。
   每个字对×书第一次落书文前先把放行清单报协调者（流程，不在代码里）。
3. 这类字不进字形库（CV3 57d9fa40 口径；``ops.lib_backfill.released_by_pair_form`` 已挡，本模块的 ``is_pair_clf`` 是同一判法）。
"""
from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path

PAIR_CLF_CHANNEL = "pair_clf"
PAIR_CLF_CONFLICT_CODE = "pair_clf_admit_conflict"      # 待审疑问码：整理本字／坐标对位字／库首位是该对另一个字，留审（evidence.pair_clf_admit_conflict）


def is_pair_clf(rec: dict | None) -> bool:
    """这格是不是靠异体分类器放行的（通道名，或 evidence 里带 pair_clf_admit）。rec＝产物 char_decide 的一格记录。"""
    r = rec or {}
    ev = r.get("evidence") or {}
    return bool(r.get("channel") == PAIR_CLF_CHANNEL or ev.get("pair_clf_admit"))


#: 过关清单（唯一一份，CV3 脚本出，cv 与 manager 都读它；CV0 22:37Z 定稿，依据是 KX 转述的用户的话，非用户在本项目所说；ai-team domain/CV/CV3/异体分类器过关清单-1224/）：
#: cv 仓 ``config/groups/pair_clf_passlist.tsv``，表头须有九列（多出的列不报错）：clf 权重指纹、pair 字对、book 工作区 id、n_exam、n_wrong、upper（0~1）、exam_path、exam_sha256、basis。
#: 缺省从 cv 检出／安装目录读（``_cv.cv_repo()``，GUJI_CV_ROOT 优先）；GUJI_PAIR_CLF_PASSLIST 可指别的文件。读不到、缺列、指纹不止一个＝空清单（写日志说明原因）。
#: manager 自己重算门槛，不信清单里写的「通过」：每行 n≥30 且零错，通过行合并 N 的单侧 95% 上界≤1%（N≥299）才开。字对按无序比较。
PASS_REL = "config/groups/pair_clf_passlist.tsv"
PASSLIST_COLS = ("clf", "pair", "book", "n_exam", "n_wrong", "upper", "exam_path", "exam_sha256", "basis")
MIN_EXAM = 30
#: 用户准许分类器放行的字对（出处：KX 转述用户的话，CV0 12-24 22:43Z 转；**不是用户在本项目说的**）。九对：髙高、吕呂、从從、黃黄、徳德、逺遠、彙彚、卽即、増增；
#: 其中徳德、逺遠先不接，现在能登记的七对如下。清单里出现名单外的字对一律不放并写日志；加一对要有用户答复的出处（CV0 统一问用户）。
ALLOWED_PAIRS = frozenset(frozenset(p) for p in ("髙高", "吕呂", "从從", "黃黄", "彙彚", "卽即", "増增"))
MAX_MERGED_UPPER = 0.01
#: manager 自己的停用名单：只能减、不能加（落过后用户点出不同的字，该对在该书自动停放）。``config/pair_clf_stopped.json`` 或 ``GUJI_PAIR_CLF_STOPPED`` 指的 JSON：{"<书>": ["髙高", …]}
STOPPED_ENV = "GUJI_PAIR_CLF_STOPPED"
_STOPPED_CFG = Path(__file__).with_name("config") / "pair_clf_stopped.json"
_log = logging.getLogger(__name__)


def _pairkey(pair: str | None) -> frozenset:
    return frozenset(str(pair or "").strip())


def _passlist_path(path: str | None = None) -> Path | None:
    """读口顺序（CV3 22:40Z）：GUJI_PAIR_CLF_PASSLIST → 数据目录 config/groups/pair_clf_passlist.tsv → cv 仓根。
    数据目录和 cv 仓两处都读得到而内容不一致＝一律不放（旧拷贝不得放行），原因写日志。"""
    import os
    p = path or os.environ.get("GUJI_PAIR_CLF_PASSLIST")
    if p:
        return Path(p)
    found: list[Path] = []
    try:
        from .book_pairs import config_dir
        d = config_dir()
        if d and (d / PASS_REL).is_file():
            found.append(d / PASS_REL)
    except Exception:  # noqa: BLE001
        pass
    try:
        from ._cv import cv_repo
        c = cv_repo() / PASS_REL
        if c.is_file():
            found.append(c)
    except Exception as e:  # noqa: BLE001
        _log.warning("pair_clf 过关清单：找不到 cv 仓（%s）", e)
    if len({f.read_bytes() for f in found}) > 1:
        _log.warning("pair_clf 过关清单：数据目录与 cv 仓两份内容不一致（%s），一律不放", [str(f) for f in found])
        return Path("/nonexistent/pair_clf_passlist.tsv")
    if not found:
        _log.warning("pair_clf 过关清单：数据目录和 cv 仓都没有 %s，没有任何对过关", PASS_REL)
        return None
    return found[0]


def _read_passlist(path: str | None = None) -> tuple[str | None, dict]:
    """→ (权重指纹, {(书, 无序对): 考题数})：通过项。读不到、缺列、指纹不止一个、行不合格、合并上界超 1%＝都不放（返回空）；原因写日志。"""
    import csv
    p = _passlist_path(path)
    if p is None:
        return None, {}
    try:
        with open(p, encoding="utf-8", newline="") as f:
            rd = csv.DictReader(f, delimiter="\t")
            miss = [c for c in PASSLIST_COLS if c not in (rd.fieldnames or [])]
            if miss:
                _log.warning("pair_clf 过关清单 %s 缺列 %s，整份不收", p, miss)
                return None, {}
            rows = [r for r in rd if (r.get("clf") or "").strip()]
    except OSError as e:
        _log.warning("pair_clf 过关清单读不到（%s），没有任何对过关", e)
        return None, {}
    fps = {r["clf"].strip() for r in rows}
    if len(fps) != 1:
        _log.warning("pair_clf 过关清单权重指纹有 %d 个，整份不收", len(fps))
        return None, {}
    fp = next(iter(fps))
    ok: dict = {}
    for r in rows:
        try:
            n, k, up = int(r["n_exam"]), int(r["n_wrong"]), float(r["upper"])
        except (ValueError, TypeError):
            continue
        if any(not (r.get(c) or "").strip() for c in PASSLIST_COLS if c != "n_wrong") or n < MIN_EXAM or k != 0 or not (0 <= up <= 1):
            continue
        if _pairkey(r["pair"]) not in ALLOWED_PAIRS:
            _log.warning("pair_clf 过关清单里的字对 %s 不在用户准许的名单里，不放", r["pair"])
            continue
        ok[(r["book"].strip(), _pairkey(r["pair"]))] = n
    N = sum(ok.values())
    if not ok or 1 - 0.05 ** (1 / N) > MAX_MERGED_UPPER:      # 合并 N 格零错的单侧 95% 上界
        if ok:
            _log.warning("pair_clf 过关清单合并考题 N=%d，上界>1%%，一对都不开", N)
        return fp, {}
    return fp, ok


STOP_WS = "corpus-base"                       # 全局一份放共享工作区（同补框排除名单，GM2 12-24）
STOP_PATH = "config/pair_clf_stopped.json"
_CENTRAL: dict = {}
CENTRAL_TTL = 120                              # 秒；缓存过期就重读中心库


def _central_raw() -> str | None:
    """中心库 files 表 ws=corpus-base 的停放名单原文；读不到（没令牌、没网、没这行）返回 None。"""
    try:
        from .datastore.connect import connect
        from .datastore.d1conn import query_source
        with query_source("manager/pair-clf-stopped"):
            cur = connect().cursor()
            cur.execute("SELECT raw FROM files WHERE ws = %s AND src_path = %s", [STOP_WS, STOP_PATH])
            r = cur.fetchall()
        return r[0][0] if r else None
    except Exception:  # noqa: BLE001
        return None


def central_stopped(fresh: bool = False) -> dict | None:
    """中心库的停放名单 {书: [字对…]}；读不到或格式坏返回 None（调用方一律当全部停放，不能当空名单）。进程内缓存。"""
    import time
    if fresh or "v" not in _CENTRAL or time.time() - _CENTRAL.get("t", 0) > CENTRAL_TTL:      # 长跑进程也要在几分钟内看到新停放（用户点错后立刻停放）
        _CENTRAL["t"] = time.time()
        raw = _central_raw()
        try:
            d = json.loads(raw) if raw else None
        except ValueError:
            d = None
        ok = isinstance(d, dict) and all(isinstance(v, list) for v in d.values())
        _CENTRAL["v"] = {str(k): [str(x) for x in v] for k, v in d.items()} if ok else None
    return _CENTRAL["v"]


def _stopped(book: str | None, pair: str | None) -> bool:
    """该对在该书是否停放。中心名单是真源：读不到／格式坏＝全部停放（不放）；本地文件和环境变量只许再加停放，不许减。"""
    import os
    c = central_stopped()
    if c is None:
        _log.warning("pair_clf 停放名单读不到或格式坏（中心库 %s:%s）：全部不放", STOP_WS, STOP_PATH)
        return True
    if str(pair) in {str(x) for x in c.get(str(book)) or []}:
        return True
    for p in (os.environ.get(STOPPED_ENV), _STOPPED_CFG):
        try:
            if p and str(pair) in {str(x) for x in (json.loads(Path(p).read_text(encoding="utf-8")).get(str(book)) or [])}:
                return True
        except (OSError, ValueError, AttributeError):
            continue
    return False


def accepted(book: str | None, pair: str | None, clf: str | None = None, passlist: str | None = None) -> bool:
    """这本书、这一对、这版权重的分类器放行是不是过关（CV3 过关清单）。读不到清单、缺列、指纹不一致、该对没过关、合并上界超 1%、该对被停放＝没验收。"""
    if not (book and pair and clf):
        return False
    fp, ok = _read_passlist(passlist)
    return bool(fp and clf == fp and (str(book), _pairkey(pair)) in ok) and not _stopped(book, pair)


def _pair_of(rec: dict) -> str | None:
    p = ((rec.get("evidence") or {}).get("pair_clf_admit") or {}).get("pair")
    return "".join(p) if isinstance(p, (list, tuple)) else (str(p) if p else None)


def unaccepted(rec: dict | None, book: str | None = None) -> bool:
    """靠分类器放行、但用户还没验收（这本书这一对）：按待审处理，不落书文、不算已放行。非 pair_clf 的格恒为 False。"""
    clf = (((rec or {}).get("evidence") or {}).get("pair_clf_admit") or {}).get("clf")
    return is_pair_clf(rec) and not accepted(book, _pair_of(rec or {}), clf)

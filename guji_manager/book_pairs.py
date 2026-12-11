"""书层字对配置的唯一读口（GM3 12-11，MJ 经收件箱反馈）。

cv 的书配置（数据目录 ``config/book_defaults.yaml``、``books/<册>.yaml``）早就有两个字对键，放行闸以前不读它们，
各书只好另在 ``tools/dianjiao/{context_pairs,carve_pairs}/<书>.tsv`` 抄一份，漏抄就出事（脉经 12-10：刻形 𮮲 被放成 鼻；
千干 11 格被当形近 G 档卡待审）。现在放行闸直接读书配置，tools 下的 tsv 只在读不到书配置时当缺省用。

键（位置：``seed_admit`` 段，或 ``params.seed_admit``，或顶层）：

* ``pure_meaning_pairs``：纯文意字对，``["千干", "己已"]`` 或 ``"千干,己已"``；一项里多于两个字的组内两两成对。放行 A 档，不受形近／异体闸约束。
* ``ref_carved_pairs``：按刻形记的字对，``"甲乙>甲,丙丁>丙"``（``>`` 后是刻形字）或同样的列表。AI 字与机器首选／整理本字成对就不放。
* ``in_name_ok_words``（可选，默认空）：专名里混用字不放（规则文档第 15 节）的例外词表，如 ``["千金"]``：
  前后文里该字正好落在这些词内才免于「专名里混用字」一拦。**加词须 Sheldon 批**，见规则文档第 22 节。

册 yaml 的键盖在 book_defaults 之上（同 cv 的优先级）；不给册号时：纯文意只认 book_defaults（不把某册的特例放给全书），
刻形字对取全书所有册的并集（只会多拦、不会多放）。
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

KEYS = ("pure_meaning_pairs", "ref_carved_pairs", "in_name_ok_words")


def config_dir() -> Path | None:
    """书的数据目录（含 ``config/``、``books/``）：``GUJI_BOOK_CONFIG_DIR`` 优先，其次当前工作区（cv ``feedback_root().parent``）。"""
    env = os.environ.get("GUJI_BOOK_CONFIG_DIR")
    if env:
        return Path(env)
    try:
        from ._cv import feedback_root
        return Path(feedback_root()).parent
    except BaseException:  # noqa: BLE001 —— 没有工作区（单测、装包环境）就是没有书配置
        return None


def _items(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        v = [v]
    out: list[str] = []
    for s in v:
        out += [x for x in re.split(r"[,，、;；\s]+", str(s)) if x]
    return out


def parse_pure(v) -> list[tuple[str, str]]:
    """``["千干", "己已巳"]`` → [(千,干), (己,已), (己,巳), (已,巳)]；单字项（写错）忽略，由 check 报。"""
    out: list[tuple[str, str]] = []
    for it in _items(v):
        cs = list(it)
        for i, a in enumerate(cs):
            for b in cs[i + 1:]:
                if a != b:
                    out.append((a, b))
    return out


def parse_carved(v) -> list[tuple[str, str]]:
    """``"甲乙>甲,丙丁>丙"`` → [("甲乙","甲"), ("丙丁","丙")]；没写 ``>`` 的项刻形字记空串。"""
    out: list[tuple[str, str]] = []
    for it in _items(v):
        pair, _, keep = it.partition(">")
        out.append((pair, keep))
    return out


def _find(y, key: str):
    if not isinstance(y, dict):
        return None
    pa = y.get("params") if isinstance(y.get("params"), dict) else {}
    # 第四步 seed_admit 已改名 char_decide（cv core/config_keys._STEP_ALIAS）：新旧段名都认，史記等书写在 params.char_decide 下
    for d in (y.get("char_decide"), y.get("seed_admit"), pa.get("char_decide"), pa.get("seed_admit"), y):
        if isinstance(d, dict) and d.get(key) is not None:
            return d[key]
    return None


def _vol_digits(stem: str) -> int | None:
    m = re.findall(r"\d+", stem)
    return int(m[-1]) if m else None


@dataclass
class BookPairs:
    pure: dict[str, set[str]] = field(default_factory=dict)
    carve: dict[str, set[str]] = field(default_factory=dict)
    pure_list: list[tuple[str, str]] = field(default_factory=list)
    carved_list: list[tuple[str, str]] = field(default_factory=list)   # (对, 刻形字)
    ok_words: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)                    # 读到的 yaml
    found: bool = False                                                  # 读到了 book_defaults 或册 yaml（不论里面有没有这两个键）
    errors: list[str] = field(default_factory=list)


def _sym(m: dict[str, set[str]], a: str, b: str) -> None:
    if a and b and a != b:
        m.setdefault(a, set()).add(b)
        m.setdefault(b, set()).add(a)


_CACHE: dict = {}


def load(data_dir: str | os.PathLike | None = None, vol=None) -> BookPairs:
    """读书层字对。``vol`` 给了就叠该册 yaml；不给：纯文意只认 book_defaults，刻形字对取所有册并集。"""
    import yaml
    d = Path(data_dir) if data_dir else config_dir()
    bp = BookPairs()
    if d is None or not d.is_dir():
        return bp
    files = [d / "config" / "book_defaults.yaml"]
    vdir = d / "books"
    vol_files = sorted(vdir.glob("*.yaml")) if vdir.is_dir() else []
    want = None if vol is None else _vol_digits(str(vol))
    layers: list[tuple[Path, bool]] = [(f, False) for f in files]
    layers += [(f, want is None or _vol_digits(f.stem) == want) for f in vol_files]
    ckey = (str(d), want, tuple((str(f), f.stat().st_mtime_ns) for f, _ in layers if f.exists()))
    if ckey in _CACHE:
        return _CACHE[ckey]
    for f, is_vol in layers:
        if not f.exists():
            continue
        try:
            y = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as e:
            bp.errors.append(f"{f.name} 读不了：{type(e).__name__}")
            continue
        bp.found = True
        bp.sources.append(str(f.relative_to(d)))
        pure, carved, okw = (_find(y, k) for k in KEYS)
        if pure is not None and (not is_vol or want is not None):      # 册层纯文意只在指定了册时叠
            bp.pure_list += parse_pure(pure)
        if carved is not None:
            bp.carved_list += parse_carved(carved)
        if okw is not None and (not is_vol or want is not None):
            bp.ok_words += _items(okw)
    for a, b in bp.pure_list:
        _sym(bp.pure, a, b)
    for pair, keep in bp.carved_list:
        cs = list(pair)
        if len(cs) < 2:
            bp.errors.append(f"ref_carved_pairs「{pair}」不足两个字")
        if keep and keep not in cs:
            bp.errors.append(f"ref_carved_pairs「{pair}>{keep}」刻形字不在对里")
        for i, a in enumerate(cs):
            for b in cs[i + 1:]:
                _sym(bp.carve, a, b)
    if len(_CACHE) > 16:
        _CACHE.clear()
    _CACHE[ckey] = bp
    return bp


def in_name_ok(ch: str, left: str, right: str, words: list[str]) -> bool:
    """该字在前后文里是否正落在白名单词内（词含该字，且词按某个字位对上前后文）。"""
    for w in words:
        for i, c in enumerate(w):
            if c == ch and (i == 0 or left.endswith(w[:i])) and (i == len(w) - 1 or right.startswith(w[i + 1:])):
                return True
    return False


def check(data_dir: str | os.PathLike | None = None, book: str | None = None) -> tuple[list[str], list[str]]:
    """核对书配置里每个字对放行闸都看得见。返回 (错, 提示)；有错＝闸会漏拦／漏放。

    看得见＝``collect.context_pairs`` 的纯文意表、``collect.carve_pairs_env`` 的刻形表里都有这一对。
    tools 下按书名的 tsv 若有而书配置没有，提示（以书配置为准，tsv 只作读不到配置时的缺省）。"""
    from . import collect as C
    bp = load(data_dir)
    errs = list(bp.errors)
    notes: list[str] = []
    if not bp.found:
        notes.append("没读到书配置（config/book_defaults.yaml、books/*.yaml）：放行闸只剩 tools 下的缺省表。在书的工作区里跑，或设 GUJI_BOOK_CONFIG_DIR")
        return errs, notes
    old = os.environ.get("GUJI_BOOK_CONFIG_DIR")
    if data_dir:
        os.environ["GUJI_BOOK_CONFIG_DIR"] = str(data_dir)
    try:
        cp, cv = C.context_pairs(book), C.carve_pairs_env(book)
    finally:
        if data_dir:
            if old is None:
                os.environ.pop("GUJI_BOOK_CONFIG_DIR", None)
            else:
                os.environ["GUJI_BOOK_CONFIG_DIR"] = old
    for a, b in bp.pure_list:
        if b not in cp.get(a, ()):
            errs.append(f"pure_meaning_pairs「{a}{b}」放行闸（context_pairs）看不见")
    for pair, _ in bp.carved_list:
        cs = list(pair)
        for i, a in enumerate(cs):
            for b in cs[i + 1:]:
                if b not in cv.get(a, ()):
                    errs.append(f"ref_carved_pairs「{a}{b}」放行闸（carve_pairs_env）看不见")
    if book:
        for kind, mod, have in (("context_pairs", "context_pairs", bp.pure), ("carve_pairs", "carve_pairs", bp.carve)):
            f = Path(__file__).resolve().parents[1] / "tools" / "dianjiao" / kind / f"{book}.tsv"
            if not f.exists():
                continue
            import csv
            with open(f, encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh, delimiter="\t"):
                    a, b = (r.get("a") or "").strip(), (r.get("b") or "").strip()
                    if a and b and b not in have.get(a, ()):
                        notes.append(f"tools/dianjiao/{kind}/{book}.tsv 有「{a}{b}」，书配置没有（以书配置为准；要么补进书配置，要么删 tsv 行）")
    return errs, notes

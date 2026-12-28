"""参校覆盖：每页有整理本对位字的格数 → 无／低参校页判定 → 指纹（GM3 12-27，AI放行规则 §24，0.8.199）。

登记（config/ref_coverage.json）按册记 ``packs[册] = {label, sig}``：label 是量的时候的 main 包标签，sig 是该册「页→无／低参校」分类的哈希。
放行时（ctx_ruling）读本机产物根里这册的对位数据现算 sig：和登记一样＝页对位没变（换了包也当有效）；不一样＝登记对不上现包，按过期从严。
分类只看每页对位字数相对本册中位数，换包后个别字对位变了不会改分类，所以不会一换包就整本从严。"""
from __future__ import annotations

import hashlib
import json
import statistics
from pathlib import Path

LOW_FRAC = 0.5      # 页对位字数不到本册中位数的这个比例＝低参校页（起点值，未经金标回放，GM3 12-27）


def classify(counts: dict[int, int]) -> dict[int, bool]:
    """页号 → 是否无／低参校页（对位字数为 0，或不到本册非零页中位数的 LOW_FRAC）。"""
    nz = [n for n in counts.values() if n]
    med = statistics.median(nz) if nz else 0
    return {p: (n == 0 or n < LOW_FRAC * med) for p, n in counts.items()}


LOW_ALIGN_FRAC = 0.5    # 新判据（GM3 12-28，WYG 宋书 461 页逐页归类）：真对位字数不到本页字数这个比例＝无／低参校页


def page_low(total: int | None, real: int, anchored: bool) -> bool:
    """登记用的页判据：量「参校够不够」，不是「页上字多不多」。
    未锚定＝没有参校（字少也登记从严）；总格数读不到或为 0、真对位字（chars.align_char 非空，坐标猜位 coord 不算）占本页字数不到 LOW_ALIGN_FRAC＝低参校。
    旧判据（classify：对位字数低于本册中位数一半）把字少的稀疏页（标题页、序、目）误判成低参校，全上古文 001 与三国志 01 册各有一批。"""
    if not anchored or not total:
        return True
    return (real / total) < LOW_ALIGN_FRAC


def sig_of(counts: dict[int, int]) -> str:
    """分类指纹：页号与分类的哈希（不含具体字数）。
    **只用旧判据 classify（页对位字数相对本册中位数），不用 page_low**：指纹的用途是换包后核对「这册各页的对位字数分类有没有变」，
    运行时（ctx_ruling 的 products）和夜跑（只下载 align_ref）手上只有 align_ref，没有本页总格数（char_decide）和锚定标记，算不了 page_low。
    它和登记的 has_ref 口径不同（has_ref 按 page_low），但指纹只用来发现包变了、不用来决定页有没有参校，所以不会因此放宽；对不上＝从严。"""
    cls = classify(counts)
    return hashlib.sha1(";".join(f"{p}:{int(low)}" for p, low in sorted(cls.items())).encode()).hexdigest()[:16]


def counts_from_products(root: Path, vol: str) -> dict[int, int] | None:
    """读产物根里这册 align_ref 各页的对位字数；没有这册的 align_ref 返回 None（验不了）。"""
    d = Path(root) / vol / "align_ref"
    if not d.is_dir():
        return None
    out: dict[int, int] = {}
    for f in d.glob("p*.json"):
        try:
            a = json.loads(f.read_text(encoding="utf-8"))["align_ref"]
        except (OSError, ValueError, KeyError):
            return None
        out[int(a.get("page") or f.stem[1:])] = len(a.get("chars") or [])
    return out or None


_CACHE: dict[tuple[str, str], str | None] = {}


def sig_in_products(root: Path, vol: str) -> str | None:
    """本机产物根里这册现算的指纹；读不到 None。按（根, 册）缓存，一次运行里只读一遍。"""
    k = (str(root), vol)
    if k not in _CACHE:
        c = counts_from_products(Path(root), vol)
        _CACHE[k] = sig_of(c) if c else None
    return _CACHE[k]

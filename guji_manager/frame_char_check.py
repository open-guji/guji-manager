"""框图自检：要落进书文的字，和「这个 u 现行的字格」对得上吗？（GM2 12-25）

背景：三史「包已放行·书文□」抽样里错的格，几乎全是「按书文旧格号取到的包字，不是这个 u 现行字格的字」
（书文格号标签与现行字格账不一致，后汉书／汉书／三国志 599 格／145 页）。按 u 的现行格取包的
glyph_match 首选与 align_ref 对齐字，两者都不同于要落的字，就是这类错位。放行通道区分不出，这个自检能。

判定（对一格 ``(册, u, 字)``）：
- ``ok``       现行格的 glyph_match 首选字 或 align_ref 对齐字 之一等于要落的字（含登记的同义异体）。
- ``mismatch`` 两者都有、都不同于要落的字。
- ``weak``     只有一者可用且不同（另一者读不到）——只告警。
- ``unknown``  u 不在现行账、读不到包等，核不了。

模式（环境变量 ``GUJI_FRAMECHECK``）：``off`` 不核；``warn``（缺省）只在报告里列；``reject`` mismatch 不落。
本模块只读：不写库、不写书文。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

#: 机器首选分达到这个值，又说不清是哪条刻例赢的，就当「可能是这一格自己（或同图副本）的刻例」：自己证明自己，不算依据（CV0 12-25）。
#: 同格同图的切图比对分≈1.00；三史 1916 格可落里首选分≥0.995 的 453 格。
SELF_SCORE = 0.995
_COORD = re.compile(r"(\d+)[:~](\d+)[:~](-?\d+)[:~](-?\d+)[ab]*$")


def mode() -> str:
    m = os.environ.get("GUJI_FRAMECHECK", "warn").strip().lower()
    return m if m in ("off", "warn", "reject") else "warn"


def same_char(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b:
        return True
    try:
        try:
            from ._cv import variant_edge
        except (ImportError, AttributeError):
            from ._cv import are_variants
            return bool(are_variants(a, b))
        ve = variant_edge(a, b)
        return bool(ve.has_edge and not ve.never_only)
    except Exception:  # noqa: BLE001
        return False


def _coord(x: str):
    m = _COORD.search(str(x or "").replace("vol", ""))
    return (int(m[1]), int(m[2]), int(m[3]), int(m[4])) if m else None


def machine_is_self(key: str, matched_id: str | None, score: float | None) -> bool:
    """机器首选是不是「自己证明自己」：赢的刻例就是本格（按册页列格坐标）；或赢的刻例查不出来而首选分≥SELF_SCORE（可能是同图副本）。
    赢的刻例是别格、坐标不同 → 不算自证。"""
    if matched_id:
        a, b = _coord(key), _coord(matched_id)
        return bool(a and b and a == b)
    return score is not None and score >= SELF_SCORE


def verdict(want: str, machine: str, ref: str) -> str:
    """纯比较（便于单测）。machine／ref 为空串＝读不到。"""
    m_ok = same_char(want, machine) if machine else None
    r_ok = same_char(want, ref) if ref else None
    if m_ok or r_ok:
        return "ok"
    if m_ok is None and r_ok is None:
        return "unknown"
    if m_ok is False and r_ok is False:
        return "mismatch"
    return "weak"


class FrameChecker:
    """按册缓存：现行账（u→key）与产物包（glyph_match／align_ref）。``cache`` 缺省 ``GM3_CACHE`` 或 /tmp/gm3_cache。"""

    STEPS = ["glyph_match", "align_ref", "char_decide", "cell_shrink", "seed_admit"]

    def __init__(self, ws: str, *, conn=None, cache: str | Path | None = None):
        self.ws = ws
        self.conn = conn
        from . import gm3_cache
        self.cache = Path(cache) if cache else gm3_cache.cache_root()
        self._rev: dict[str, dict[int, str]] = {}
        self._dirs: dict[str, Path | None] = {}
        self._pages: dict[tuple, dict] = {}

    def key_of(self, vol: str, u: int) -> str | None:
        if vol not in self._rev:
            from .u_web_backfill import load_ledger
            if self.conn is None:
                from .datastore.connect import connect
                self.conn = connect()
            led = load_ledger(self.conn, self.ws, vol)
            self._rev[vol] = {uu: k for k, uu in led.current().items()} if led.exists else {}
        return self._rev[vol].get(int(u))

    def _dir(self, vol: str) -> Path | None:
        had = self._dirs.get(vol)
        if vol not in self._dirs or (had is not None and not had.exists()):     # 被清掉的册要用就重拉
            root = self.cache / "prod" / self.ws
            d = root / vol
            from . import gm3_cache
            if not d.exists():
                gm3_cache.require_room(self.cache, need_gb=0.5)
                import tempfile
                prev = os.environ.get("GUJI_WORKSPACE")
                try:
                    from .datastore import packs
                    from . import cli_source
                    tmp = Path(tempfile.mkdtemp(prefix="fcc-ws-"))       # 每个书显式指定，不用 setdefault（否则串到别的书的源，GM2 12-25 踩过）
                    (tmp / "workspace.yaml").write_text(f"id: {self.ws}\n", encoding="utf-8")
                    os.environ["GUJI_WORKSPACE"] = str(tmp)
                    packs.fetch_products(vol, root, src=cli_source._src(), steps=self.STEPS)
                except Exception:  # noqa: BLE001
                    pass
                finally:
                    if prev is None:
                        os.environ.pop("GUJI_WORKSPACE", None)
                    else:
                        os.environ["GUJI_WORKSPACE"] = prev
            self._dirs[vol] = d if d.exists() else None
        if self._dirs[vol] is not None:
            from . import gm3_cache
            gm3_cache.touch(self._dirs[vol])
        return self._dirs[vol]

    def machine_and_ref(self, vol: str, key: str) -> tuple[str, str]:
        d = self._dir(vol)
        if d is None:
            return "", ""
        pg = int(key.split(":")[1])
        from .ai_hold import alt_key_ok
        if not alt_key_ok(d, vol, ":".join(key.split(":")[1:4])):
            self.last_self = False
            return "", ""          # 备选切法列但账这页现行行不是备选切法：账与包的格号可能差一格，不取（CV0 12-25，同 pack_cell_id_of_u）
        from .alt_cut import align_ref_alt, glyph_match_columns
        from .ref_read import ref_chars

        def load(step):
            f = d / step / f"p{pg:04d}.json"
            return json.load(open(f, encoding="utf-8")) if f.exists() else None
        gm, al = load("glyph_match"), load("align_ref")
        machine = ""
        self.last_self = False
        for c in glyph_match_columns(gm, d, pg) if gm else []:
            for ch in c["chars"]:
                if ch["id"] == key and ch.get("candidates"):
                    machine = ch["candidates"][0][0]
                    self.last_self = machine_is_self(key, ch.get("matched_id"), ch["candidates"][0][1])
        if self.last_self:
            machine = ""            # 自证不算依据：当机器这一路读不到，只看整理本对齐字
        ref = ""
        if al:
            ref = ref_chars(align_ref_alt(d, f"p{pg:04d}.json", al.get("align_ref", {})), [key]).get(key) or ""
        return machine, ref

    def check(self, vol: str, u: int, want: str) -> dict:
        key = self.key_of(vol, u)
        if not key:
            return {"vol": vol, "u": u, "want": want, "key": "", "status": "unknown", "why": "u 不在现行账"}
        machine, ref = self.machine_and_ref(vol, key)
        return {"vol": vol, "u": u, "want": want, "key": key, "machine": machine, "ref": ref,
                "machine_self": bool(getattr(self, "last_self", False)),
                "status": verdict(want, machine, ref), "why": ""}


def gate(checker: FrameChecker | None, vol: str, u: int, want: str) -> str | None:
    """land-web 用：返回不落的理由；放行（含 off／warn／核不了）返回 None。warn 模式只打印到调用方的报告里（返回 None，另见 ``note``）。"""
    if checker is None or mode() == "off" or not want or want == "□":
        return None
    r = checker.check(vol, int(u), want)
    if r["status"] != "mismatch":
        return None
    why = (f"框图自检不过：u {u} 现行格 {r['key']} 的机器首选「{r['machine']}」与整理本对齐字「{r['ref']}」都不是要落的「{want}」"
           "（书文格号与现行账可能错位）")
    return why if mode() == "reject" else None


def note(checker: FrameChecker | None, vol: str, u: int, want: str) -> str | None:
    """warn 模式下的提示文字（mismatch 才有）；其余 None。"""
    if checker is None or mode() != "warn" or not want or want == "□":
        return None
    r = checker.check(vol, int(u), want)
    if r["status"] != "mismatch":
        return None
    return f"框图自检不过（只告警）：u {u} 现行格 {r['key']} 机器首选「{r['machine']}」、整理本「{r['ref']}」，要落「{want}」"

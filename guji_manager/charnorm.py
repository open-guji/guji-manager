"""「同一个字」的唯一判法（ai-team 字的等价与归一-全流程审视 2026-11-10，建议 1）。

manager 里凡是比两个字是不是同一个，一律过这里，不再各自 ``==``：``same(a, b)`` ／ ``canon(c)``。
归一只认书级 `codepoints`（{另一码位: 本书码位}，如 别→別、釆→采）：真归一／暂归一。
形近字组（日／曰、己／已／巳）、照录刻形（即、歷）不在表里，仍是不同字；官／宮 不归一，宮→宫 归一，由表自己定。

映射来源（后者覆盖前者）：cv 书配置（``load_book(book)``，没装 cv 或读不到就空）→ 调用方给的 dict。
表为空时 ``same`` 退化成 ``==``，行为与旧代码完全一致。
"""
from __future__ import annotations

from typing import Mapping


_BLANK = frozenset({"unrec", "unk"})


class CharNorm:
    """{另一码位: 本书码位} 的只读包装；``canon`` 先归一，``same`` 归一后相等才算同字。"""

    def __init__(self, mapping: Mapping[str, str] | None = None):
        m = {k: v for k, v in (mapping or {}).items() if isinstance(k, str) and isinstance(v, str) and k and v}
        # 链式映射（甲→乙、乙→丙）折到终点，防环
        def end(c: str) -> str:
            seen = set()
            while c in m and c not in seen:
                seen.add(c)
                c = m[c]
            return c
        self.map = {k: end(k) for k in m}

    def __bool__(self) -> bool:
        return bool(self.map)

    def canon(self, c: str | None) -> str | None:
        if c in _BLANK:                      # unrec／unk 都是「认不出」，与 □ 同义（QTW 12-03：票 unrec 对现行 □ 是假冲突）
            return "□"
        return self.map.get(c, c) if c else c

    def same(self, a: str | None, b: str | None) -> bool:
        if a == b:
            return True
        if not a or not b:
            return False
        return self.canon(a) == self.canon(b)


_T2S = None


def fold_trad_simp(c: str) -> str:
    """繁→简折叠（opencc t2s；没装 opencc 就原样）。**只用于「放行字是不是本格某候选的繁体写法」这一项比对**（机器首选常是简体、
    AI 录正字，如 单→單，不算候选外）；刻形字对、异体形、须看图几道拦不折叠，免得放宽。写入的字不变。
    ``tools/dianjiao/gm3_metrics.py`` 与 ``release_write_guard`` 共用这一个函数（GM3 12-22）。"""
    global _T2S
    if _T2S is None:
        try:
            from opencc import OpenCC
            _T2S = OpenCC("t2s").convert
        except Exception:  # noqa: BLE001
            _T2S = lambda x: x  # noqa: E731
    return _T2S(c)


IDENT = CharNorm()      # 不归一：same 即 ==


_STRONG_SIMP: frozenset[str] | None = None


def strong_simplified() -> frozenset[str]:
    """「强简体字」清单（现代简体字，古籍刻本不刻这个形）：读 cv 的 `config/dicts/simplified_strong.txt`，**与 cv 第四步
    `seed_admit.ref_simplified_veto` 共用同一份清单、同一个判法**（CV4 2026-12-17，GM3 评审：简繁判定单一处，改一边必须同改另一边）。
    读不到（没装 cv／文件不在）返回空集＝闸不起作用，行为同旧代码。"""
    global _STRONG_SIMP
    if _STRONG_SIMP is None:
        try:
            from ._cv import cv_repo
            f = cv_repo() / "config" / "dicts" / "simplified_strong.txt"
            _STRONG_SIMP = frozenset(
                ln.split("\t")[0].strip() for ln in f.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.startswith("#"))
        except Exception:
            _STRONG_SIMP = frozenset()
    return _STRONG_SIMP


def ref_simplified_hold(ch: str | None, ref: str | None, machine: str | None = None, vision: bool = False, same=None) -> str | None:
    """放行闸的简繁硬拦：放行字 ``ch`` 就是整理本（参校本）字 ``ref``、它是强简体字、且库首位（机器首选）``machine`` 是别的字（多半是对应繁体）
    → 返回不放的原因，否则 None。

    只拦「照抄参校本简体」：AI 字≠整理本字、或整理本字不在强简体清单，都不管。机器首选也是这个简体字本身（字形库被回填污染）时，
    只有这一格有看图路（``vision``）才放——刻形本就是简俗写（脉经粮、热）要看图认，不能靠「AI 同意参校本」放。"""
    if not ch or ch != ref or ch not in strong_simplified():
        return None
    if machine and machine != ch:
        if same is not None and same(ch, machine):
            return None                      # 书层 codepoints 已把这对字统一（殿本 删→刪，CV3／ZM 12-17）：书级已定，不拦
        return f"参校本简体字「{ref}」，库首位繁体「{machine}」，不照抄简体，留人看图"
    if not vision:
        return f"参校本简体字「{ref}」，库首位也是它（库可能被回填污染），没有看图路，留人看图"
    return None


def group_ref_of(book_defaults_text: str | None) -> tuple[str, int] | None:
    """book_defaults.yaml 里 ``groups.config: wenyuange@27`` → ("wenyuange", 27)；没写／写坏 → None。"""
    import yaml
    try:
        y = yaml.safe_load(book_defaults_text or "") or {}
    except yaml.YAMLError:
        return None
    g = y.get("groups") if isinstance(y, dict) else None
    ref = g.get("config") if isinstance(g, Mapping) else None
    name, sep, ver = str(ref or "").partition("@")
    return (name, int(ver.lstrip("v"))) if sep and name and ver.lstrip("v").isdigit() else None


def group_file(d, ref: tuple[str, int]):
    """组版本文件的本机位置：先数据目录自己的 ``config/group/v<N>.yaml``（骨架拉库时放进去），再 cv 的借来的只读副本；都没有 → None。"""
    from pathlib import Path
    p = Path(d) / "config" / "group" / f"v{ref[1]}.yaml"
    if p.is_file():
        return p
    try:
        from ._cv import group_config_path
        q = Path(group_config_path(ref[0], ref[1]))
        return q if q.is_file() else None
    except Exception:  # noqa: BLE001 —— 没装 cv／没拉借库：当没有这份副本
        return None


def _codepoint_layers(data_dir, book: str | None, strict: bool) -> list[tuple[str, dict[str, str]]]:
    """本书码位表的各层，**优先级由低到高：配置组 < config/codepoints.yaml < book_defaults.yaml < 册 yaml**（与 cv ``core.book`` 的
    ``{**group_codepoints, **_ws_codepoints, **册}`` 同序；运行覆盖 ``--override`` 是 cv 进程内的事，这里不管）。
    **lenient 与 strict 共用这一个读法**（GUJI-906，12-28：原先 manager 两个读口都不读组层，cv 读，wenyuange@27 的 別→别 在写入路径上丢了）。
    strict：文件在而读不出／codepoints 不是映射 → 抛 ``CodepointTableError``；lenient：跳过。组版本文件找不到按「没有这份」处理（见 ``required_norm`` 的标记）。"""
    from pathlib import Path
    import yaml
    d = Path(data_dir)
    layers: list[tuple[str, dict[str, str]]] = []
    files = [d / "config" / "codepoints.yaml", d / "config" / "book_defaults.yaml"]
    if book:
        files.append(d / "books" / f"{book}.yaml")
    ref = None
    try:
        ref = group_ref_of((d / "config" / "book_defaults.yaml").read_text(encoding="utf-8")) if (d / "config" / "book_defaults.yaml").exists() else None
    except OSError:
        ref = None
    gf = group_file(d, ref) if ref else None
    todo = ([(f"组 {ref[0]}@{ref[1]}", gf)] if gf else []) + [(str(f), f) for f in files]
    for name, f in todo:
        if not f.exists():
            continue
        try:
            y = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as e:
            if strict:
                raise CodepointTableError(f"码位表 {f} 读不出（{type(e).__name__}: {e}）：有表但读失败，不能当没有表继续写") from e
            continue
        cps = y.get("codepoints") if isinstance(y, dict) else None
        if cps is None:
            continue
        if not isinstance(cps, Mapping):
            if strict:
                raise CodepointTableError(f"码位表 {f} 的 codepoints 不是映射（{type(cps).__name__}）")
            continue
        layers.append((name, {str(k): str(v) for k, v in cps.items()}))
    return layers


def codepoints_of(data_dir, book: str | None = None) -> dict[str, str]:
    """直接读数据目录里的码位表：配置组 < ``config/codepoints.yaml`` < ``book_defaults.yaml`` 的 codepoints < 册 yaml（同 cv
    ``core.book`` 的优先级）。不靠 cv 找工作区——``load_book`` 找不到册时会静默退成字面比较（ZM 11-18 vol01 1.x 换包把只差码位的
    26 格改了字）。读不到返回空。"""
    out: dict[str, str] = {}
    for _, t in _codepoint_layers(data_dir, book, strict=False):
        out.update(t)
    return out


class CodepointTableError(RuntimeError):
    """写 AI 级放行前读本书码位表失败（有表但读不出来／没给工作区）：不能当「没有表」继续写，否则非规范字形照样落进文本（GM3／协调者 12-22）。"""


def codepoints_strict(data_dir, book: str | None = None) -> dict[str, str]:
    """同 ``codepoints_of``（同一个读法 ``_codepoint_layers``），但**区分「没有表」和「有表读失败」**：文件不存在＝没有这张表（跳过）；
    文件在而读不出／YAML 坏／codepoints 不是映射＝抛 ``CodepointTableError``。各层都不存在返回空（这本书确实没有码位表，可继续）。"""
    if data_dir is None or not str(data_dir):
        raise CodepointTableError("没有给工作区／数据目录，读不到本书码位表（写 AI 级放行要 -w <工作区>）")
    out: dict[str, str] = {}
    for _, t in _codepoint_layers(data_dir, book, strict=True):
        out.update(t)
    return out


class NormMissing(CodepointTableError):
    """中心库登记了这本书的码位表（config/codepoints.yaml 等），本机数据目录里却没有：不能退成逐字面比（只差码位的格会被当成没落／不同字，
    12-27 殿本 删／刪、全唐文 內／内）。这一册停并报「缺」。"""


NORM_MARKER = ".norm_expected.json"


def required_norm(data_dir, vol: str | None = None) -> CharNorm:
    """落字／判同字用的本书归一表：**该有而读不到就抛 ``NormMissing``**，不退字面比。
    「该有」＝骨架拉库时写的标记 ``.norm_expected.json`` 里登记的文件（中心库 source_files 里有的 codepoints.yaml／book_defaults.yaml）；
    没有标记（不经骨架的调用方）只能退到 ``codepoints_strict``（有表读不出才抛）。书里本来没配码位表的，标记的 expected 为空，返回空表（逐字面比，是对的）。"""
    import json as _json
    from pathlib import Path
    if data_dir is None or not str(data_dir):
        raise NormMissing("没有给数据目录，读不到本书码位表")
    d = Path(data_dir)
    mk = d / NORM_MARKER
    if mk.is_file():
        try:
            exp = _json.loads(mk.read_text(encoding="utf-8")).get("expected") or []
        except (OSError, ValueError) as e:
            raise NormMissing(f"{mk} 读不出（{e}）：不知道该有哪些码位表，不能当没有表") from e
        miss = [p for p in exp if not (d / p).is_file()]
        if miss:
            raise NormMissing(f"中心库登记了码位表 {'、'.join(miss)}，本机数据目录 {d} 里没有：不退成字面比，这一册停")
    return CharNorm(codepoints_strict(d, vol))


def load_norm_strict(data_dir, book: str | None = None) -> CharNorm:
    """写 AI 级放行前取本书归一表：只认数据目录里的码位表（``codepoints_strict``），读失败抛 ``CodepointTableError``。"""
    return CharNorm(codepoints_strict(data_dir, book))


def load_norm(book: str | None = None, extra: Mapping[str, str] | None = None) -> CharNorm:
    """取本书的归一表。cv 读不到时只用 ``extra``（永不抛错：归一是增强，拿不到就按字面比，和旧行为一致）。"""
    m: dict[str, str] = {}
    if book:
        try:
            from ._cv import load_book
            spec = load_book(book)
            cps = getattr(spec, "codepoints", None)      # BookSpec.codepoints（cv core/book.py；工作区 config < book_defaults < 册 yaml < 运行覆盖）
            if isinstance(cps, Mapping):
                m.update(cps)
        except Exception:  # noqa: BLE001
            pass
    if not m and not extra and book:       # cv 找不到册时直接读数据目录的码位表（戶→戸 这类不再退成字面比）
        try:
            from ._cv import feedback_root
            m.update(codepoints_of(feedback_root().parent, book))
        except BaseException:  # noqa: BLE001
            pass
    m.update(extra or {})
    return CharNorm(m)


def simplified_to_trad(ch: str | None, cand: str | None) -> bool:
    """``ch`` 是强简体字、``cand`` 是它的繁体（cv variants 语义正字，如 实→實）？待审格取首选字时用：参校本简体字不抄，取库首位繁体
    （CV4 2026-12-17，R05 ref_simplified）。cv 读不到时 False＝行为同旧代码。"""
    if not ch or not cand or ch == cand or ch not in strong_simplified():
        return False
    try:
        from ._cv import simp_pairs      # (繁, 简) 对：edges.tsv relation=simp 且 ≥2 个来源（与 cv 闸同一判法）
        if (cand, ch) in simp_pairs():
            return True
    except Exception:
        pass
    try:
        from ._cv import VariantMap
        return VariantMap.load().semantic(ch) == cand
    except Exception:
        return False


def no_codepoints_declared(data_dir, book: str | None = None) -> str:
    """本书是否明写了「没有码位表」：``config/book_defaults.yaml`` 或册 yaml 里有非空的 ``no_codepoints: <理由>``。
    返回理由；没写、读不到、读失败一律返回空串（换包闸照拒，GM2 12-25：只有书里明写才放，读不到不算）。"""
    from pathlib import Path
    import yaml
    if data_dir is None or not str(data_dir):
        return ""
    d = Path(data_dir)
    files = [d / "config" / "book_defaults.yaml"] + ([d / "books" / f"{book}.yaml"] if book else [])
    why = ""
    for f in files:
        try:
            y = yaml.safe_load(f.read_text(encoding="utf-8")) or {} if f.exists() else {}
        except (OSError, yaml.YAMLError):
            continue
        v = y.get("no_codepoints") if isinstance(y, dict) else None
        if isinstance(v, str) and v.strip():
            why = v.strip()
    return why

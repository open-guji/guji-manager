"""「留格不出正文」的页（册 yaml ``text_skip_pages:``，GM2 12-04，issue #1763，前移登记 F-QTW-1204d）。

用在装订重装进来的重复半叶（全唐文 060 p94–97 ＝ 059 p181–184 等）：图、切分、识别、字格身份账都照留，
只在**导出、落文本、出待审**这三处把这几页当没有正文——

* 导出（``output.guji_format_export``，``guji land --text`` 与 v0.1 首发都走它）：这几页不进 char／cord，
  book-text 现行版里这几页的 u 由导出器照旧规矩记进 ``u_retired``（gone，不复用）；
* 落文本（``swap.booktext.remap_in_repo``）：这几页上的人裁／手改不算「新包里没有对应格」，不拦（人裁事件本身不动）；
* 出待审（``land``）：这几页的格不开新条目；开着的机器条目按对账规矩关掉，人工／手加条目不动。

yaml 写法（册层或书层都行，按生效配置读；**不进任何 Step 的指纹**，cv 不读这个键）::

    text_skip_pages:
      - pages: "94-97"            # 图片页号：整数、"a-b"、"a,b,c" 或这几种的列表
        dup_of: "059:181-184"     # 可缺：原位（重装页写它重复的是哪册哪几页）
        why: "装订重装的卷226 半叶 0226-22b…24a，原位在 059；QTW 12-04"   # 必填

已出 v0.1 的册要在这几页上生效，只按页补跑：``guji land <册> --text --text-apply --only-pages 94-97``
（范围外整页按 book-text 现行，不连带落别的页）。
"""
from __future__ import annotations

KEY = "text_skip_pages"
_ENTRY_KEYS = {"pages", "dup_of", "why"}


class TextSkipError(SystemExit):
    pass


def _pages_of(v, where: str) -> list[int]:
    items = v if isinstance(v, list) else [v]
    out: list[int] = []
    for it in items:
        if isinstance(it, bool):
            raise TextSkipError(f"✗ {where}.pages 写错了：{it!r}")
        if isinstance(it, int):
            out.append(it)
            continue
        if not isinstance(it, str):
            raise TextSkipError(f"✗ {where}.pages 要写页号（整数、\"a-b\"、\"a,b\"），不是 {type(it).__name__}")
        for t in it.replace("，", ",").split(","):
            t = t.strip()
            if not t:
                continue
            try:
                if "-" in t[1:]:
                    i = t.index("-", 1)
                    lo, hi = int(t[:i]), int(t[i + 1:])
                    if hi < lo:
                        raise ValueError
                    out.extend(range(lo, hi + 1))
                else:
                    out.append(int(t))
            except ValueError:
                raise TextSkipError(f"✗ {where}.pages 写错了：{t!r}") from None
    if not out or any(p < 1 for p in out):
        raise TextSkipError(f"✗ {where}.pages 要写图片页号（从 1 起）：{v!r}")
    return out


def parse(raw, book: str = "") -> dict[int, dict]:
    """``text_skip_pages:`` 原值 → {页号: {dup_of, why}}。写错给一句清楚的错（不静默当没写）。"""
    if raw in (None, [], {}):
        return {}
    name = f"册 {book} 的 {KEY}" if book else KEY
    if not isinstance(raw, list):
        raise TextSkipError(f"✗ {name} 应是列表，每条一段页：[{{pages: \"94-97\", why: …}}]")
    out: dict[int, dict] = {}
    for i, e in enumerate(raw):
        where = f"{name} 第 {i + 1} 条"
        if not isinstance(e, dict):
            raise TextSkipError(f"✗ {where} 应是 {{pages, why, dup_of}}")
        extra = set(e) - _ENTRY_KEYS
        if extra:
            raise TextSkipError(f"✗ {where} 有不认识的键 {sorted(extra)}；只认 {sorted(_ENTRY_KEYS)}")
        if "pages" not in e:
            raise TextSkipError(f"✗ {where} 缺 pages")
        why = str(e.get("why") or "").strip()
        if not why:
            raise TextSkipError(f"✗ {where} 缺 why（为什么不出正文、谁定的、哪天）")
        info = {"why": why, **({"dup_of": str(e["dup_of"])} if e.get("dup_of") else {})}
        for p in _pages_of(e["pages"], where):
            if p in out:
                raise TextSkipError(f"✗ {name}：第 {p} 页写了两次")
            out[p] = info
    return out


def _effective(book: str) -> dict:
    from ._cv import book_config_effective, book_yaml_path
    p = book_yaml_path(book)
    if not p.exists():
        return {}
    return book_config_effective(p, apply_override=False)


def skip_pages(book: str, cfg: dict | None = None) -> dict[int, dict]:
    """本册不出正文的页 {页号: {dup_of?, why}}。``cfg`` 给生效配置字典（测试用）；不给就按 cv 读册配置。
    读不到册配置（没装 cv、没工作区）当没有——同其他导出读册配置的口径；写错了照样报错。"""
    if cfg is None:
        try:
            cfg = _effective(book)
        except TextSkipError:
            raise
        except Exception:  # noqa: BLE001 —— 读不到册配置：没有可跳的页
            return {}
    return parse((cfg or {}).get(KEY), book)


def page_of(cell: str) -> int | None:
    """格号 ``页:列:格…`` → 页号；不是这个形状给 None。"""
    head = str(cell or "").split(":", 1)[0].strip()
    return int(head) if head.isdigit() else None


def drop_cells(cells: list[dict], pages) -> tuple[list[dict], list[str]]:
    """待审格列表里去掉落在 ``pages`` 上的格：返回 (留下的, 去掉的格号)。"""
    ps = set(pages or ())
    if not ps:
        return cells, []
    kept, gone = [], []
    for c in cells:
        a = c.get("cell") or c.get("a") or ""
        if page_of(a) in ps:
            gone.append(a)
        else:
            kept.append(c)
    return kept, gone


def describe(skip: dict[int, dict]) -> str:
    """{页: info} → 「94–97（原位 059:181-184）」这样的一行。"""
    groups: list[tuple[int, int, dict]] = []
    for p in sorted(skip):
        if groups and groups[-1][1] == p - 1 and groups[-1][2] is skip[p]:
            groups[-1] = (groups[-1][0], p, skip[p])
        else:
            groups.append((p, p, skip[p]))
    return "、".join((f"{a}" if a == b else f"{a}–{b}") + (f"（原位 {i['dup_of']}）" if i.get("dup_of") else "")
                    for a, b, i in groups)

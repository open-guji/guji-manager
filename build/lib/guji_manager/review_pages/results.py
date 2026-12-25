"""读人审页存回 db 的结果文档：逐项文档（点即存，带 how）与旧的按页文档，统一成「已确认项」。

逐项文档：`{id, how: click|page_ok, t, page, …结果字段}`（模板 1.1+ 起；char_card 用 c_/k_ 前缀的另有读法，见 cards.py）。
  how=click    人点过这一项；
  how=page_ok  人翻页点了「本页其余都对」，这一项按预选认下；
  没有文档     未确认（没点、也没翻过去）——下游不得当成「全对」。
旧按页文档：`{items:[…]}`（翻页时才存，存在即代表整页已确认），按 how=page_ok 读。
用时文档（s_ 文档）：`{kind: "secs", page, secs, ids}`，翻页时写；模板 2026-12 起另带
  page_ok    本页按预选认下的项 id 列表；
  page_items 本页各项的完整逐项文档（与 i_ 文档同形），一份文档一次写完。
逐项文档是后台 1 秒去抖、顺序补写的，页面关得快或被限流会丢尾巴（全唐文 11-30：75 格只写成 50 份）；
读结果一律先过 `expand`：用 s_ 文档的 page_items 补齐没写成（或比它旧）的逐项文档。
"""
from __future__ import annotations


def is_secs(d: dict) -> bool:
    return d.get("kind") == "secs" and "secs" in d and "id" not in d


def expand(docs: list[dict]) -> list[dict]:
    """原文档 ＋ 从 s_ 文档 page_items 补出的逐项文档（只补没有逐项文档、或逐项文档 t 更旧的项）。
    补出的文档带 `_src: "page"`；旧 s_ 文档（只有 ids）不补，用 `tail_gaps` 列疑似丢尾。"""
    docs = list(docs)
    newest: dict = {}
    for d in docs:
        if not is_secs(d) and d.get("how") in ("click", "page_ok") and "id" in d:
            newest[d["id"]] = max(newest.get(d["id"], -1), d.get("t") or 0)
    extra: dict = {}
    for d in docs:
        if not is_secs(d):
            continue
        for it in d.get("page_items") or []:
            i, t = it.get("id"), it.get("t") or 0
            if i is None or it.get("how") not in ("click", "page_ok") or newest.get(i, -1) >= t:
                continue
            if i in extra and (extra[i].get("t") or 0) >= t:
                continue
            extra[i] = {**{k: d[k] for k in ("page_type", "tpl_version", "book") if k in d}, **it, "_src": "page"}
    return docs + list(extra.values())


def tail_gaps(docs: list[dict]) -> list[dict]:
    """疑似丢尾：s_ 文档列了本页 ids（人已按「本页没问题」），却有 id 既没有逐项文档、也没进 page_items。
    → [{book, page_type, page, n_ids, missing:[…]}]，按页一行；只列有缺的页。"""
    have = set(flatten(docs))
    out = []
    for d in docs:
        if not is_secs(d):
            continue
        miss = [i for i in d.get("ids") or [] if i not in have]
        if miss:
            out.append({"book": d.get("book"), "page_type": d.get("page_type"), "page": d.get("page"),
                        "n_ids": len(d.get("ids") or []), "missing": miss})
    return out


def flatten(docs: list[dict]) -> dict[str, dict]:
    """→ {项 id: 最新的已确认文档}。同一项多份时 t 大的为准（旧按页文档 t 视为 0）。先过 expand 补齐丢尾。"""
    by: dict[str, dict] = {}
    docs = expand(docs)

    def put(it: dict) -> None:
        i = it.get("id", it.get("key"))
        if i is None:
            return
        cur = by.get(i)
        if cur is None or (it.get("t") or 0) >= (cur.get("t") or 0):
            by[i] = it

    for d in docs:
        if is_secs(d):
            continue
        if isinstance(d.get("items"), list):                      # 旧按页文档 / 导出
            for it in d["items"]:
                put({"how": "page_ok", **it})
        elif d.get("how") in ("click", "page_ok"):                # 逐项文档
            put(d)
    return by


def unconfirmed(all_ids, docs: list[dict]) -> list[str]:
    done = flatten(docs)
    return [i for i in all_ids if i not in done]


def secs_by_page(docs: list[dict]) -> dict:
    out: dict = {}
    for d in docs:
        if is_secs(d):
            out[d.get("page")] = out.get(d.get("page"), 0) + (d.get("secs") or 0)
    return out

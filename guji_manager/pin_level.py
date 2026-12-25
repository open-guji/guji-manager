"""产物里「provenance=human／channel=human」的格，哪些其实是 level=ai 的钉（GM2 12-22，CV4 定：manager 统计按裁定 level 判）。

cv 的 char_decide 把 AI 钉和人裁都标成 provenance=human（evidence 里没有 level），读包分不出；这里回查中心库 text_decision：
按册一次拉到本机（ai／human／reader 各串行翻页，同 ``decision_ai_gap``），不逐格查、不 LIKE、不碰 pending_items。
一格的裁定里有人裁（level=human，或确认的 reader）→ 人裁；只有 AI → AI 钉。事件日志里的 AI 钉不在 text_decision，这里认不出（算人裁）。

``ai_pin_keys`` 读不到返回 None＝**分不出 AI 钉**：调用方不得把它们当人裁计，要单列（``HUMAN_UNSPLIT``）并在报告里写明。
"""
from __future__ import annotations

import json
import os

from . import reader_vote as RV

HUMAN_UNSPLIT = "human_unsplit"       # 产物标 human，但没拿到 AI 钉名单，分不出
VOIDED = "human_voided"               # 产物标 human，但这格的事件已作废（decision_void_log，未恢复）且无现行人裁：不当人裁，也不当 AI 依据
UNVERIFIED = "human_unverified"       # 产物标 human，中心库／本机事件里查不到这格的人裁或 AI 事件（来源不明，GM2 12-25，CV2 口径）


def _event_levels(events_dir) -> tuple[set[str], set[str]]:
    """本机事件（经 cv 读口，含 decisions/）里每格的钉级别：(有 level=ai 的格键, 有人裁的格键)。事件行自己带 payload.level。"""
    from ._cv import iter_event_records
    ai, hum = set(), set()
    for _f, r in iter_event_records(events_dir, gate=False):
        pl, tg = r.get("payload") or {}, r.get("target") or {}
        key = tg.get("key")
        if not key or r.get("kind") != "confirm" or tg.get("unit", "cell") != "cell":
            continue
        (ai if pl.get("level") == "ai" else hum if pl.get("level") in ("human", "reader") else set()).add(str(key))
    return ai, hum


def ai_pin_keys(ws_id: str, *, client=None, events_dir=None) -> frozenset[str] | None:
    """本工作区「现行裁定只有 AI（level=ai）、没有人裁」的格键（text_decision 的 cell_key，如 ``03:12:1:13b``）；读不到返回 None。
    ``events_dir`` 给了（本机 feedback/events），事件日志里 level=ai 的钉也并进来（事件行自己带 level）；事件读失败同样返回 None。"""
    try:
        from .decisions_client import DecisionsClient
        dc = client or DecisionsClient()

        def pull(level):
            out, cur = [], 0
            while True:
                rows, cur, more = dc.rows_page(ws_id, since_seq=cur, level=level)
                out += [r for r in rows if r.get("kind") == "confirm" and r.get("unit", "cell") == "cell"]
                if not more:
                    return out
        ai = pull("ai")
        hum = {(r.get("book"), r.get("u")) for lv in ("human", "reader") for r in pull(lv) if lv == "human" or RV.reader_confirmed({**r, "level": "reader"})}
        ev_ai, ev_hum = _event_levels(events_dir) if events_dir else (set(), set())
    except Exception:  # noqa: BLE001
        return None
    keys = {r["cell_key"] for r in ai if r.get("cell_key") and (r.get("book"), r.get("u")) not in hum}
    return frozenset((keys | ev_ai) - ev_hum)


def human_pin_keys(ws_id: str, *, client=None, events_dir=None, addr_of_u=None) -> frozenset[str] | None:
    """本工作区「有人裁（level=human，或确认的 reader）」的格键：text_decision 的 cell_key，加上按 u 经身份账换成现行地址的键
    （``addr_of_u(book, u)`` → 不带册前缀的 页:列:格，缺省取 ai_hold 的账现行行），再并本机事件里 level 为 human／reader 的格键。
    没写 level 的旧事件：text_decision 里是回填后现算的级别（与用户本人同级），已在这里。读不到返回 None＝分不出（不降级）。"""
    try:
        from .decisions_client import DecisionsClient
        dc = client or DecisionsClient()
        keys: set[str] = set()
        for lv in ("human", "reader"):
            cur = 0
            while True:
                rows, cur, more = dc.rows_page(ws_id, since_seq=cur, level=lv)
                for r in rows:
                    if r.get("kind") != "confirm" or r.get("unit", "cell") != "cell":
                        continue
                    if lv == "reader" and not RV.reader_confirmed({**r, "level": "reader"}):
                        continue
                    if r.get("cell_key"):
                        keys.add(str(r["cell_key"]))
                    if r.get("u") is not None and r.get("book") is not None:
                        a = (addr_of_u or _addr_of_u)(r["book"], int(r["u"]))
                        if a:
                            keys.add(f"{r['book']}:{a}")
                if not more:
                    break
        if events_dir:
            keys |= _event_levels(events_dir)[1]
    except Exception:  # noqa: BLE001
        return None
    return frozenset(keys)


def voided_cell_keys(ws_id: str, *, query=None, addr_of_u=None) -> frozenset[str] | None:
    """本工作区 decision_void_log 里（未 restore）作废行涉及的格键（cell_key，及按 u 经账换的现址）。读不到返回 None。"""
    try:
        if query is None:
            from .char_track import _http_query as query
        keys: set[str] = set()
        cur = 0
        while True:
            rows = query("select seq,row_json from decision_void_log where ws=? and seq>? and restored_at is null "
                         "order by seq limit 2000", [ws_id, cur])
            if not rows:
                break
            for seq, rj in rows:
                cur = seq
                try:
                    d = json.loads(rj)
                except (TypeError, ValueError):
                    continue
                if d.get("kind") not in (None, "confirm") or d.get("unit", "cell") != "cell":
                    continue
                if d.get("cell_key"):
                    keys.add(str(d["cell_key"]))
                if d.get("u") is not None and d.get("book") is not None:
                    a = (addr_of_u or _addr_of_u)(d["book"], int(d["u"]))
                    if a:
                        keys.add(f"{d['book']}:{a}")
    except Exception:  # noqa: BLE001
        return None
    return frozenset(keys)


def _addr_of_u(book, u) -> str | None:
    try:
        from .ai_hold import _uid_ledger
        led = _uid_ledger(str(book))
        return led.get(int(u)) if led is not None else None
    except Exception:  # noqa: BLE001
        return None


def known_level(pin_level: str | None) -> str | None:
    """产物 ``evidence.pin_level`` 里可信的级别：human／ai。``library``（字形库人裁入库记录，库里 provenance=human 的刻例也含 AI 钉）
    表示级别未知（CV4 12-22 更正），与没有该字段同样处理——回查名单，名单也没有才记分不出。"""
    return pin_level if pin_level in ("human", "ai") else None


def human_kind(cell_id: str, prov_human: bool, ai_pins: frozenset[str] | None, pin_level: str | None = None,
               human_keys: frozenset[str] | None = None, voided_keys: frozenset[str] | None = None) -> str | None:
    """产物格 → ``"human"``（人裁）／``"ai"``（AI 钉）／``HUMAN_UNSPLIT``（没拿到名单，分不出）／None（不是人裁放行）。
    ``cell_id`` 可带册前缀（``03:12:1:13b``）；名单里的键也是这个形。
    ``pin_level``：产物格 ``evidence.pin_level``（human／ai／library；library＝级别未知，当没有）。
    产物自带 human／ai 就以它为准；没有（含 library）才查名单。
    ``human_keys``（``human_pin_keys``）给了：不在 AI 钉名单、也不在人裁名单的格＝``UNVERIFIED``（来源不明，不当人裁；
    没给＝老行为，不在 AI 钉名单就算人裁）。"""
    if not prov_human:
        return None
    pin_level = known_level(pin_level)
    if pin_level:
        return "ai" if pin_level == "ai" else "human"
    if ai_pins is None:
        return HUMAN_UNSPLIT
    if cell_id in ai_pins:
        return "ai"
    if voided_keys and cell_id in voided_keys and not (human_keys and cell_id in human_keys):
        return VOIDED
    if human_keys is not None and cell_id not in human_keys:
        return UNVERIFIED
    return "human"


def workspace_ai_pins(ws_dir=None) -> frozenset[str] | None:
    """工作区（缺省 cv 的 workspace_root）的 AI 钉名单：中心库 text_decision ＋本机 feedback/events（事件行自带 level）。
    取不到工作区 id、本机事件目录或中心库返回 None＝分不出 AI 钉。"""
    try:
        from pathlib import Path
        from ._cv import workspace_root
        from .datastore.workcopy import data_dir
        ws = Path(ws_dir) if ws_dir else Path(workspace_root())
        import yaml
        ws_id = str((yaml.safe_load((ws / "workspace.yaml").read_text(encoding="utf-8")) or {}).get("id") or "")
        if not ws_id:
            return None
        ev = data_dir(ws) / "feedback" / "events"
        ai = ai_pin_keys(ws_id, events_dir=ev)
        if ai is None or os.environ.get("GUJI_VOIDED_NONHUMAN", "1") in ("0", "false", "no"):
            return ai
        # 事件已作废（decision_void_log）且没有现行人裁的格：不当人裁、也不当 AI 依据——读口按「非人裁」处理，
        # 并进这张名单（名单里的格＝产物标 human 也不算人裁）。查不到作废日志或人裁名单就不并（老行为）。
        vd, hk = voided_cell_keys(ws_id), human_pin_keys(ws_id, events_dir=ev)
        if vd is None or hk is None:
            return ai
        return frozenset(ai | (vd - hk))
    except Exception:  # noqa: BLE001
        return None

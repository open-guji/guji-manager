"""产物里「provenance=human／channel=human」的格，哪些其实是 level=ai 的钉（GM2 12-22，CV4 定：manager 统计按裁定 level 判）。

cv 的 char_decide 把 AI 钉和人裁都标成 provenance=human（evidence 里没有 level），读包分不出；这里回查中心库 text_decision：
按册一次拉到本机（ai／human／reader 各串行翻页，同 ``decision_ai_gap``），不逐格查、不 LIKE、不碰 pending_items。
一格的裁定里有人裁（level=human，或确认的 reader）→ 人裁；只有 AI → AI 钉。事件日志里的 AI 钉不在 text_decision，这里认不出（算人裁）。

``ai_pin_keys`` 读不到返回 None＝**分不出 AI 钉**：调用方不得把它们当人裁计，要单列（``HUMAN_UNSPLIT``）并在报告里写明。
"""
from __future__ import annotations

HUMAN_UNSPLIT = "human_unsplit"       # 产物标 human，但没拿到 AI 钉名单，分不出


def ai_pin_keys(ws_id: str, *, client=None) -> frozenset[str] | None:
    """本工作区「现行裁定只有 AI（level=ai）、没有人裁」的格键（text_decision 的 cell_key，如 ``03:12:1:13b``）；读不到返回 None。"""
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
        hum = {(r.get("book"), r.get("u")) for lv in ("human", "reader") for r in pull(lv) if lv == "human" or r.get("confirmed")}
    except Exception:  # noqa: BLE001
        return None
    return frozenset(r["cell_key"] for r in ai if r.get("cell_key") and (r.get("book"), r.get("u")) not in hum)


def human_kind(cell_id: str, prov_human: bool, ai_pins: frozenset[str] | None) -> str | None:
    """产物格 → ``"human"``（人裁）／``"ai"``（AI 钉）／``HUMAN_UNSPLIT``（没拿到名单，分不出）／None（不是人裁放行）。
    ``cell_id`` 可带册前缀（``03:12:1:13b``）；名单里的键也是这个形。"""
    if not prov_human:
        return None
    if ai_pins is None:
        return HUMAN_UNSPLIT
    return "ai" if cell_id in ai_pins else "human"

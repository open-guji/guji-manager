"""产物里「provenance=human／channel=human」的格，哪些其实是 level=ai 的钉（GM2 12-22，CV4 定：manager 统计按裁定 level 判）。

cv 的 char_decide 把 AI 钉和人裁都标成 provenance=human（evidence 里没有 level），读包分不出；这里回查中心库 text_decision：
按册一次拉到本机（ai／human／reader 各串行翻页，同 ``decision_ai_gap``），不逐格查、不 LIKE、不碰 pending_items。
一格的裁定里有人裁（level=human，或确认的 reader）→ 人裁；只有 AI → AI 钉。事件日志里的 AI 钉不在 text_decision，这里认不出（算人裁）。

``ai_pin_keys`` 读不到返回 None＝**分不出 AI 钉**：调用方不得把它们当人裁计，要单列（``HUMAN_UNSPLIT``）并在报告里写明。
"""
from __future__ import annotations

HUMAN_UNSPLIT = "human_unsplit"       # 产物标 human，但没拿到 AI 钉名单，分不出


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
        hum = {(r.get("book"), r.get("u")) for lv in ("human", "reader") for r in pull(lv) if lv == "human" or r.get("confirmed")}
        ev_ai, ev_hum = _event_levels(events_dir) if events_dir else (set(), set())
    except Exception:  # noqa: BLE001
        return None
    keys = {r["cell_key"] for r in ai if r.get("cell_key") and (r.get("book"), r.get("u")) not in hum}
    return frozenset((keys | ev_ai) - ev_hum)


def human_kind(cell_id: str, prov_human: bool, ai_pins: frozenset[str] | None, pin_level: str | None = None) -> str | None:
    """产物格 → ``"human"``（人裁）／``"ai"``（AI 钉）／``HUMAN_UNSPLIT``（没拿到名单，分不出）／None（不是人裁放行）。
    ``cell_id`` 可带册前缀（``03:12:1:13b``）；名单里的键也是这个形。
    ``pin_level``：产物格 ``evidence.pin_level``（cv 分支 claude/pin-level-evidence：human／ai／library，library＝字形库人裁入库，按人裁算）。
    产物自带就以它为准；旧产物没有该字段（None）才查名单。"""
    if not prov_human:
        return None
    if pin_level in ("human", "ai", "library"):
        return "ai" if pin_level == "ai" else "human"
    if ai_pins is None:
        return HUMAN_UNSPLIT
    return "ai" if cell_id in ai_pins else "human"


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
        return ai_pin_keys(ws_id, events_dir=data_dir(ws) / "feedback" / "events")
    except Exception:  # noqa: BLE001
        return None

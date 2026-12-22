"""暂不落的 AI 级裁定批次（tools/dianjiao/ai_hold/暂不落AI批次.tsv：ws、批次 fnmatch、原因、谁放开）。GM2 12-22，QTW 要。
管 manager 自己落 AI 字的路：land-web --include-ai（event_votes）、decision ai-gap／consumed-sweep --ai 的「可补」名单。
人裁（level=human／reader）永远不受影响。cv 重放／collect 读裁定库那条路不过这里（要在那边另跳）。"""
from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import Path

_F = Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "ai_hold" / "暂不落AI批次.tsv"


def hold_rules() -> list[tuple[str, str, str]]:
    out = []
    try:
        for ln in _F.read_text(encoding="utf-8").splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 2:
                out.append((c[0], c[1], c[2] if len(c) > 2 else ""))
    except OSError:
        pass
    return out


def held(ws: str, batch: str | None, level: str | None = "ai") -> str | None:
    """这条 AI 级裁定该不该暂不落：命中返回原因，否则 None。人裁不拦。"""
    if level in ("human", "reader") or not batch:
        return None
    for w, pat, why in hold_rules():
        if w == ws and fnmatchcase(str(batch), pat):
            return why or "暂不落"
    return None

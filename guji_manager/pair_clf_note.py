"""异体字对分类器放行通道（cv dev 988b3b65，channel=pair_clf、provenance=match）在 manager 里的口径（CV0／CV4 12-24，GM2 写）。

- 它是**机器放行**：``provenance=match`` 只表示字形匹配通道，**不是整理本同字**，不能当「整理本／参校本同字」那条独立依据去改书文已有字
  （``ai_hold.vision_only_unbacked`` 只认事件载荷 ``ref``／机器首选，对账、换包保现字都不看 channel）；放行的格不入刻例（``lib_backfill.released_by_pair_form``）。
- 与整理本字、库首位冲突没放的，记 ``evidence.pair_clf_admit_conflict={pair, model, ref, coord, lib_top}``，待审卡上写成一句人话（本模块）。
"""
CHANNEL = "pair_clf"


def is_pair_clf(ch: dict | None) -> bool:
    """这一格是不是异体分类器放行的（通道名或证据里有 pair_clf_admit）。"""
    ev = (ch or {}).get("evidence") or {}
    return (ch or {}).get("channel") == CHANNEL or bool(ev.get("pair_clf_admit"))


def conflict_note(ev: dict | None) -> str | None:
    """待审卡上的一句话：分类器读成什么、整理本／库首位是什么、为什么没放。没有冲突记录返回 None。"""
    c = (ev or {}).get("pair_clf_admit_conflict")
    if not isinstance(c, dict):
        return None
    pair = str(c.get("pair") or "")
    bits = []
    if c.get("ref"):
        bits.append(f"整理本是「{c['ref']}」")
    if c.get("coord") and c.get("coord") != c.get("ref"):
        bits.append(f"坐标对位是「{c['coord']}」")
    if c.get("lib_top"):
        bits.append(f"字形库首位是「{c['lib_top']}」")
    other = "、".join(bits) or "别的依据"
    return f"异体分类器（{pair}）读成「{c.get('model') or '?'}」，但{other}，两边不一致，没有自动放行，请人看图定。"

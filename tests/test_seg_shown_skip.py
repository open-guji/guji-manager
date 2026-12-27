"""切分档票带字旧事件跳过表（feedback/seg_shown.py，GM2 12-23）：该拦的拦、普通定字票照落、用户答照落后放行。"""
import json

from guji_manager.feedback import seg_shown as S
from guji_manager.feedback.web_votes import vote_char


def _table(tmp_path, allow=()):
    p = tmp_path / "t.json"
    p.write_text(json.dumps({"skip": [{"id": "evt_x", "book": "1", "u": 8113, "char": "㗋", "card": "pi_d87940921a68"}], "allow": list(allow)},
                            ensure_ascii=False), encoding="utf-8")
    return p


def test_blocked_exact_cell_and_char_only(tmp_path):
    p = _table(tmp_path)
    assert "待用户定" in S.blocked("1", 8113, "㗋", p)
    assert S.blocked("1", 8113, "疾", p) == ""        # 同格别的字（普通定字）不拦
    assert S.blocked("1", 9999, "㗋", p) == ""        # 别的格
    assert S.blocked("2", 8113, "㗋", p) == ""        # 别的册
    assert S.blocked("1", None, "㗋", p) == ""


def test_user_allow_releases_row_and_vote_gate(tmp_path, monkeypatch):
    p = _table(tmp_path, allow=["pi_d87940921a68"])
    assert S.blocked("1", 8113, "㗋", p) == ""
    monkeypatch.setattr(S, "FILE", _table(tmp_path, allow=["pi_d87940921a68"]))
    v = {"choice": "cut", "char": "㗋", "shown": "疾", "item": "pi_d87940921a68"}
    assert vote_char(v) == "㗋"                         # 用户已答照落的卡，新闸不再拦
    assert vote_char({**v, "item": "pi_other"}) == ""   # 别的卡照拦


def test_shipped_table_has_card_on_every_row():
    d = json.loads(S.FILE.read_text(encoding="utf-8"))
    assert d["skip"] and all(r.get("card") and r.get("id") for r in d["skip"])
    # 12-27 用户 12-23 已答「照落」：放行的卡进了 allow；skip 里剩下的行（hold 等）其卡不得同时在 allow
    assert not ({r["card"] for r in d["skip"]} & set(d["allow"]))

"""中心库关单闸读的两张清单要和代码一致（Worker 每 5 分钟从 dev 读）。"""
from pathlib import Path

from guji_manager.review import settle_sync as S

D = Path(__file__).resolve().parents[1] / "tools" / "dianjiao" / "ai_hold"


def _lines(name):
    return [x.strip() for x in (D / name).read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]


def test_close_reason_list_matches_code():
    assert _lines("关单理由格式.txt") == list(S.CLOSE_WHY_PREFIXES)


def test_close_signer_list_has_settle_and_no_blank_or_quote():
    signers = _lines("关单署名.txt")
    assert S.BY in signers and len(signers) == len(set(signers))
    assert all("'" not in x and "\\" not in x and len(x) <= 60 for x in signers)

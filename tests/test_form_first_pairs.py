"""按刻形走、文意不放的四对（总管 12-27）：写入一致闸 final_hold 要挡；组里别的真异义对不被一起拿掉。"""
import pytest
from guji_manager.feedback.majority import IMAGE_ONLY_PAIRS, FORM_FIRST_PAIRS, final_hold

@pytest.mark.parametrize("a,b", [("寇", "㓂"), ("候", "𠋫"), ("宫", "宮"), ("塡", "填"), ("象", "𧰼"), ("㐲", "伏"), ("㨂", "揀"), ("嵷", "嵸"), ("涅", "𣵀"), ("礡", "礴"), ("樵", "藮"), ("炎", "𤆌"), ("冈", "罔")])
def test_pairs_in_image_only(a, b):
    assert frozenset((a, b)) in FORM_FIRST_PAIRS and frozenset((a, b)) in IMAGE_ONLY_PAIRS

@pytest.mark.parametrize("a,b", [("寇", "冠"), ("侯", "候"), ("官", "宮"), ("逢", "遭"), ("愼", "慎"), ("逢", "逄"), ("刺", "剌"), ("侯", "𠋫")])
def test_other_pairs_not_removed(a, b):
    assert frozenset((a, b)) not in FORM_FIRST_PAIRS

class _T:
    def __init__(self, key): self.key = key; self.book = key.split(":")[0]
class _E:
    def __init__(self, key): self.target = _T(key); self.payload = {"basis": "wenyi_majority"}

@pytest.mark.parametrize("ch,other", [("寇", "㓂"), ("候", "𠋫"), ("宫", "宮"), ("塡", "填"), ("象", "𧰼"), ("㐲", "伏"), ("涅", "𣵀"), ("冈", "罔")])
def test_final_hold_blocks(ch, other):
    hold = final_hold(lambda *a, **k: None, frozenset(), {}, book=None)
    assert "须看图" in (hold(_E("01:1:1:1"), ch, {other}, "", "") or "")

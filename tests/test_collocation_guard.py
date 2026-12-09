"""前后字搭配硬检查（tools/dianjiao/collocation_guard.py）：只拦不放，并接进 collect.release_gate。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "dianjiao"))
import collocation_guard as CG  # noqa: E402

from guji_manager import collect as C  # noqa: E402


def test_ganzhi():
    assert CG.conflict("己", "己丑辛卯癸", "")          # 癸己 不存在
    assert CG.conflict("已", "癸", "")
    assert CG.conflict("巳", "甲", "") and not CG.conflict("巳", "癸", "") and not CG.conflict("巳", "乙", "")
    assert not CG.conflict("己", "戊", "")              # 戊己校尉
    assert CG.conflict("己", "辰", "午") and CG.conflict("已", "", "午") and not CG.conflict("巳", "辰", "午")
    assert CG.conflict("己", "", "子") and not CG.conflict("己", "", "丑") and not CG.conflict("己", "自", "子")
    assert not CG.conflict("己", "", "") and not CG.conflict("已", "而", "矣")


def test_qiangan():
    assert CG.conflict("千", "若", "") and CG.conflict("千", "", "戈") and CG.conflict("千", "江", "")
    assert CG.conflict("干", "", "里") and CG.conflict("干", "", "秋") and CG.conflict("干", "三", "")
    assert not CG.conflict("干", "若", "") and not CG.conflict("千", "", "里") and not CG.conflict("千", "三", "")
    assert not CG.conflict("千", "", "") and not CG.conflict("干", "天", "")


def test_riyue():
    assert CG.conflict("曰", "今", "") and CG.conflict("曰", "終", "") and CG.conflict("曰", "", "月")
    assert CG.conflict("日", "子", "") and not CG.conflict("曰", "子", "") and not CG.conflict("曰", "一", "")
    assert not CG.conflict("日", "今", "") and not CG.conflict("曰", "", "")


def test_unrelated_char_untouched():
    assert CG.conflict("十", "若", "") is None


def test_release_gate_blocks_only():
    pairs = C.context_pairs("殿本")
    r = {"conf": "high", "ctx": {"left": "己丑辛卯癸", "right": "朔"}}
    why = C.release_gate("己", "己", "己", r, pairs, None, {}, {})
    assert why and "搭配矛盾" in why
    ok = {"conf": "high", "ctx": {"left": "己丑辛卯癸", "right": "朔"}}
    assert C.release_gate("巳", "巳", "巳", ok, pairs, None, {}, {}) is None
    assert C.release_gate("己", "己", "己", {"conf": "high"}, pairs, None, {}, {}) is None   # 没有上下文＝不检查
    assert C.release_gate("己", "己", "己", {"conf": "high"}, pairs, None, {}, {}, ctx=("癸", "")) is not None

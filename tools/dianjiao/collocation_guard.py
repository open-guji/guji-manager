"""前后字搭配硬检查（只拦不放；GM3 12-06，Book 派单 #1）。

放行闸（`collect.release_gate`）之前再加一道：AI 判的字若与前后字的**固定搭配**矛盾，就不放，转网站待审。
只会多拦，不会多放；表里没有的搭配一律不表态（返回 None）。用于纯文意字组：己已巳、日曰、千干。

- 干支：天干十个、地支十二个，干支成对必须同奇偶（甲子、乙丑…癸亥）。前面是天干、AI 判「巳」但不配（如「己巳」配、「甲巳」不配）；
  前面是天干、AI 判「己／已」（天干后不接己，除「戊己」）；前后是地支序列（辰＿午）而 AI 判「己／已」；
  AI 判「己」而后面跟地支且不同奇偶；统统拦。（己已巳多数票对金标 6 错里 2 个是干支：癸□ 判成「癸己」，见 ai-team 己已巳多数票错6格-原因分析-1205。）
- 千干：词例表（`collocation/千干.tsv`，列 word、char、kind）。「千里、千秋、數千、三千」只能是千；「若干、干戈、干犯、江干」只能是干。
- 日曰：「今日、明日、終日、日月」只能是日；「子曰、詩曰、孔子曰」只能是曰（「一曰、二曰」两可，不拦）。

用法：
    from collocation_guard import conflict
    why = conflict("己", left="…辛卯癸", right="…")   # 返回矛盾原因，没有矛盾返回 None
left、right 是这格前后的原文（取最近的 3 个字就够），不含待判字本身。
"""
from __future__ import annotations

import csv
from pathlib import Path

STEMS = "甲乙丙丁戊己庚辛壬癸"
BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
TABLE = Path(__file__).resolve().parent / "collocation" / "千干.tsv"
_WORDS: dict[str, dict[str, set[str]]] | None = None


def _ganzhi_ok(stem: str, branch: str) -> bool:
    return STEMS.index(stem) % 2 == BRANCHES.index(branch) % 2


def _ganzhi(ai: str, l1: str, r1: str, l2: str) -> str | None:
    if ai not in "己已巳":
        return None
    if l1 and l1 in STEMS:                                    # 天干＋待判字
        if ai in "己已" and l1 != "戊":                       # 戊己（戊己校尉）除外
            return f"前字「{l1}」是天干，天干后不接「{ai}」（干支应为「{l1}」配地支「巳」）" if _ganzhi_ok(l1, "巳") else \
                   f"前字「{l1}」是天干，天干后不接「{ai}」"
        if ai == "巳" and not _ganzhi_ok(l1, "巳"):
            return f"「{l1}巳」不是干支（{l1}不配巳）"
    if ai in "己已" and (l1 == "辰" or r1 == "午" or (l1 in BRANCHES and r1 in BRANCHES and l1 and r1)):
        return f"在地支序列里（{l1}＿{r1}），应为「巳」"
    if ai == "己" and r1 and r1 in BRANCHES and not _ganzhi_ok("己", r1) and l1 not in ("自", "知", "利", "克", "反", "舍", "捨", "忘", "為", "以", "由"):
        return f"「己{r1}」不是干支（己不配{r1}），而前字不是常见的「自己」类搭配"
    return None


def _load() -> dict[str, dict[str, set[str]]]:
    """词例表：{"rows": [(词, 该词必须的字)]}"""
    global _WORDS
    if _WORDS is None:
        rows = []
        if TABLE.exists():
            with open(TABLE, encoding="utf-8", newline="") as f:
                for r in csv.DictReader((ln for ln in f if not ln.startswith("#")), delimiter="\t"):
                    w, c = (r.get("word") or "").strip(), (r.get("char") or "").strip()
                    if w and c and c in w:
                        rows.append((w, c))
        _WORDS = {"rows": rows}      # type: ignore[assignment]
    return _WORDS


def _words(ai: str, left: str, right: str, pair: str) -> str | None:
    """词例矛盾：AI 判 ai，把 ai 换成同组另一字 other，若 (left+other+right) 里含「只能是 other」的词例而不含「只能是 ai」的词例 → 矛盾。"""
    other = pair.replace(ai, "")
    if len(other) != 1:
        return None
    rows = _load()["rows"]      # type: ignore[index]
    for w, c in rows:
        if c not in pair:
            continue
        i = w.index(c)
        pre, post = w[:i], w[i + 1:]
        if left.endswith(pre) and right.startswith(post) and c != ai:   # 词例要求的是 other，AI 却判成 ai
            # 若同位置也有要求 ai 的词例（如 千里 vs 干里 不会有），不表态；否则拦
            for w2, c2 in rows:
                if c2 == ai:
                    j = w2.index(c2)
                    if left.endswith(w2[:j]) and right.startswith(w2[j + 1:]):
                        break
            else:
                return f"词例「{w}」要求「{c}」，AI 判「{ai}」与前后字搭配矛盾"
    return None


# 日曰：只写不会两可的几类（一曰、二曰 两可，不在内）
_RI_ONLY = ("今", "明", "昨", "每", "終", "累", "旬", "竟", "連", "逐", "翌", "整")
_YUE_LEFT = ("子", "詩", "書", "傳", "孔", "孟", "易", "禮", "老", "莊", "荀", "云")
_NUMERAL = "一二三四五六七八九十百千萬數幾餘兩半"


def _riyue(ai: str, l1: str, r1: str) -> str | None:
    if ai == "曰":
        if (l1 and l1 in _RI_ONLY) or (r1 == "月" and not (l1 and l1 in _NUMERAL)):
            return f"「{l1}曰{r1}」不通：前字「{l1}」或后字「{r1}」的搭配只能是「日」"
        if r1 and r1 in "夜中出入長短暮晚" and not (l1 and l1 in "云子詩書傳"):
            return f"「曰{r1}」不通：后字「{r1}」的搭配多为「日」"
    if ai == "日" and l1 and l1 in _YUE_LEFT:
        return f"「{l1}日」不通：前字「{l1}」后接引语，应为「曰」"
    return None


def conflict(ai: str, left: str, right: str) -> str | None:
    """AI 字 ai 与前后字搭配矛盾 → 返回原因；没有矛盾（或表里没有）返回 None。只拦，不放。"""
    left, right = left or "", right or ""
    l1, r1, l2 = left[-1:], right[:1], left[-2:-1]
    if ai in "己已巳":
        return _ganzhi(ai, l1, r1, l2)
    if ai in "千干":
        return _words(ai, left, right, "千干") or _num_qian(ai, l1, r1)
    if ai in "日曰":
        return _riyue(ai, l1, r1)
    return None


def _num_qian(ai: str, l1: str, r1: str) -> str | None:
    if ai == "干" and l1 and l1 in "一二三四五六七八九十百萬數幾餘兩" and r1 not in ("戈", "支", "城", "謁"):
        return f"前字「{l1}」是数词，「{l1}干」应为「千」"
    return None


if __name__ == "__main__":
    c = conflict
    assert c("己", "己丑辛卯癸", "") and c("已", "癸", "") and c("巳", "甲", "") and not c("巳", "癸", "")
    assert not c("己", "戊", "") and not c("己", "", "")
    print("ok")

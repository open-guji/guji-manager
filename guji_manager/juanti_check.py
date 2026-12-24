"""卷号连续性检查（QTW 12-24 提，GM2 做成跨书通用，只告警不拦）。

做法：每册 char.json 里，每页第 1 列的文字若形如 ``<书名前缀>卷<数>[目錄|終|考證]``（整列很短），就是一个卷题行；
把卷题按（册，页）读序排，数解析成整数，相邻题须相等或差 1，读不成数的也报。全唐文 1–120 册靠它查出 9 处
（「百」被拆成「一＋白」、卷题后多一格墨点等，见全唐文书仓 经验/卷题连续性检查-2026-12-24.md）。

放过：``卷上/中/下``、``卷首``、``附卷``、``卷之…`` 前缀里的「之」「第」、缺卷（书仓给 ``missing`` 集合，或整册只有一个题）；没有卷题的书
（卷题行少于 3 个）整体跳过。目錄题与正文题分开各自排序（目錄题的数应等于紧随其后的正文题）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

_DIG = {"〇": 0, "零": 0, "○": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_UNIT = {"十": 10, "百": 100, "千": 1000}
_TITLE = re.compile(r"^(?P<pre>[^卷]{0,14}?)卷(?P<mid>[之第]?)(?P<num>[^目録錄终終考證证]{1,8}?)(?P<suf>目錄|目录|終|终|考證|考证)?$")
_SKIP_NUM = re.compile(r"^(上|中|下|首|末|附|附錄|附录|序)")


def parse_num(s: str) -> int | None:
    """「一百十一」→111；「一一一」（逐位）→111；「十」→10；读不成数 → None。"""
    if not s:
        return None
    if any(ch in _UNIT for ch in s):
        total, cur = 0, None
        for ch in s:
            if ch in _DIG:
                cur = _DIG[ch] if cur is None else cur * 10 + _DIG[ch]
            elif ch in _UNIT:
                total += (1 if cur is None else cur) * _UNIT[ch]
                cur = None
            else:
                return None
        return total + (cur or 0)
    if all(ch in _DIG for ch in s):
        v = 0
        for ch in s:
            v = v * 10 + _DIG[ch]
        return v
    return None


def _col_text(col: dict) -> str:
    return "".join(x.get("c", "") for x in col.get("cells") or [])


def column1_text(page: dict) -> str:
    for col in page.get("columns") or []:
        if col.get("col") == 1:
            return _col_text(col)
    return ""


def _parse_title(t: str):
    if "卷" not in t or len(t) > 24:
        return None
    m = _TITLE.match(t)
    if not m or len(m["pre"]) < 2:        # 要有书名前缀（「欽定全唐文卷…」）；单列的「卷十四」不是卷题
        return None
    num = m["num"]
    if _SKIP_NUM.match(num):
        return None
    sf = m["suf"] or ""
    kind = "目錄" if sf.startswith("目") else ("終" if sf in ("終", "终") else ("考證" if sf else "正文"))
    n = parse_num(re.sub(r"(之?[上中下])+$", "", num))      # 「卷二十七下之上」按 27 记，同一卷分上下相等不算断
    return {"text": t, "pre": m["pre"], "num": n, "numtxt": num, "kind": kind, "unparsed": n is None}


def titles(char: dict) -> list[dict]:
    """一册里的卷题行：[{page, col, tail, text, pre, num, kind(正文|目錄|終|考證), unparsed}]。
    卷首题（第 1 列）和卷末题（别的列，如後漢書最左列）、一页里新卷开头的题都收，一起按读序排：卷末题与本卷卷首题同号，
    相等算接得上，读错的卷末题和前后都对不上会被报。一页上有 ≥3 列都形如卷题的是总目页（一页列好几卷），整页不收。
    上／中／下、卷首、附卷等放过不收。"""
    out = []
    for pg in char.get("pages") or []:
        cand = []
        for col in pg.get("columns") or []:
            d = _parse_title(_col_text(col))
            if d:
                cand.append((col.get("col"), d))
        if len(cand) >= 3:
            continue
        for c, d in cand:
            out.append({**d, "page": int(pg.get("page", 0)), "col": c, "tail": c != 1})
    return out


def _pre_dist(pre: str, top: str) -> int:
    """前缀编辑距离，□（缺字）与任何字相等（不计代价）。"""
    m, n = len(pre), len(top)
    d = list(range(n + 1))
    for i in range(1, m + 1):
        prev, d[0] = d[0], i
        for j in range(1, n + 1):
            cur = d[j]
            same = pre[i - 1] == top[j - 1] or pre[i - 1] == "□" or top[j - 1] == "□"
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (0 if same else 1))
            prev = cur
    return d[n]


def _pre_match(pre: str, top: str) -> bool:
    """前缀对得上最常见前缀：编辑距离 ≤1（缺字 □ 当通配，不计）；「魏□心」对「魏志」距离 1，「欽定仝唐文」对「欽定全唐文」距离 1。
    最常见前缀只有 2 个字时，只有带 □ 的才放宽（两字前缀随便差一字会把正文里含「卷」的行放进来）。"""
    if sum(1 for c in pre if c != "□") * 2 < len(pre):      # 前缀大半是 □（没识别出的卷题列）：没有可核的字，不收
        return False
    if len(top) <= 2 and pre[:1] not in (top[:1], "□"):      # 两字前缀（魏志／蜀志／吳志是三部分）：首字必须对上，免得把別部分的卷题收进来
        return False
    tol = 1 if (len(top) >= 3 or "□" in pre) else 0
    return abs(len(pre) - len(top)) <= tol and _pre_dist(pre, top) <= tol


def cn_forms(n: int) -> list[str]:
    """卷号 n 的常见中文写法（一百十一／一百一十一），给含 □ 的卷号配数用。"""
    dg = "〇一二三四五六七八九"
    out = set()
    if n < 10:
        out.add(dg[n])
    elif n < 100:
        t, o = divmod(n, 10)
        out.add(("" if t == 1 else dg[t]) + "十" + (dg[o] if o else ""))
        out.add(dg[t] + "十" + (dg[o] if o else ""))
        out.add(dg[t] + dg[o])
    else:
        h, r = divmod(n, 100)
        base = dg[h] + "百"
        if r == 0:
            out.add(base)
        elif r < 10:
            out.update({base + dg[r], base + "〇" + dg[r], base + "零" + dg[r]})
        else:
            for x in cn_forms(r):
                out.add(base + x)
            out.add(base + dg[r // 10] + "十" + (dg[r % 10] if r % 10 else ""))
    return sorted(out)


def _fits(num_txt: str, n: int) -> bool:
    """含 □ 的卷号文本能不能配上卷号 n：不是 □ 的字都在 n 的某个中文写法里，且长度不超过写法长度 +1。"""
    known = [c for c in num_txt if c != "□"]
    for f in cn_forms(n):
        if len(num_txt) <= len(f) + 1 and all(c in f for c in known):
            return True
    return False


def _strip_suf(num_txt: str) -> str:
    import re as _re
    return _re.sub(r"(之?[上中下])+$", "", num_txt)


def check(vols: list[tuple[str, dict]], *, missing: set[int] | None = None, min_titles: int = 3) -> dict:
    """``vols``：[(册, char.json 内容)]，按册序。返回 {"skipped": bool, "n_titles": int, "prefix": str, "findings": [{vol, page, text, why}]}。

    只认出现最多的书名前缀（如「欽定全唐文」）的卷题，正文里恰好含「卷」字的行（舒卷、三十卷）前缀不同，不收。
    前一题与后一题对得上、中间一题对不上的，只报中间那题（不把后面连着的好题也报成错）。目錄题不是每卷都有，
    间隔恰为 2 的不报。分级：hard＝读不成数、倒退、与前后题都接不上（像读错）；soft＝往前跳（疑漏卷题、缺卷、总目页）。"""
    from collections import Counter
    missing = missing or set()
    allt = []
    for vol, ch in vols:
        for t in titles(ch):
            allt.append({**t, "vol": vol})
    pre_n = Counter(t["pre"] for t in allt if "□" not in t["pre"])
    top = pre_n.most_common(1)[0][0] if pre_n else ""
    allt = [t for t in allt if top and _pre_match(t["pre"], top)]
    allt.sort(key=lambda t: (len(t["vol"]), t["vol"], t["page"], t["col"] or 0))      # 读序：册、页、列（第 1 列在右，先读）
    if len(allt) < min_titles:
        return {"skipped": True, "n_titles": len(allt), "prefix": top, "findings": []}
    findings = []

    def _ok(prev, n, kind, slack=0):
        if n == prev or n == prev + 1 + slack:
            return True
        if kind == "目錄" and n == prev + 2:
            return True
        return n > prev and set(range(prev + 1, n)) <= missing

    for kind in ("正文", "目錄", "終", "考證"):
        seq = [x for x in allt if x["kind"] == kind]
        prev = None
        slack = 0                      # 刚报过一个「像读错」的题，它占了一卷的位置：下一题允许多跳一卷
        for i, t in enumerate(seq):
            if t["pre"] != top and "□" not in t["pre"]:        # 书名前缀单字不符（仝／全 之类）：提示
                findings.append({"vol": t["vol"], "page": t["page"], "text": t["text"], "level": "soft",
                                 "why": f"书名前缀「{t['pre']}」与「{top}」不符（疑错字）"})
            if t["unparsed"]:
                numtxt = t.get("numtxt") or t["text"].split("卷", 1)[-1]
                if "□" in numtxt and prev is not None:
                    # 卷号含 □：按能配上的数对前后——配得上前一题的同号或下一号＝待补（提示），配不上才是硬错
                    fit = next((c for c in (prev["num"] + 1, prev["num"]) if _fits(_strip_suf(numtxt).strip("□") or "□", c)), None)
                    if fit is not None:
                        findings.append({"vol": t["vol"], "page": t["page"], "text": t["text"], "level": "soft",
                                         "why": f"卷号含 □，配得上卷 {fit}（待补）"})
                        prev, slack = {**t, "num": fit, "unparsed": False}, 0
                        continue
                    findings.append({"vol": t["vol"], "page": t["page"], "text": t["text"], "level": "hard",
                                     "why": f"卷号含 □ 且配不上前后（前一题 {prev['num']}，应是 {prev['num']} 或 {prev['num'] + 1}）"})
                    slack = 1
                    continue
                findings.append({"vol": t["vol"], "page": t["page"], "text": t["text"], "level": "soft" if "□" in numtxt else "hard",
                                 "why": "卷号含 □（没识别出）" if "□" in numtxt else "卷号读不成数"})
                slack = 1                  # 读不成数的题也占一卷的位置
                continue
            if prev is None or _ok(prev["num"], t["num"], kind, slack) or (slack and t["num"] - prev["num"] <= 1 + slack):
                prev, slack = t, 0
                continue
            nxt = next((x for x in seq[i + 1:] if not x["unparsed"]), None)
            if nxt is not None and 0 <= nxt["num"] - prev["num"] <= 3 and not _ok(t["num"], nxt["num"], kind):
                why = f"卷号 {t['num']} 与前后题（{prev['num']}、{nxt['num']}）都接不上，像读错"
                findings.append({"vol": t["vol"], "page": t["page"], "text": t["text"], "why": why, "level": "hard"})
                slack = 1
                continue                      # 只报这一题，prev 不动
            soft = t["num"] > prev["num"] or t["num"] <= 1     # 往前跳：多半是漏识别／缺卷／总目页；回到卷一＝总目之后正文开始。都是提示级，别的倒退才算硬错
            findings.append({"vol": t["vol"], "page": t["page"], "text": t["text"], "level": "soft" if soft else "hard",
                             "why": f"卷号 {t['num']} 接不上前一题 {prev['num']}（{prev['vol']}册{prev['page']}页）"
                                    + (("，回到第一卷（总目后正文开始？）" if t["num"] <= prev["num"] else f"，往前跳 {t['num'] - prev['num']} 卷（疑漏卷题）") if soft else "，倒退")})
            prev = t
    # 有目錄题、却没有同号正文卷首题：多半是原书缺卷首叶（QTW 12-24：全唐文卷四十六、四百三），提示
    heads = {x["num"] for x in allt if x["kind"] == "正文" and not x["unparsed"]}
    for x in allt:
        if x["kind"] == "目錄" and not x["unparsed"] and x["num"] not in heads and x["num"] not in missing:
            findings.append({"vol": x["vol"], "page": x["page"], "text": x["text"], "level": "soft",
                             "why": f"卷 {x['num']} 有目錄题、没有卷首题（缺卷首叶？）"})
    return {"skipped": False, "n_titles": len(allt), "prefix": top, "findings": findings}


def check_dir(vdir: Path, **kw) -> dict:
    """book-text 一个版本目录（含 NNN.char.json）整册对一遍。"""
    vs = []
    for f in sorted(Path(vdir).glob("*.char.json"), key=lambda p: (len(p.name.split(".")[0]), p.name)):
        try:
            vs.append((f.name.split(".")[0], json.loads(f.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            continue
    return check(vs, **kw)

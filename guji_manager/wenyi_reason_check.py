"""wenyi-batch gate 的理由核（GM3 12-28，GM4【1679】）：两路原始输出的 why 要像真读过该格上下文写的。

只拦不放，不新增表；why 本来就随事件写进 payload.routes[i].why（confirm_payload），这里只在 gate 读两路输出时核：
- 单格：why 里 「」 内的引文，必须有一段（≥4 字，不足 4 字的整句）能在本格上下文（左右各取到的原文，待判字当通配）里找到；
  没有引文、或所有引文都对不上，该格不放（hold=理由核）。
- 整批：同一句 why 在一批里占比过高、或 why 去重后太少（模板批量生成的特征），整批停下。
"""
from __future__ import annotations

import collections
import re

_PUNCT = re.compile(r"[\s，。、；：！？「」『』（）()【】…·,.;:!?\"'—-]")
_QUOTE = re.compile(r"「([^」]+)」")
#: 刻本常见互用的写法，核引文时按同字看（輙輒、爲為、衆眾 …），免得把真引文误当对不上
_NORM = str.maketrans({"輙": "輒", "爲": "為", "衆": "眾", "於": "于", "㑹": "會", "會": "會", "乆": "久", "虚": "虛", "嵗": "歲", "廼": "乃", "皆": "皆"})
MIN_RUN = 4
DUP_FRAC = 0.2       # 同一句 why 占一批多少以上算雷同
DUP_MIN = 5          # 且至少出现这么多次
DISTINCT_MIN = 0.5   # 去重后的 why 数占比低于此（n≥10）也停


def _norm(s: str) -> str:
    return _PUNCT.sub("", s or "").translate(_NORM)


def _qnorm(q: str) -> str:
    """引文归一：引文里的「【？】」「？」（待判字位置）留成占位 ◇，核时当通配。"""
    return _norm(re.sub(r"【？】|？", "◇", q or "").replace("◇", "\u0001")).replace("\u0001", "◇")


def quote_problem(why: str, left: str, right: str, cand: str = "", ai: str = "") -> str | None:
    """该路 why 的引文能否在本格上下文里找到。返回问题描述；没问题返回 None。"""
    qs = [_qnorm(q) for q in _QUOTE.findall(why or "")]
    qs = [q for q in qs if q]
    if not qs:
        return "理由里没有「」引文，核不了是否读过本格上下文"
    wild = set(cand or "") | ({ai} if ai else set()) | {"◇"}
    ctx = _norm(left) + "◇" + _norm(right)
    for q in qs:
        n = min(MIN_RUN, len(q))
        for i in range(len(q) - n + 1):
            seg = q[i:i + n]
            if all(ch in wild for ch in seg):      # 全是待判候选字的片段（如只引「已」）不算对得上
                continue
            pat = "".join("." if ch in wild else re.escape(ch) for ch in seg)
            if re.search(pat, ctx):
                return None
    return "理由里的引文（" + "、".join(qs[:2]) + "）在本格上下文里找不到"


def batch_problem(whys: list[str]) -> str | None:
    """整批 why 雷同度。返回非空＝整批停。"""
    ws = [(w or "").strip() for w in whys]
    n = len(ws)
    if n < 10:
        return None
    top, cnt = collections.Counter(ws).most_common(1)[0]
    if cnt >= DUP_MIN and cnt / n >= DUP_FRAC:
        return f"同一句理由出现 {cnt}/{n} 次（「{top[:20]}」）：像模板批量生成，不是逐格读上下文判的"
    if len(set(ws)) / n < DISTINCT_MIN:
        return f"{n} 条理由去重后只有 {len(set(ws))} 条：像模板批量生成"
    return None


SKEL_FRAC = 0.5      # 引文和候选字挖掉后，同一句式占一批多少以上整批停（真批最高 24%：注文格的固定说法）
SKEL_MIN = 8


def skeleton(why: str, cand: str = "", ai: str = "") -> str:
    """理由挖空：引文换成〈引〉、去掉候选字，只剩句式。脚本把前后文片段插进固定句式时，挖空后一模一样。"""
    w = _QUOTE.sub("〈引〉", why or "")
    for ch in set(cand or "") | ({ai} if ai else set()):
        w = w.replace(ch, "")
    return re.sub(r"\s+", "", w)


def skeleton_problem(skels: list[str]) -> str | None:
    n = len(skels)
    if n < SKEL_MIN:
        return None
    top, cnt = collections.Counter(skels).most_common(1)[0]
    if cnt >= SKEL_MIN and cnt / n >= SKEL_FRAC:
        return f"挖掉引文和候选字后，同一句式「{top[:24]}」占 {cnt}/{n}：像把上下文片段插进固定句式的模板批"
    return None


def sides_problem(why: str, left: str, right: str, cand: str = "", ai: str = "") -> str | None:
    """左右两边都有上下文（各≥4 字）时，引文要左右都碰到（一条引文跨过待判字也算两边）。"""
    L, R = _norm(left), _norm(right)
    if len(L) < 4 or len(R) < 4:
        return None
    wild = set(cand or "") | ({ai} if ai else set()) | {"◇"}
    ctx = L + "◇" + R
    gap = len(L)
    hit_l = hit_r = False
    for q in (_qnorm(x) for x in _QUOTE.findall(why or "")):
        n = min(MIN_RUN, len(q))
        for i in range(len(q) - n + 1):
            seg = q[i:i + n]
            if all(ch in wild for ch in seg):
                continue
            pat = "".join("." if ch in wild else re.escape(ch) for ch in seg)
            for m in re.finditer("(?=(" + pat + "))", ctx):
                a, b = m.start(), m.start() + n
                hit_l = hit_l or a < gap
                hit_r = hit_r or b > gap + 1
    if hit_l and hit_r:
        return None
    return "理由只引了" + ("左" if hit_l else "右" if hit_r else "（找不到）") + "边上下文，另一边没引"


SAMPLE_ALL = 10      # 一批 ≤10 格全看
SAMPLE_N = 40        # 更多的随机抽 40 格（种子＝批目录名，可复核）
REVIEW_FILE = "sample_review.tsv"


def write_sample(d, rows: list[dict], seed: str) -> str:
    """gate 完固定出抽样表 sample.tsv（上下文＋两路理由），抽查人逐格看完在 sample_review.tsv 填「结论」（通过／问题），finish --apply 要求它在。"""
    import random
    from pathlib import Path
    ids = list(range(len(rows)))
    if len(ids) > SAMPLE_ALL:
        ids = sorted(random.Random(seed).sample(ids, min(SAMPLE_N, len(ids))))
    out = ["格号\tAI字\t上文\t下文\tA路理由\tB路理由\t结论（通过/问题）\t备注"]
    for i in ids:
        r = rows[i]
        cx = r.get("ctx_full") or {}
        out.append("\t".join([r["cell"], r["ai"], (cx.get("L") or "")[-12:], (cx.get("R") or "")[:12],
                             (r["a"].get("why") or "").replace("\t", " "), (r["b"].get("why") or "").replace("\t", " "), "", ""]))
    (Path(d) / "sample.tsv").write_text("\n".join(out) + "\n", encoding="utf-8")
    return f"抽样 {len(ids)}／{len(rows)} 格 → {d}/sample.tsv；逐格看完把结论填进 {d}/{REVIEW_FILE}（同表格式，结论列必填），finish --apply 才放行"


def review_problem(d) -> str | None:
    """finish --apply 前：有 sample.tsv 的批目录必须有抽查表且每格结论已填、没有「问题」。老目录（无 sample.tsv）不管。"""
    from pathlib import Path
    d = Path(d)
    if not (d / "sample.tsv").exists():
        return None
    f = d / REVIEW_FILE
    if not f.exists():
        return f"抽查没做：{d}/sample.tsv 逐格看完，填好 {REVIEW_FILE}（同表格式，结论列写通过／问题）"
    lines = [x.split("\t") for x in f.read_text(encoding="utf-8").splitlines()[1:] if x.strip()]
    want = len((d / "sample.tsv").read_text(encoding="utf-8").splitlines()) - 1
    if len(lines) < want:
        return f"抽查表只有 {len(lines)} 格，应抽 {want} 格"
    undone = [x[0] for x in lines if len(x) < 7 or x[6].strip() not in ("通过", "问题")]
    if undone:
        return f"抽查表有 {len(undone)} 格结论没填（通过／问题）：{'、'.join(undone[:5])}"
    bad = [x[0] for x in lines if x[6].strip() == "问题"]
    if bad:
        return f"抽查发现问题格 {len(bad)} 个（{'、'.join(bad[:5])}）：先处理，改成「通过」再 apply"
    return None

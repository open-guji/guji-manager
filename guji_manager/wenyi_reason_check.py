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


SKEL_FRAC = 0.3      # 引文和候选字挖掉后，同一句式占一批多少以上整批停（真批最高 24%：注文格的固定说法）
SKEL_DISTINCT_MIN = 0.2   # n≥20 时挖空后不同句式占比低于此也停（句式轮换：三种句式各占 1/3；真批最低 61%）
SKEL_DISTINCT_N = 20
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
    if n >= SKEL_DISTINCT_N and len(set(skels)) / n < SKEL_DISTINCT_MIN:
        return f"挖掉引文和候选字后 {n} 条理由只有 {len(set(skels))} 种句式（句式轮换）：像模板批"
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


SAMPLE_N = 40        # 过闸格 ≤40 全看，更多的随机抽 40 格（种子＝批目录名，可复核）
REVIEW_FILE = "sample_review.tsv"
_HEAD = ["格号", "AI字", "上文", "下文", "A路理由", "B路理由", "结论（通过/问题）", "备注", "抽查人"]


def _sha(path) -> str:
    import hashlib
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def write_sample(d, rows: list[dict], seed: str, writer: str = "") -> str:
    """gate 完固定出抽样表 sample.tsv，并把它的 sha、写批人记进 rows（每行 sample_sha／sample_by，随 gate.json 落盘）。
    抽查人（不能是写批人）逐格看上下文和两路理由，在 sample_review.tsv 填「结论」和「抽查人」；finish --apply 核。"""
    import random
    from pathlib import Path
    ids = [i for i, r in enumerate(rows) if r.get("same")] or list(range(len(rows)))      # 抽过闸（要放行）的格；没有过闸格就抽全部
    if len(ids) > SAMPLE_N:
        ids = sorted(random.Random(seed).sample(ids, SAMPLE_N))
    out = ["\t".join(_HEAD)]
    for i in ids:
        r = rows[i]
        cx = r.get("ctx_full") or {}
        out.append("\t".join([r["cell"], r["ai"], (cx.get("L") or "")[-12:], (cx.get("R") or "")[:12],
                             (r["a"].get("why") or "").replace("\t", " "), (r["b"].get("why") or "").replace("\t", " "), "", "", ""]))
    sp = Path(d) / "sample.tsv"
    sp.write_text("\n".join(out) + "\n", encoding="utf-8")
    sh = _sha(sp)
    for r in rows:
        r["sample_sha"] = sh
        r["sample_by"] = writer
    return f"抽样 {len(ids)}／{len(rows)} 格 → {d}/sample.tsv；请不是写批人（{writer or '?'}）的人逐格看完，把结论（通过/问题）和抽查人填进 {d}/{REVIEW_FILE}（同表格式），finish --apply 才放行"


def review_problem(d) -> str | None:
    """finish --apply 前核抽查：gate.json 记着 sample.tsv 的 sha（没有＝老目录，拒，要重跑 gate）；sample.tsv 在且 sha 对得上；
    抽查表格号逐个对上 sample.tsv；每格结论已填、无「问题」；抽查人必填且不是写批人。"""
    import json
    from pathlib import Path
    d = Path(d)
    gj = d / "gate.json"
    try:
        rows = json.loads(gj.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return f"{gj} 读不到：先跑 gate"
    sha = (rows[0].get("sample_sha") if rows and isinstance(rows[0], dict) else None)
    if not sha:
        return "gate.json 没有 sample_sha（老目录或旧版 gate 跑的）：用新版重跑 gate 出抽样表"
    sp = d / "sample.tsv"
    if not sp.exists():
        return f"{sp} 不见了：重跑 gate 重出抽样表（不能删表绕过抽查）"
    if _sha(sp) != sha:
        return "sample.tsv 和 gate 当时记的 sha 对不上（被改过或 gate 之后换了批）：重跑 gate"
    f = d / REVIEW_FILE
    if not f.exists():
        return f"抽查没做：{sp} 逐格看完，填好 {REVIEW_FILE}（同表格式，结论列写通过／问题，最后一列写抽查人）"
    want = [x.split("\t")[0] for x in sp.read_text(encoding="utf-8").splitlines()[1:] if x.strip()]
    got = [x.split("\t") for x in f.read_text(encoding="utf-8").splitlines()[1:] if x.strip()]
    if [g[0] for g in got] != want:
        return f"抽查表的格号和 sample.tsv 对不上（应 {len(want)} 格逐个对应，实有 {len(got)} 格）"
    undone = [g[0] for g in got if len(g) < 7 or g[6].strip() not in ("通过", "问题")]
    if undone:
        return f"抽查表有 {len(undone)} 格结论没填（通过／问题）：{'、'.join(undone[:5])}"
    who = {(g[8].strip() if len(g) > 8 else "") for g in got}
    if "" in who:
        return "抽查表有格没写抽查人（最后一列）"
    writer = (rows[0].get("sample_by") or "").strip()
    if writer and writer in who:
        return f"抽查人不能是写批的会话（{writer}）：换人看"
    bad = [g[0] for g in got if g[6].strip() == "问题"]
    if bad:
        return f"抽查发现问题格 {len(bad)} 个（{'、'.join(bad[:5])}）：先处理，改成「通过」再 apply"
    return None


def fanqie_problem(right: str) -> str | None:
    """待判字右边紧挨着「反／切」（≤3 字内）＝多半是音注反切里的字（「通？出反」）：混用字在反切里读不出，两路理由当正文解释靠不住，留待审（GM3 12-28，27:108:6:19）。"""
    if re.match(r"^.{0,3}[反切]", _norm(right)[:4]):
        return "音注反切位置：混用字在反切里读不出，留待审"
    return None


def answer_quote_problem(why: str, left: str, right: str, cand: str, ai: str) -> str | None:
    """理由与答案自相矛盾（12-29 文意补判：4,750 格里两路都高把握却答不同字的 65 格，34 格是一路理由引「占曰」却答「日」）。
    看理由里紧贴待判位置的两字（左邻＋字、字＋右邻）：引了别的候选字、却没引答的字＝答案抄错，不放。"""
    if not ai or len(ai) != 1 or ai not in (cand or ""):
        return None
    qs = _QUOTE.findall(why or "")
    text = _norm("".join(qs) if qs else (why or ""))
    lf = _norm(left)[-1:]
    rt = _norm(right)[:1]
    def hit(ch: str) -> bool:
        ch = _norm(ch)
        return bool((lf and lf + ch in text) or (rt and ch + rt in text))
    others = [o for o in dict.fromkeys(cand) if o != ai and _norm(o) != _norm(ai)]
    bad = [o for o in others if hit(o)]
    if bad and not hit(ai):
        return f"理由引的是「{bad[0]}」，答的却是「{ai}」"
    return None

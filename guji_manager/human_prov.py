"""level=human 行的出处分类（线索，不是核过的结论）：tools/dianjiao/human_provenance.py 与 feedback/majority_gold 共用。

``gold_excluded(row)``：取金标时先排除（协调者 12-27 令）——只对「模型档」提交人（``decision_ai_gap.human_tier``＝模型）的 human 行，
且分类是 A2 文字声称用户批准（无消息号）、M 机械迁移回填、P 页面点选（点选人缺）、U 查不到出处、B 里别的匿名号；
真人账号、有消息号（A1）、用户本人网站号、整簇点选（C，本来就不当金标）不在这里处理。**不改库里的 level**，只管取金标。
"""
from __future__ import annotations

import json
import re

CMSG = re.compile(r"cmsg_[A-Za-z0-9]{6,}")
CLUSTER = re.compile(r"整簇|cluster")
MECH = re.compile(r"mojibake|乱码|回填|backfill|重绑|rebind|legacy-handedits|存量手改|迁移|migrat|revvoid")
USER_OK = re.compile(r"(sheldon|Sheldon|用户).{0,40}(确认|定|裁|看图|推|批|同意|点头|拍板)|(确认|定|裁|看图).{0,12}(sheldon|Sheldon|用户)")


def _extra(r):
    ex = r.get("extra")
    if isinstance(ex, str):
        try:
            ex = json.loads(ex or "{}")
        except ValueError:
            ex = {}
    return ex if isinstance(ex, dict) else {}


def blob(r) -> str:
    ex = _extra(r)
    parts = [r.get("note"), r.get("batch"), r.get("source"), r.get("submitted_by"), ex.get("source"), ex.get("reason"), ex.get("via"),
             ex.get("request_id"), ex.get("chat")]
    return " ".join(str(x) for x in parts if x)


def classify(r) -> str:
    ex, b = _extra(r), blob(r)
    if CMSG.search(b):
        return "A1 有消息号"
    if ex.get("voters") is not None or str(ex.get("request_id") or "").startswith("cellvotes-") or r.get("source") == "web_vote":
        return "B 网站票写成人裁"
    if CLUSTER.search(b) or ex.get("not_gold"):
        return "C 整簇点选"
    if MECH.search(b):
        return "M 机械迁移回填"
    if ex.get("via") == "newchar_review" or "新字确认页" in b:
        return "P 页面点选（点选人缺）"
    if USER_OK.search(b):
        return "A2 文字声称用户批准（无消息号，待核）"
    return "U 查不到出处"


def b_sub(r) -> str:
    v = _extra(r).get("voters") or {}
    by = str(r.get("submitted_by") or "")
    if by.startswith("anon:sheldon") or "sheldon" in by.lower():
        return "用户本人号"
    return "含会员票" if (v.get("member") or 0) > 0 else "别的匿名号"


EXCLUDE_PREFIX = ("A2", "M", "P", "U")
#: cv ``U_BIND_ANON_ALLOW``（CV0 12-02）：按 u 钉的 anon 白名单，与 majority_gold.source_class 同口径算用户本人；``human_tier`` 把它们记成「模型」，这里要认回来
from .decision_ai_gap import ANON_ALLOW  # noqa: E402,F401  定义在 decision_ai_gap（拆 decision_ai_gap ↔ human_prov 环）


#: 提交人是各线会话／脚本自己的名字（不是用户点的）：human_tier 记成「不明」会漏（殿本 ZM-AI文意 49 格、ZM 自判 32 格、A32/A33 手改 6 格，ZM 12-27 核出）。
#: 只列已核实是线自己判／改的名字；「ZM/user-…」「用户按簇选页(ZM代写)」「CV0/variant-clicks…」等声称转写用户点选的不在内，另表待各线核。
LINE_BY = ("ZM-AI文意", "ZM", "A32", "A33", "SJ", "QTW", "Claude")


def model_tier(row: dict) -> bool:
    """提交人是模型档（model、claude-*、anon:<线名>…、LINE_BY 里的线自己名字）且不在用户本人 anon 白名单里。"""
    from .decision_ai_gap import human_tier
    if str(row.get("submitted_by") or "") in ANON_ALLOW:
        return False
    if str(row.get("submitted_by") or "") in LINE_BY:
        return human_tier({**row, "extra": _extra(row)}) != "本人"   # 线名转写、但来源是用户本人号的票（extra.source）算本人
    return human_tier({**row, "extra": _extra(row)}) == "模型"


#: 整批确认、依据待证（GM2 12-27 11:18）：不算本人逐格点选，不进金标；批名前缀匹配，不分提交人（含 anon:sheldon 白名单号）。
WHOLE_BATCH = ("H-ZM-artifact-fgh-1225",)


def whole_batch(row: dict) -> bool:
    return any(str(row.get("batch") or "").startswith(b) for b in WHOLE_BATCH)


def _nonclick() -> dict:
    """config/gold_nonclick.tsv（ZM 12-27 逐格核出）：提交人名写「转写用户点选」、但只有整批同意／整簇点选／查不到点选记录的格 → {(ws, 册, u, 提交人): 原因}。"""
    global _NC
    if _NC is None:
        _NC = {}
        try:
            from pathlib import Path
            for ln in (Path(__file__).parent / "config" / "gold_nonclick.tsv").read_text(encoding="utf-8").splitlines()[1:]:
                f = ln.split("\t")
                if len(f) >= 5:
                    _NC[(f[0], f[1], f[2], f[3])] = f[4]
        except OSError:
            pass
    return _NC


_NC = None


def gold_excluded(row: dict) -> str | None:
    """→ 排除原因（分类名）；不排除返回 None。row 要有 submitted_by、batch、note、source、extra；有 ws、book、u 时还按 gold_nonclick 表排除「非逐格点选」。"""
    if row.get("level") not in (None, "human"):
        return None
    if whole_batch(row):
        return "W 整批确认依据待证"
    if row.get("ws") and row.get("u") is not None:
        why = _nonclick().get((str(row["ws"]), str(row.get("book") or "").lstrip("0"), str(row["u"]), str(row.get("submitted_by") or "")))
        if why:
            return "N 非逐格点选·" + why
    rr = {**row, "extra": _extra(row)}
    if not model_tier(rr):
        return None
    c = classify(rr)
    if c.startswith("B"):
        return c + "·" + b_sub(rr) if b_sub(rr) == "别的匿名号" else None
    return c if c.startswith(EXCLUDE_PREFIX) else None

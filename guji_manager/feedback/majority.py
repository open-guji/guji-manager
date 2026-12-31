"""文意多数票：混用字组（`uncertain=llm_majority`，现只有己已巳 jys）中低置信格的「文意多数」档写入器。

口径：ai-team `domain/GM/Book/混用字组规则-草案v3-2026-12-04.md` 第 10 节（用户 12-04 批）；字段定义见
`domain/GM/GM4/多数票事件字段定义-2026-12-04.md`。

入档条件（缺一不写，写到 ``skipped`` 里带原因）：
  1. 组在 ``--groups`` 内（缺省 jys）且多数字属于该组；
  2. ≥3 次独立判断、全部同字（逐码位比，不折叠异体）、全部高把握，没有一路说「两读都通」或人名地名；各路至少两个不同模型（12-29 起与 near-wenyi、wenyi-batch 同一条规则）；
  3. 这格没有人裁（`levels.event_level=="human"` 的落定钉，任何时间都不盖）；也不盖已有的 AI 钉（有 AI 钉的格留给 AI 放行线）。

写出的事件：`kind=confirm`、step=char_decide、payload `{v, shape, level:"ai", by, channel:"llm", u, release:"majority",
admit_ok:false, low_conf:true, group, votes, note}`，不写 source。**默认只干跑**；``--apply`` 才写
`<feedback>/events/<批>.jsonl`，推库另走 `guji db sync --only`（本模块不推）。

输入 JSONL，一格一行：`{"book":"28","cell":"28:5:7:6","u":123,"group":"jys","trials":[{"char":"己","conf":"high","both":0,"isname":0,"model":"claude-opus-5-6"},…]}`
（`book` 缺省取 ``--book``；`cell` 是 `册:页:列:格`；`trials` 是各次独立判断，空字不算票但占总数；可选 `ctx`＝`{"left":…,"right":…}`，给了就多过前后字搭配硬检查）。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

GROUPS = {"jys": "己已巳", "ry": "日曰", "zy": "于千子干", "mb": "木本", "rr": "人入八"}   # 允许多数票的组（jys：v3 10.1；ry 用户 12-14 PST 批、zy mb rr 12-14 PST 点名按文意区分；别的组要用户另点名）
# 用户 12-14 PST（12-15 UTC）：「剩下的异义组：都交文意」，含侯候、官宫宮、曾會㑹、冠寇各格；按这些组整组授权（组内字 = 候选）
GROUPS.update({
    "sz": "宋未朱",
    "wxs": "戊戌戍",
    "ss": "十士",
    "wyu": "玉王",
    "qin": "俞命會禽舍",
    "liang": "兩雨",
    "yr": "一二",
    "hou": "侯俟候𠉀𠋫",
    "xjz": "仝令住偏全冐冑冶冷前勾卑句可嘗埤壙孰往徧揚曠楊榮水永治滎熟當祇祗窿章翦胄草釆采阿隆齊齋",
    "yz": "予子",
    "sb": "十卜",
    "men": "問聞門閉開閎閏閑閒間閔閣閨閩閭閱閶閻闇闈闌闕闚關闞闡闢",
    "wj": "問間",
    "feng": "逄逢",
    "fc": "傅傳",
    "ly": "論諭",
    "chuo": "巡迎近迥迫述追退逆逋通造連進逸逾遁遇運遍過道違遜遞遠遣適遭遵遷選遺遼邁還邇邊",
    "kgc": "㓂冠冦宼寇",
    "guang": "宸實廣賓賔",
    "yt": "圓圖",
    "wu": "嗚鳴",
    "guan": "官宫宮",
    "ci": "刺剌",
    "zh": "㑹曾會",
    "em": "而面",
    "yh": "遺還",
    "dt": "大太",
    "tsh": "塡填愼慎",
    "js": "甲申",
    "kou": "固國圍園圓圖圜",
    # 12-15 前漢書组外字对（用户 12-14 PST：235 格异义对交文意，新组十千 尸户 祁邛等同批）
    "p:侍待": "侍待",
    "p:兄貺": "兄貺",
    "p:動勤": "動勤",
    "p:即帥": "即帥",
    "p:含舍": "含舍",
    "p:堂臺": "堂臺",
    "p:實寶": "實寶",
    "p:春舂": "春舂",
    "p:杞杷": "杞杷",
    "p:杞祀": "杞祀",
    "p:果稟": "果稟",
    "p:梁粱": "梁粱",
    "p:當賞": "當賞",
    "p:瞻贍": "瞻贍",
    "p:衣表": "衣表",
    "p:試詰": "試詰",
    "p:晝畫": "晝畫",
    "p:儀義": "儀義",
    "p:爪瓜": "爪瓜",
    "p:公分": "公分",
    "p:睢雎": "睢雎",
    "p:主王": "主王",
    "p:尸戸": "尸戸",
    "p:十千": "十千",
    "p:十干": "十干",
    "p:卽郎": "卽郎",
    "p:今令": "今令",
    "p:觧鮮": "觧鮮",
    "p:天夭": "天夭",
    "p:六大": "六大",
    "p:持特": "持特",
    "p:中申": "中申",
    "p:章韋": "章韋",
    "p:七匕": "七匕",
    "p:即郎": "即郎",
    "p:祁邛": "祁邛",
    "p:几凡": "几凡",
    "xz": "彖象𧰼",
    "p:字宇": "字宇",
    "p:祁邱": "祁邱",
    "zw": "丈文",   # near-wenyi 命令不放（IMAGE_ONLY_PAIRS），待 GM3/CV3 定
    "p:祁邘": "祁邘",
    "p:買賈": "買賈",
    "p:尸户": "尸户",
    "p:其具": "其具",
    "p:祁邦": "祁邦",
    "p:未禾": "未禾",
    "p:且旦": "且旦",
    "p:庚庾": "庚庾",
    "p:卻郤": "卻郤",
    "p:卬祁": "卬祁",
    "p:司同": "司同",
    "p:與輿": "與輿",
    "nf_wuniao": "烏鳥",   # 原键 p:烏鳥，cv 登记表 12-22 并入 nf_wuniao
    "p:斑班": "斑班",
    "p:籍藉": "籍藉",
    "p:書畫": "書畫",
    "p:三二": "三二",   # 用户 12-19 PST 点名（规划线转达，汉书 4 格）
    # 用户 12-20 PST：新增字组不用再问，feng／men／嵗歳等都按形近字处理，自己判是异体还是不同字义再走多数票（汉书01线）
    "p:採棌": "採棌",
    "p:闔闥": "闔闥",
    "p:删剛": "删剛",
    "p:冇有": "冇有",   # 用户 12-19 PST 点名：冇、有作形近字重新整理，按文意（后汉书 22 格三路全判有）
    # 用户 12-19/12-20：新增形近字组不用问，后汉书线自判为不同字义（汉书 36–53 非授权组 45 格，批 R-hs-n3653-near2-1220）
    "p:汨汩": "汨汩",
    "nf_wanjiu": "丸九",   # 原键 p:丸九，cv 登记表 12-22 并入 nf_wanjiu
    "p:晝書": "晝書",
    "p:縛縳": "縛縳",
    "p:摽標": "摽標",
    "p:宄究": "宄究",
    "p:虯蚪": "虯蚪",
    "p:猶獨": "猶獨",
    "p:共其": "共其",
    "p:卑畢": "卑畢",
    "p:艮良": "艮良",
    "p:米采": "米采",
    "p:仕士": "仕士",
    "p:井并": "井并",
    "p:乎平": "乎平",
    "p:卣鹵": "卣鹵",
    "p:寖寢": "寖寢",
    "p:未耒": "未耒",
    "p:未米": "未米",
    "p:穎顥": "穎顥",
    "wm": "未末",
    "mz": "目自",
    "p:復複": "復複",
    "p:帥師": "帥師",
    # 12-16 PST 用户点名（脉经 MJ 4a 组外 9 对，三票一致高置信）
    "ts": "士土",
    "rm": "目日曰",
    "p:閈閉": "閈閉",
    "p:毌母": "毌母",
    "p:汗汙": "汗汙",
    "p:壯牡": "壯牡",
    "p:優擾": "優擾",
    "p:上土": "上土",
    "p:鈎鈞": "鈎鈞",
    # 12-16 Sheldon 码位口径页判「异义」的对（协调者转述：交 3a 文意三路多数票；carve_pairs 除外）
    "p:㐲伏": "㐲伏",
    "p:㨂揀": "㨂揀",
    "p:仰卬": "仰卬",
    "p:侚徇": "侚徇",
    "p:兒皃": "兒皃",
    "p:冈罔": "冈罔",
    "p:凊淸": "凊淸",
    "p:卄廾": "卄廾",
    "p:圮圯": "圮圯",
    "p:宂穴": "宂穴",
    "p:弱溺": "弱溺",
    "p:攢欑": "攢欑",
    "p:明盟": "明盟",
    "p:晬睟": "晬睟",
    "p:樵藮": "樵藮",
    "p:沫沬": "沫沬",
    "p:炎𤆌": "炎𤆌",
    "p:番蕃": "番蕃",
    "p:眈耽": "眈耽",
    "p:瞻聸": "瞻聸",
    "p:窺規": "窺規",
    "p:飭餝": "飭餝",
    "p:騫鶱": "騫鶱",
    # 12-21 后汉书线：三书 3a 扫描里新见的异义字对（各线自判「不同字义」，用户 12-19 22:46 PST 定新增形近字组不用问；异体对隷𨽻、専專、第苐不收）
    "p:曰目": "曰目",
    "p:富當": "富當",
    "p:水氷": "水氷",
    "p:閣閤": "閣閤",
    "p:束東": "束東",
    "p:畏長": "畏長",
    "p:夫失": "夫失",
    "p:全金": "全金",
    "p:交父": "交父",
    "p:穀縠": "穀縠",
    "p:與興": "與興",
    "p:泰秦": "泰秦",
    "p:綱網": "綱網",
    "p:志忘": "志忘",
    "p:奏秦": "奏秦",
    "p:因困": "因困",
    "p:徒徙": "徒徙",
    "p:大犬": "大犬",
    # 12-22 CV4：witness3 补判里已放行格涉及的异义字对（自判「不同字义」，用户 12-19 22:46 PST 定新增形近字组不用问；异体对 専專、并幷、隷𨽻、第苐、禕褘、祫袷、茶荼、箸著、遙遥、晞睎 不收）
    "p:草革": "草革",
    "p:季李": "季李",
    "p:白臼": "白臼",
    "p:埋理": "埋理",
    "p:氷永": "氷永",
    "p:訢訴": "訢訴",
    "p:實貫": "實貫",
    "p:乂人": "乂人",
    "p:卯卵": "卯卵",
    "p:簫蕭": "簫蕭",
    "p:北比": "北比",
    "p:壺壼": "壺壼",
    "p:析柝": "析柝",
    "p:壞壤": "壞壤",
    "p:早旱": "早旱",
    "p:箕萁": "箕萁",
    "p:丙内": "丙内",
    "p:圻坼": "圻坼",
    "p:嬴贏": "嬴贏",
    "p:東柬": "東柬",
    "p:㝢寓": "㝢寓",
    "p:詔諂": "詔諂",
    # 2026-12-29 史記形近字待审诊断补登（guji-near-group-flow §3/§10，已登记异义对授权走 3a 文意）
    "p:毋母": "毋母",
    "p:搏摶": "搏摶",
    "p:獲穫": "獲穫",
    "p:撿檢": "撿檢",
    "p:祛袪": "祛袪",
    "p:戍成": "戍成",
    "p:廬盧": "廬盧",
    "sy": "出山",   # 登记表里 出山 在 sy（出山由）组，没有 p:出山；只授权 出山 这一对（GROUPS_CHARS_DIFF）
    "gm": "各名",   # 登记表里 各名 就是 gm 组（没有 p:各名）
})
# 12-28 形近字线：只在按对分类器里、随 cv v0.12.55 补进登记表的异义字对（用户同意补登；新增异义形近字对不用问，用户 12-19）。
# 同批里古书常互相借用的 9 对不授权：幟識、斤斥、釣鈞、凊清、埸場、獲穫、爪𤓰、祛袪、毋母（文意会往今天的用字上靠，刻的可能是另一字）。
_NEAR_1228 = (
    "不丕 他地 仰抑 住佳 侯俱 傾領 内肉 冰水 凝疑 北此 卑皁 却卽 "
    "合含 合舍 太犬 夲李 夾灰 孝考 宗平 宗澤 家豕 寶竇 忘怠 惲憚 "
    "故敬 曰白 槐魏 此比 汲没 祖阻 素索 翳醫 老考 臺量 著蓍 董釐 "
    "誅銖 逵達 逼遥 那邦 郁都 重雲 㸃黠 亳毫 刊刑 勗最 奠莫 日田 "
    "橐櫜 疊謺 絢綯 誠誡 遒道 井幷 大𤱶 太𤱶 犬𤱶 冘而 窾竅"
)
GROUPS.update({f"p:{c}": c for c in _NEAR_1228.split()})
GROUPS_PENDING_CV = frozenset(f"p:{c}" for c in _NEAR_1228.split())   # 旧 cv（<0.12.55）的登记表没有这些组：那里不会产生这些组的行，授权不起作用
# 授权组与 cv 形近字组登记表（config/near_groups/v2.json）的对齐例外：组号都要在登记表里、type=near、成员相同；对不上的在这里逐条写明理由
# （守卫 tests/test_majority_groups_registry.py，多一条少一条都不过）。异体对文意只能拦不能放，新的异体组不许进这张表来绕过。
GROUPS_VARIANT_OK: dict[str, str] = {}   # 登记表 type=variant 却仍留着授权的组（现无：p:㐲伏、p:㨂揀 在已发版 cv 与 cv dev 现头都记为 near）
GROUPS_CHARS_DIFF = {   # 成员与登记表不同的组 → (登记表成员, 理由)
    "zh": ("曾會", "用户 12-14 点名「曾會㑹」整组交文意；登记表把 㑹會 另立为异体组 p:㑹會，㑹／會 之间由 hold_reason 的异体拦挡"),
    "sy": ("出山由", "12-29 史记 EX 补登只点名 出山 一对；登记表 sy 组是 出山由 三字，由 不授权"),
    "rm": ("日目", "12-16 用户点名脉经组外字对时按「目日曰」三字授权；登记表 日目 与 日曰（ry）分成两组"),
}
GROUPS_NOT_JUDGED = {   # 组内有 NOT_JUDGED_PAIRS 字对的组：授权在、但行里两字同时出现时不凭文意放
    "wm": "未末 按口径先看字组模型，分不清才走文意（GM3 12-22）",
    "ci": "刺剌 按刻形（GM3 12-22）；12-28 起多数票与写入闸同一条规则，两条路都拦",
}
MIN_TRIALS = 3
MIN_FRAC = 1.0        # 12-23 用户 12-22 12:33 PST 口径 + 总管令：票有分歧（含 2:1）退待审，不取多数（CV4：三国志 2:1 的 5 格全错）
BY = "AI文意多数"
STEP = "char_decide"


def decide(trials: list[dict], *, min_trials: int = MIN_TRIALS, min_frac: float = MIN_FRAC):
    """→ (多数字, 票数 dict, 原因)。成了原因为 None；不成字为 None。"""
    n = len(trials or [])
    votes = Counter((t or {}).get("char") or "" for t in (trials or []))
    votes.pop("", None)
    if n < min_trials:
        return None, dict(votes), f"独立判断只有 {n} 次，不足 {min_trials}"
    if not votes:
        return None, {}, "没有任何一次给出字"
    ch, k = votes.most_common(1)[0]
    ties = [c for c, v in votes.items() if v == k]
    if len(ties) > 1:
        return None, dict(votes), "并列第一，无多数"
    if k / n < min_frac - 1e-9:
        return None, dict(votes), f"{k}/{n} 票有分歧（须全部一致），退待审"
    return ch, dict(votes), None


def trials_problem(trials: list[dict]) -> str | None:
    """各路是否都够格（12-29，用户同意统一三条写入口）：全部高把握，没有一路「两读都通」或人名地名。→ 不放的原因；过 → None。"""
    ts = [t or {} for t in (trials or [])]
    if any(t.get("isname") or t.get("name") for t in ts):
        return "有一路判人名地名，退待审"
    if any(t.get("both") for t in ts):
        return "有一路判两读都通，退待审"
    if any(str(t.get("conf") or "").strip().lower() not in ("high", "高", "h") for t in ts):
        return "不是全部高把握，退待审"
    return None


def models_problem(trials: list[dict], default=None) -> str | None:
    """各路模型：至少两个不同模型。没写模型的也不放（写入闸同样会拒，这里先说清原因）。"""
    from ..release_write_guard import _same_model_all
    ms = [str((t or {}).get("model") or default or "").strip().lower() for t in (trials or [])]
    if not all(ms):
        return "有一路没写模型名，不放"
    if _same_model_all(ms):
        return "各路是同一个模型，只算一路文意证据，不放"
    return None


def low_conf_without_evidence(trials, ch, row) -> bool:
    """12-23 总管令：任一票低置信（conf 为 low／低）而放行字既不是整理本字也不是机器首选 → 不可写。"""
    low = any(str((t or {}).get("conf") or "").strip().lower() in ("low", "低", "l") for t in trials)
    if not low:
        return False
    return ch not in {row.get("ref"), row.get("machine")} - {None, ""}


def build_event(row: dict, ch: str, votes: dict, *, batch: str, seq: int, source_rev, ts: str | None = None, by: str = BY,
                release: bool = False, norm=None, page_sha=None, policy: dict | None = None, trials=None, model=None):
    from .._cv import EventTarget, make_event
    u = row["u"]
    book = row["cell"].split(":")[0]       # 12-22：册号一律取格键首段；输入行的 book 曾被写成书 ID（汉书 988g89tszv）或补零（018），按册读会漏
    if str(row.get("book") or "") not in ("", book):
        import sys
        print(f"WARN book 字段「{row.get('book')}」与格键 {row['cell']} 的册「{book}」不符，按格键写", file=sys.stderr)
    if norm is not None:        # 12-22 GM3：写入前按本书码位表落规范字（AI 级；人裁不动；拆判字组豁免），与 cv 收尾同口径
        from ..codepoint_canon import canon_release
        ch = canon_release(ch, norm, level="ai") or ch
    anchor = {"u": u, "v": 1}
    if source_rev is not None:
        anchor["source_rev"] = source_rev
    ps = page_sha(row["cell"]) if page_sha else None       # 本页产物戳（取自本批所用产物根）；没给产物根／取不到不带
    if ps:
        anchor["page_sha"] = ps
    note = (f"wenyi/llm_majority：{row.get('group')} 组，{sum(votes.values())} 票里 {ch} 得 {votes.get(ch, 0)}（{json.dumps(votes, ensure_ascii=False)}），"
            "低置信，不进放行数与金标")
    payload = {"v": "confirm", "shape": ch, "level": "ai", "by": by, "channel": "llm", "u": u,
               "release": "majority", "admit_ok": False, "low_conf": True, "group": row.get("group"),
               "votes": votes, "note": note}
    if release:        # 用户 12-14 PST 令「都放行」：多数票按普通 AI 放行 confirm 写（无 release／admit_ok／low_conf 键），留 basis／votes 可追溯
        payload = {"v": "confirm", "shape": ch, "level": "ai", "by": "AI文意多数放行", "channel": "llm", "u": u,
                   "basis": "wenyi_majority", "group": row.get("group"), "votes": votes,
                   "note": f"wenyi/llm_majority 放行：{row.get('group')} 组，{sum(votes.values())} 票里 {ch} 得 {votes.get(ch, 0)}（{json.dumps(votes, ensure_ascii=False)}），按文意放行"}
    payload.update({k: row[k] for k in ("machine", "ref", "cand", "hold_flag", "carved", "carved_src", "book_id") if row.get(k)})
    _tr = trials if trials is not None else row.get("trials")
    _model = model or row.get("model") or ",".join(dict.fromkeys(str(t["model"]) for t in (_tr or []) if (t or {}).get("model")))
    if release and _tr:           # 12-27：多数票放行事件带齐证据（GM4 复核）：模型、各路字／把握；守卫 wenyi_evidence_problem 核
        payload["routes"] = [{k: t[k] for k in ("char", "conf", "both", "isname", "why", "model", "model_alias") if t.get(k) is not None} for t in ((x or {}) for x in _tr)]
        if len(_tr) >= 3 and all((t or {}).get("char") == ch and (t or {}).get("conf") == "high" for t in _tr) and not trials_problem(_tr):
            payload["basis_class"] = "文意"      # 与写入守卫一致：全部同字、全部高把握
    if release and _model:
        payload["model"] = _model
    from .. import prov as _prov    # 12-27 GM3：依据来源、复核状态、当时候选（prov/1，只加不改；旧事件不补）
    _src = [_prov.src("majority", ch, indep=True, votes=votes)]
    if row.get("ref") == ch:
        _src.append(_prov.src("ref_same", ch, indep=False))      # 整理本同字：只记，不单独当独立依据
    if row.get("machine") == ch:
        _src.append(_prov.src("machine_top", ch, indep=False))
    payload["prov"] = _prov.build_prov(_src, by="model", blind=row.get("blind"), view="text", paths=sum(votes.values()) or None,
                                       cands=[row.get("cand"), row.get("machine"), row.get("ref")], policy=policy)
    c0 = row.get("ctx") or {}
    payload["ctx"] = {"L": c0.get("left") or "", "R": c0.get("right") or ""}        # 判时的前后文：事后可查，闸拒空上下文放行     # 12-22：带上机器首选／整理本／候选，事后回查刻形、异体形不用再猜（GM3 要求评估，加性字段）
    tgt = EventTarget(step=STEP, unit="cell", key=row["cell"], book=book, anchor=anchor)
    return make_event(batch, seq, "confirm", tgt, payload, actor="model", ts=ts)


# 须看图、待用户定的字对：多数票／near-wenyi 都不自动放（GM3 12-22；用户在卡上定核法前保持）。丈文、太大：GM3 说可走多数票、CV3 说要看图；
# 祇祗 専專 偏徧：没有别的拦，只收紧（CV3 那页点完再定）；冇有 不在其中（用户点名按文意）。
from ..near_pairs import NOT_JUDGED_PAIRS, not_judged_reason  # noqa: E402,F401  不判的字对：未末、刺剌（GM3 12-22）；定义在叶子模块，写入闸共用
USER_DIRECT_PAIRS = frozenset(frozenset(x) for x in ("太大", "問間"))   # 12-22 10:57Z 用户在卡上选「全部直接放」：太/大、問/間 AI 按上下文判的字直接放行；也不适用「机器首选＝整理本≠文意字」那道拦。只管这两对
# 12-22 11:50 PST 用户口径（总负责 Agent 转述，CV0 派 CV4）收紧：这两对只在「机器首选＝要放的字」时才放，否则留待审（hold_reason 里的 pair_machine_rule，缺省开）。
# 回放：汉书 16 册 28 格里 16 格机器首选太、AI 判大（整理本无字）会被留审；三国志 17 册 15 格 0 格；脉经 2–5 册 5 格 2 格（機器首選閒、AI 放間）。
_IMAGE_ONLY_BASE = frozenset(frozenset(x) for x in ("候𠉀", "専專", "偏徧"))   # 12-22 用户卡上选「直接放行，事后回放」（太大、問間 另见 USER_DIRECT_PAIRS，12-22 10:57Z 也选直接放）：丈文 且旦 侯𠉀 睢雎 艮良 其具 傅傳 移出；祇祗 按 12-14 组级授权移出；仍暂拦：太大（用户答复前，release_bench 殿本 95/92 错）、問間（殿本 76:13:7:6 错）、候𠉀（登记意图是异体）、専專 偏徧（异体对不收）
# 按刻形走、文意不放的字对（总管 12-27：用户点的是刻形，文意却会放成通行字，与「刻的是什么形状就写什么」相反；wenyi-gold-1227 抽样发现）。
# 㓂寇、𠋫候 是同字异体；宫宮、塡填、象𧰼 字对关系表已是 V。五对都先不走文意放行，拿不准的留待审。逄逢、剌刺 是含义不同的两个字，12-27 先收紧后因依据只有两格拆出，不在这五对里（GM2 12-28）；其中剌刺另由 NOT_JUDGED_PAIRS 拦。
from ..near_pairs import FORM_FIRST_PAIRS  # noqa: E402,F401  叶子模块 near_pairs 持有（定义与注释在那里；majority 与 near_pairs 之间不再互相导入）
IMAGE_ONLY_PAIRS = _IMAGE_ONLY_BASE | FORM_FIRST_PAIRS


def _carved_of(e) -> str | None:
    """事件载荷里记的原刻字（校记）；开关关着的书不认（照旧按刻形拦）。"""
    p = getattr(e, "payload", None) or {}
    c = p.get("carved")
    if not (isinstance(c, str) and len(c) == 1 and c != p.get("shape")):
        return None
    return c if carve_correct_on(p.get("book_id") or p.get("ws")) else None


def final_hold(carve_of, variants, vision_reads=None, book=None, norm=None, ws=None):
    """写入一致闸（``release_write_guard``）用的硬拦复核：→ hold(事件, 放行字, 其他候选, machine, ref)。复用 ``hold_reason`` 与 ``IMAGE_ONLY_PAIRS``，不另写一套。"""
    def hold(e, ch, others, machine, ref):
        t = getattr(e, "target", None)
        cell = getattr(t, "key", "") or ""
        vol = str(getattr(t, "book", "") or cell.split(":")[0])
        if (getattr(e, "payload", None) or {}).get("basis") == "blind2":
            # 两路盲看事件（GM3 12-23）：「须看图」类拦（IMAGE_ONLY_PAIRS、异体字对、太大／問間机器首选规则、机器首选＝整理本）正是盲看要解决的，不再拦；
            # 照查的是：这格已有的看图读法与写入字相反、写入字与另一候选是按刻形记的字对（hold_reason 里的前两道）
            return hold_reason(cell, vol, ch, others, vision_reads or {}, carve_of, frozenset(), pair_machine_rule=False,
                               carved=_carved_of(e))
        if any(frozenset((ch, x)) in IMAGE_ONLY_PAIRS for x in others):
            return "须看图，待用户定（该字对暂不自动放）"
        _ep = getattr(e, "payload", None) or {}
        from ..near_pairs import form_variant_block, same_class_pairs
        _fb = form_variant_block(ch, (ref, _ep.get("ref"), _ep.get("cur")), same_pairs=same_class_pairs(), norm=norm, ws=ws or _ep.get("ws") or _ep.get("book_id"))       # 12-28：整理本／现字只差异体写法也不放（候↔𠋫）；others 不含整理本，所以单独核
        if _fb:
            return "须看图，待用户定：" + _fb
        from ..collect import context_pairs
        return hold_reason(cell, vol, ch, others | {machine, ref}, vision_reads or {}, carve_of, variants, machine=machine, ref=ref, pure=context_pairs(book),
                           carved=_carved_of(e))       # 纯文意混用字组（己已巳等）不适用「机器=整理本≠文意」（全唐文回核 12 格误拦）
    return hold


def ruling_vis_chars(p: dict) -> list[str]:
    """一条旧文意裁定里的看图读法字（`vis`＝{c／reads} 或字，`vis_c`／`vision_c`）。wenyi_2lu 写的第二路是文意，没有 vis 键，不会混进来。"""
    out: list[str] = []
    v = p.get("vis")
    if isinstance(v, dict):
        out += [x.get("c") for x in (v.get("reads") or []) if isinstance(x, dict) and x.get("c")]
        out += [v.get("c") or v.get("char") or ""]
    elif isinstance(v, str):
        out.append(v)
    out += [p.get("vis_c") or "", p.get("vision_c") or ""]
    return [c for c in dict.fromkeys(out) if c]


def existing_vision_reads(vols) -> dict[str, set[str]]:
    """格号 → 这格**已有**的看图读法字（GM3 12-22 护栏）。来源：①旧文意裁定里的看图路（vis-o1／src-1 等，`ruling_hits._rulings_by_cell_all`）；
    ②看图结论 `feedback/vision/`（`vision_check`：判 wrong 取 char，判 ok 取 shown，unsure 不算）。
    不含本流程写的读法（Sonnet 文意盲判不是看图）；人看图的人裁由 `latest_human`（held）挡，这里不管。"""
    from .._cv import RulingStore
    from ..ruling_hits import _rulings_by_cell_all
    from .vision import vision_checks
    out: dict[str, set[str]] = {}
    for cell, p in _rulings_by_cell_all(RulingStore()).items():
        out.setdefault(cell, set()).update(ruling_vis_chars(p))
    for vol in sorted(set(vols)):
        for cell, c in vision_checks(vol).items():
            ch = c.get("char") if c.get("v") == "wrong" else (c.get("shown") if c.get("v") == "ok" else "")
            if ch:
                out.setdefault(cell, set()).add(ch)
    return out


def carve_config_problems(vols, carve_book: str | None = None) -> list[str]:
    """每册的刻形字对配置查得到吗：书层 `book_pairs.load(vol=…)` 找不到文件或读出错，又没有 `GUJI_CARVE_PAIRS`、也没有
    `tools/dianjiao/carve_pairs/<书名>.tsv`（`carve_book` 给书名，全唐文／史記／脉经走这条）→ 返回该册的问题。空表＝都查得到。
    没有配置时刻形守卫会无声放过，所以调用方要大声停下（GM3 12-22）。"""
    import os
    from .. import book_pairs as BP
    from ..collect import WENYI_BOOK_NAMES
    name = (WENYI_BOOK_NAMES.get(carve_book or "") or carve_book) if carve_book else None
    tsv = Path(__file__).resolve().parents[2] / "tools" / "dianjiao" / "carve_pairs" / f"{name}.tsv" if name else None
    has_alt = bool(os.environ.get("GUJI_CARVE_PAIRS")) or bool(tsv and tsv.is_file())
    out = []
    for v in sorted(set(vols)):
        bl = BP.load(vol=v)
        if has_alt:
            continue
        if not bl.found:
            out.append(f"{v}：找不到书层配置（book_defaults.yaml／册 yaml），也没有刻形字对 TSV")
        elif bl.errors:
            out.append(f"{v}：书层配置读出错 {bl.errors[:2]}")
    return out


def carve_empty_notes(vols, carve_book: str | None = None) -> list[str]:
    """书层配置在但刻形字对表是空的册（没登记≠没有这类字对，刻形拦对它不生效；GM3 12-22）：返回要打印的提示行。"""
    import os
    from .. import book_pairs as BP
    if os.environ.get("GUJI_CARVE_PAIRS"):
        return []
    from ..collect import carve_pairs_env
    return [f"提示：{v} 册书层刻形字对表是空的（没登记不等于没有，细笔画对靠 IMAGE_ONLY_PAIRS 兜），刻形拦对这册不生效"
            for v in sorted(set(vols)) if BP.load(vol=v).found and not carve_pairs_env(book=carve_book, vol=v)]


from ..near_pairs import registry_variant_pairs  # noqa: E402,F401  叶子模块搬出（原定义在此，旧路径照旧可用）


def carve_correct_on(book_id: str | None) -> bool:
    """异义字对按文意改正、原刻字记校记（用户 12-29 01:58 PST）：书性质行为 ``wenyi.correct_carve``，缺省开；读不到表按关（照旧按刻形拦，偏严）。"""
    try:
        from ..book_policy import behavior
        return bool(behavior(book_id).get("wenyi.correct_carve"))
    except Exception:  # noqa: BLE001
        return False


def carved_char(cell: str, vol: str, ch: str, others, reads: dict, carve_of, variants=frozenset(), *,
                machine: str | None = None, lib1: str | None = None) -> tuple[str, str] | None:
    """文意字 ``ch`` 与刻本字形不同、且是异义字对时 → (原刻字, 来源)；否则 None。
    原刻字只认两种来路：这格已有的看图读法（人裁／盲看，唯一一个与 ch 不同的读法）；或 ch 的刻形伙伴恰是机器首选／库首位。
    异体字对（``variants``）不算：同一个字的两种写法照刻形录，不出校记。"""
    diff = sorted(x for x in (reads.get(cell) or ()) if x and x != ch)
    if diff:
        if len(diff) == 1 and frozenset((ch, diff[0])) not in variants:
            return diff[0], "看图读法"
        return None
    hit = carve_of(vol).get(ch, set()) & {x for x in others if x and x != ch}
    for k, src in ((machine, "机器首选"), (lib1, "库首位")):
        if k and k in hit and frozenset((ch, k)) not in variants:
            return k, src
    return None


def hold_reason(cell: str, vol: str, ch: str, others, reads: dict, carve_of, variants=frozenset(), *,
                machine: str | None = None, ref: str | None = None, pure: dict | None = None,
                pair_machine_rule: bool = True, carved: str | None = None) -> str | None:
    """放之前的两道拦（GM3 12-22）：①这格已有看图读法与 `ch` 不同；②`ch` 与该格另一候选／机器首选／整理本字是按刻形记的字对。
    返回不放的原因，没有返回 None。`others`＝除 `ch` 外这格的候选字集合；`reads` 见 `existing_vision_reads`；`carve_of(vol)`→{字: 伙伴集合}。"""
    # ``carved``＝已记作原刻字（校记）的字（用户 12-29：异义字对按文意改正、原刻字另记）：①② 只放过恰好是它的那一个，其余照拦
    diff = sorted(x for x in (reads.get(cell) or ()) if x and x != ch)
    if diff and not (carved and diff == [carved]):
        return f"已有看图读法「{'、'.join(diff)}」与文意字「{ch}」相反"
    hit = sorted(carve_of(vol).get(ch, set()) & {x for x in others if x and x != ch})
    if hit and not (carved and hit == [carved]):
        return f"「{ch}」与「{'、'.join(hit)}」是按刻形记的字对"
    # 异体形不同（GM3 12-22，康熙字典 04:50:2:6a、04:122:6:14b：库首位和图上是戸，文意判在 尸户 对里选了户）：要放的字与库首位／机器首选／整理本字互为异体
    # （登记表 variant 组）而字形不同 → 不放。放行字与库首位同一字形才放。
    # 候选很长（卡片 cands／alt 是库里排序的几十个字，MJ 12-22：脉经 3:35:6:15 刺 机器首选剌、整理本刺，却被排在第 4 的「㓨」判成异体）时，
    # 争点只有机器首选和整理本：异体拦只比这两个；候选短（≤3 个其他字，即形近字组本身）才把候选一并算进去。
    vset = {x for x in (machine, ref) if x} if len(others) > 3 and (machine or ref) else others
    vh = sorted(x for x in vset if x and x != ch and frozenset((ch, x)) in variants)
    if vh:
        return f"「{ch}」与「{'、'.join(vh)}」互为异体、字形不同，须看图"
    # 太/大、問/間（USER_DIRECT_PAIRS）：12-22 11:50 PST 口径，机器首选等于要放的字才放，否则（含机器首选为空）留待审。
    # 调用方给不出机器首选（recheck 只有合并后的候选集）时传 pair_machine_rule=False 不核这条。
    if pair_machine_rule and any(ch in p for p in USER_DIRECT_PAIRS) and (machine or "") != ch:
        return f"太/大、問/間：机器首选{'「' + machine + '」' if machine else '为空'}不是放行字「{ch}」，留待审（12-22 口径：机器首选等于放行字才放）"
    # 机器首选与整理本一致、文意却读成另一字（GM3 12-22，release_bench：殿本 95:74:2:5、92:48:9:6 大太，二者都是太、文意读大，用户点选太）：
    # 文意与刻形几乎总一致，二者一致而文意不同是最可疑的信号 → 留人看图。纯文意混用字组（己已巳等，``pure``＝context_pairs）不适用。
    if machine and ref and machine == ref and ch != machine and ch not in (pure or {}).get(machine, ()) and frozenset((ch, machine)) not in USER_DIRECT_PAIRS:
        return f"机器首选与整理本一致（都是「{machine}」），文意读成「{ch}」，须看图"
    return None


def plan(rows: list[dict], held: dict, *, groups: dict[str, str] | None = None, book: str | None = None,
         min_trials: int = MIN_TRIALS, min_frac: float = MIN_FRAC, vision_reads: dict | None = None, carve_of=None,
         carve_book: str | None = None, strict: bool = True):
    """→ (可写 [(row, 字, votes)], 跳过 [(row, 原因)])。

    ``held``：key（册:页:列:格，已按 u 取现格号）→ 这格现有的落定钉事件（`web_votes.latest_human` 的结果，人裁＋AI 钉）。
    ``vision_reads``／``carve_of``：已有看图读法、刻形字对表，不给就现读（`existing_vision_reads`、`collect.carve_pairs_env(book=carve_book, vol=…)`）。
    ``strict``：按放行写时恒开——各路须全部高把握、没有两读都通／人名地名；只有写旧低置信档（--low-conf，不算放行）才关。
    行里带 ``cand``／``machine``／``ref`` 才能核刻形字对；都没有而该字有刻形伙伴时，核不了就不放（skipped 写明降级）。"""
    from .levels import event_level
    groups = GROUPS if groups is None else groups
    ok, skipped = [], []
    seen: set = set()
    if vision_reads is None:
        vision_reads = existing_vision_reads({str(r.get("book") or book) for r in rows if r.get("book") or book})
    variants = registry_variant_pairs()
    if carve_of is None:
        from ..collect import carve_pairs_env
        _cc: dict = {}
        carve_of = lambda v: _cc.setdefault(v, carve_pairs_env(book=carve_book, vol=v))
    for r in rows:
        r = {**r, "book": r.get("book") or book}
        if not r.get("cell") or not isinstance(r.get("u"), int) or isinstance(r.get("u"), bool) or not r["book"]:
            skipped.append((r, "缺 book/cell/u"))
            continue
        ident = (r["book"], r["u"])
        if ident in seen:
            skipped.append((r, "同一格重复"))
            continue
        seen.add(ident)
        if "ctx" in r:       # 带了上下文的行：空／太少不投票不放（QTW 12-22，夹注格按格号取空上下文）；没带 ctx 键的旧行不在此拦（写入闸另核）
            from ..ctx_window import MIN_CTX
            _c = r.get("ctx") or {}
            if sum(1 for ch in (str(_c.get("left") or "") + str(_c.get("right") or "")) if ch not in "□〓▣") < MIN_CTX:
                skipped.append((r, f"上下文为空或太少（<{MIN_CTX} 字），不放，退回待审"))
                continue
        if r.get("hold_flag"):
            skipped.append((r, f"带 {r['hold_flag']} 标记（异体平票／铁形近对），按口径不凭上下文放"))
            continue
        g = r.get("group")
        if g not in groups:
            skipped.append((r, f"组 {g!r} 不在多数票授权组内"))
            continue
        e = held.get(r["cell"])
        if e is not None:
            skipped.append((r, "已有人裁，不盖" if event_level(e) == "human" else "已有 AI 钉，不盖"))
            continue
        ch, votes, why = decide(r.get("trials") or [], min_trials=min_trials, min_frac=min_frac)
        if not why and strict:
            why = trials_problem(r.get("trials") or [])
        if not why and low_conf_without_evidence(r.get("trials") or [], ch, r):
            why = "有低置信票且没有第二证据（整理本字／机器首选），退待审"
        if why:
            skipped.append((r, why))
        elif ch not in groups[g]:
            skipped.append((r, f"多数字 {ch} 不在 {g} 组（{groups[g]}）内"))
        else:
            cand = r.get("cand") or ""
            if len(cand) > 3 and (r.get("machine") or r.get("ref")):
                cand = ""          # cand 长度>3＝整组并集（旧 prep 的写法，祇祗放揚就是这么来的）：有本格字对就只认 machine／ref（GM3 12-22）
            others = set(cand) | {r.get("machine"), r.get("ref")}
            # 写串防线（QTW／GM3 12-22：057 判末写榮、093:22:1:1 祇祗放揚）：「放行字在组内」不等于「属本格候选」。
            # 所有字组：行里有 cand／machine／ref 时，放行字须在三者合集里（cand 必须是本格自己的候选，不是整组）；
            # 都没有时：组字数>6 一律不放；≤6 退回「在组内」（上面已核）。
            fields = others - {None, ""}
            if fields and ch not in fields:
                skipped.append((r, "放行字不在本格候选内"))
                continue
            # 12-24 候选／对位闸（CV3／CV4，只拦不放；行里没带 ref／cand／nbr 的旧行不受影响）：参校字不在候选里且放行字≠参校；放行字等于邻格整理本字
            from .. import cand_gate
            why = cand_gate.check_cell(value=ch, ref=r.get("ref"), lib1=r.get("lib1") or r.get("machine"), cand=r.get("cand") or "", nbr=r.get("nbr"),
                                       ref_src=r.get("ref_src"), policy="ref" in r, book_id=r.get("book_id"))
            if why:
                skipped.append((r, why))
                continue
            why = not_judged_reason(ch, r.get("machine"), r.get("ref"), cand, r.get("pending_reason"))
            if why:
                skipped.append((r, why))
                continue
            if any(frozenset((ch, x)) in IMAGE_ONLY_PAIRS for x in fields - {ch}) or (not fields and any(ch in p and p <= set(groups[g]) for p in IMAGE_ONLY_PAIRS)):
                skipped.append((r, "须看图，待用户定（该字对暂不自动放）"))
                continue
            if not fields and len(groups[g]) > 6:
                skipped.append((r, "缺 cand／machine／ref，大组（字数>6）不放（防写串）"))
                continue
            if not any(others - {None, ""}) and (carve_of(r["book"]).get(ch) or any(ch in p and len(p) == 2 for p in variants)):
                skipped.append((r, "行里缺 cand／machine／ref，刻形字对／异体形核不了（只核了看图读法），不放"))
                continue
            from ..collect import context_pairs
            _cv = (carved_char(r["cell"], r["book"], ch, others, vision_reads, carve_of, variants, machine=r.get("machine"), lib1=r.get("lib1"))
                   if carve_correct_on(r.get("book_id")) else None)
            if _cv:
                r["carved"], r["carved_src"] = _cv          # 异义字对按文意改正、原刻字记校记（用户 12-29）
            why = hold_reason(r["cell"], r["book"], ch, others, vision_reads, carve_of, variants,
                              machine=r.get("machine"), ref=r.get("ref"), pure=context_pairs(carve_book or r["book"]),
                              carved=_cv[0] if _cv else None)
            if why:
                skipped.append((r, why))
                continue
            from ..collect import release_gate
            ctx = r.get("ctx") or {}      # 行里带前后文（left／right）就过 release_gate 的 M 档（含搭配硬检查）
            why = release_gate(ch, "", "", {"release": "majority", "group": g, "votes": votes, "n_trials": len(r.get("trials") or []),
                                            "ctx": {"left": ctx.get("left", ""), "right": ctx.get("right", "")} if ctx else None}, {})
            if why:
                skipped.append((r, why))
            else:
                ok.append((r, ch, votes))
    return ok, skipped


#: 这些原因不是判字结果，不写「没放行」备注
_NO_NOTE = ("已有人裁", "已有 AI 钉", "同一格重复", "缺 book")


def unreleased_note_rows(skipped: list[tuple[dict, str]]) -> dict[str, list[dict]]:
    """没放行的格 → {册: write_notes 的行}（12-29：以前多数票只记放行，没放行的格不留痕，放行率算不出）。
    只写判过字的；有人裁／已有 AI 钉的不写。话是给用户看的，只用白话，内部原因码不写进去。"""
    CM = {"high": "高", "mid": "中", "low": "低"}
    by: dict[str, list[dict]] = {}
    for r, why in skipped:
        ts = [t or {} for t in (r.get("trials") or [])]
        if not ts or not r.get("cell") or r.get("u") is None or why.startswith(_NO_NOTE) or "有过" in why:
            continue
        chars = [str(t.get("char") or "") for t in ts]
        one = chars[0] if chars[0] and len(set(chars)) == 1 else ""
        rs = [x for x, f in (("各次判断不一致", not one), ("把握不够高", any(t.get("conf") != "high" for t in ts)),
                             ("两读都通", any(t.get("both") for t in ts)), ("疑为人名地名", any(t.get("isname") for t in ts))) if f] or ["没通过放行前的核对"]
        vol = str(r["cell"]).split(":")[0]
        det = "；".join(f"第{i}次判「{c or '无'}」（把握{CM.get(str(t.get('conf')), '不明')}）" for i, (c, t) in enumerate(zip(chars, ts), 1))
        by.setdefault(vol, []).append({"册": vol, "u": str(r["u"]), "格号": r["cell"], "AI判": one, "置信": "mid" if one else "low",
                                       "状态": "pending" if one else "unsure", "一句话": f"倾向{one or '难定'}；没放行：{'、'.join(rs)}"[:40],
                                       "详情": f"只看上下文判断：{det}。没放行原因：{'、'.join(rs)}。留网站待审。", "检索": "", "出处": ""})
    return by


def write_unreleased_notes(skipped, batch: str, root) -> int:
    from ..write_notes_tool import load_write_notes
    wn, n = load_write_notes(), 0
    model = {id(r): ",".join(dict.fromkeys(str(t.get("model")) for t in (r.get("trials") or []) if (t or {}).get("model"))) or str(r.get("model") or "") for r, _ in skipped}
    ms = ",".join(dict.fromkeys(m for m in model.values() if m))
    for vol, rows in sorted(unreleased_note_rows(skipped).items()):
        p = Path(root) / "notes" / f"{vol}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as o:
            for x in rows:
                o.write(json.dumps(wn.row_to_note(x, "L2", ms, batch), ensure_ascii=False) + "\n")
                n += 1
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m guji_manager.feedback.majority", description=__doc__.split("\n")[0])
    ap.add_argument("input", help="判断 JSONL（见模块说明）")
    ap.add_argument("--book", help="册（行里没有 book 时用）")
    ap.add_argument("--groups", default="jys", help="授权多数票的组，逗号分隔（缺省 jys）")
    ap.add_argument("--batch", help="事件批次名（--apply 必给，如 M-qtw-jys-1204）")
    ap.add_argument("--low-conf", action="store_true", help="写低置信 M 档（旧口径，12-04 v3 10.2；用户 12-14 PST 令起缺省按放行写）")
    ap.add_argument("--upgrade-batch", default="", help="这些批次（逗号分隔）写过的 AI 钉不算「已有钉」，重写成放行")
    ap.add_argument("-w", "--workspace", dest="workspace", help="工作区目录（--apply 读本书码位表做 canon；缺省取环境变量 GUJI_WORKSPACE；读不到就中止）")
    ap.add_argument("--book-name", dest="book_name", help="书名（全唐文／史記／脉经：读 tools/dianjiao/carve_pairs/<书名>.tsv 的刻形字对）")
    ap.add_argument("--no-carve-config", action="store_true", dest="no_carve_config", help="书层没有刻形字对配置也继续（刻形守卫不生效，批次备注会记）")
    ap.add_argument("--products", help="本批判断所用产物根（下有 <册>/）：给了就在 confirm 的 anchor 写 page_sha（页状态戳），盖 u 时据此核账行；缺省不带")
    ap.add_argument("--no-page-sha", action="store_true", dest="no_page_sha", help="不带页状态戳也真写（不建议；只给确认过账行唯一的册）")
    ap.add_argument("--ws", help="工作区 id（查中心库「这格任何时候有过人裁／读者票」；--apply 必给，不给不写）")
    ap.add_argument("--apply", action="store_true", help="真写 <feedback>/events/<批>.jsonl（缺省干跑）")
    ap.add_argument("--out", help="干跑结果表 TSV（册 格 u 组 多数字 票数 或 跳过原因）")
    a = ap.parse_args(argv)
    rows = [json.loads(x) for x in Path(a.input).read_text(encoding="utf-8").splitlines() if x.strip()]
    from .._cv import EventLog, feedback_root
    from .web_votes import latest_human
    log = EventLog(feedback_root())
    held = latest_human(log.iter_all(), include_seed=False)
    if a.upgrade_batch:
        ub = set(a.upgrade_batch.split(","))
        held = {k: e for k, e in held.items() if getattr(e, "batch", None) not in ub}
    gs = {g: GROUPS[g] for g in a.groups.split(",") if g in GROUPS}
    bad = [g for g in a.groups.split(",") if g not in GROUPS]
    if bad:
        raise SystemExit(f"✗ 组 {bad} 没有授权多数票（v3 10.1：授权组 {list(GROUPS)}）；要加：先在 cv 形近字组登记表登记为异义，再改 GROUPS（异义字对不用问用户，异体对不许加）")
    bad_cfg = carve_config_problems({str(r.get("book") or a.book) for r in rows}, a.book_name)
    if bad_cfg and not a.no_carve_config:
        raise SystemExit("✗ 刻形字对配置查不到，刻形守卫会无声放过：\n  " + "\n  ".join(bad_cfg) + "\n  补配置（书层 ref_carved_pairs、GUJI_CARVE_PAIRS、--book-name），或明知如此加 --no-carve-config")
    for line in carve_empty_notes({str(r.get("book") or a.book) for r in rows}, a.book_name):
        print(line)
    ok, skipped = plan(rows, held, groups=gs, book=a.book, carve_book=a.book_name, strict=not a.low_conf)
    # 至少两个不同模型（写入闸同一条规则，干跑就先说清，不等真写才整批被拒）
    _k = []
    for r, ch, v in ok:
        _w = models_problem(r.get("trials") or [], r.get("model")) if not a.low_conf else None
        if _w:
            skipped.append((r, _w))
        else:
            _k.append((r, ch, v))
    ok = _k
    # 任何时候有过人裁或读者票的格不写（held 只看每格最新一条钉，人裁在前、AI 钉在后会漏；GM4 12-28）：同 wenyi_batch.finish 的 ever_ruled_block
    if a.apply and not a.ws:
        raise SystemExit("✗ 多数票 --apply 要 --ws <工作区 id>：写前要查每格有没有人裁／读者票，不知道 ws 不写")
    if a.ws:
        from ..cand_gate import ever_ruled_block
        _k = []
        for r, ch, v in ok:
            _w = ever_ruled_block(a.ws, {"u": r.get("u"), "vol": str(r.get("cell") or "").split(":")[0]})
            if _w:
                skipped.append((r, _w))
            else:
                _k.append((r, ch, v))
        ok = _k
    print(f"输入 {len(rows)} 格：可写 {len(ok)}，跳过 {len(skipped)}")
    for why, n in Counter(w for _, w in skipped).most_common():
        print(f"  跳过 {n}：{why}")
    if a.out:
        lines = [f"{r['book']}\t{r.get('cell')}\t{r.get('u')}\t{r.get('group')}\t{ch}\t{json.dumps(v, ensure_ascii=False)}" for r, ch, v in ok]
        lines += [f"{r.get('book')}\t{r.get('cell')}\t{r.get('u')}\t{r.get('group')}\t跳过\t{w}" for r, w in skipped]
        Path(a.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    if not a.apply:
        print("（干跑，没写。写之前按 v3 10.3：抽 30 格交 CV3 看图 0 错）")
        return 0
    if not a.batch:
        raise SystemExit("✗ --apply 要给 --batch")
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    gate = log._rev_gate()
    from ..charnorm import load_norm_strict
    import os as _os
    norm = load_norm_strict(a.workspace or _os.environ.get("GUJI_WORKSPACE"), a.book_name or a.book)     # 读失败/没给工作区＝抛错中止，不当空表写旧码位（CV4/协调者 12-22）
    _psc: dict = {}
    _ps = None
    if not getattr(a, "products", None) and not getattr(a, "no_page_sha", False):
        # 12-23：AI 级真写必须带产物根取页状态戳（MBJ 朱楓林集册1 没给 --products，3 格无戳写进去了）；明知取不到才加 --no-page-sha
        raise SystemExit("✗ 真写 AI 级 confirm 要 --products <产物根>（取本页 page_sha；老包／老 cv 取不到的格不写，留网站）。明知如此加 --no-page-sha")
    if getattr(a, "products", None):
        from ..ruling_anchor import page_sha_of
        _ps = lambda cell: page_sha_of(a.products, cell, _psc)  # noqa: E731
    evs = [build_event(r, ch, v, batch=a.batch, seq=i, source_rev=gate.rev(r["book"]), ts=ts, release=not a.low_conf, norm=norm, page_sha=_ps) for i, (r, ch, v) in enumerate(ok, 1)]
    if _ps is not None:        # 12-22 CV4：给了产物根却取不到本页状态戳的 AI 级写入不写（老 cv 没有函数／产物缺失），免得 u 绑到别页状态；多了先停下
        nops = [e for e in evs if not (e.target.anchor or {}).get("page_sha")]
        if nops:
            print(f"  ✗ {len(nops)}/{len(evs)} 条取不到本页状态戳 page_sha（产物缺失或 cv 太旧），这些不写：" + "、".join(e.target.key for e in nops[:8]) + ("…" if len(nops) > 8 else ""))
            if len(nops) * 5 > len(evs):
                raise SystemExit("✗ 超过 20% 取不到页状态戳，整批不写：先查 --products 产物根和 cv 版本（要含 page_sha 函数）")
            evs = [e for e in evs if (e.target.anchor or {}).get("page_sha")]
    if bad_cfg:                                      # --no-carve-config：刻形守卫没生效，写进每条事件的备注
        for e in evs:
            e.payload["note"] = (e.payload.get("note") or "") + "；无书层刻形字对配置（--no-carve-config），刻形守卫未生效"
    from ..u_stamp import stamp_strict, u_of as _u_of
    stamp_strict(evs)
    from ..release_write_guard import guard
    from ..collect import carve_pairs_env
    _cc: dict = {}
    evs, refused = guard(evs, norm=norm, u_of=_u_of,
                         hold=final_hold(lambda v: _cc.setdefault(v, carve_pairs_env(book=a.book_name, vol=v)), registry_variant_pairs(),
                                           existing_vision_reads({str(r.get('book') or a.book) for r in rows if r.get('book') or a.book})))
    for e, why in refused:         # 写入一致闸（ILK-14）：不过的不写，原因记下
        print(f"  ✗ 拒写 {getattr(e.target, 'key', '')}「{e.payload.get('shape')}」：{why}")
    if refused and a.out:
        Path(str(a.out) + ".refused.tsv").write_text("".join(f"{getattr(e.target, 'key', '')}\t{e.payload.get('shape')}\t{why}\n" for e, why in refused), encoding="utf-8")
    _row = {r.get("cell"): r for r, _, _ in ok}
    skipped += [(_row[getattr(e.target, "key", "")], why) for e, why in refused if getattr(e.target, "key", "") in _row]
    n = log.append(evs)
    nn = write_unreleased_notes(skipped, a.batch, feedback_root())
    print(f"没放行的格写了 {nn} 条备注 → {Path(feedback_root()) / 'notes'}（推库时一并 --only）")
    print(f"写了 {n} 条 → {log.batch_path(a.batch)}（推库：guji db sync --only feedback/events/{a.batch}.jsonl，不带 --sync）")
    return 0


if __name__ == "__main__":
    sys.exit(main())

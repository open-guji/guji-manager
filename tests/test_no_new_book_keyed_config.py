"""新增按书名单（配置文件版）准入：P3 性质模型（GM2 12-28）。

test_no_new_book_id_constants 只管 .py 里写死的书 id；这条管 guji_manager/config/ 下的 json／tsv：
别绕开去另建一份「按书 id 登记行为」的名单文件，或往已有的按书名单里再加书。要给书特殊行为：book_traits.json 加性质＋book_rules.json 加规则。

三类：
  ① EXEMPT_TABLES：性质表本身、规则表、量出来的登记（ref_coverage）、以及格／页级个案表（键里的书 id 只是个案的定位，不是按书的行为），不查；
  ② tests/data/book_keyed_config_baseline.json：现存的按书名单（要迁性质），每个文件的书 id 个数只许减少；
  ③ 其余文件里出现书 id＝红：新文件请改走性质表／规则表，或登记表（tools/dianjiao/ai_hold/账校准登记表.tsv，带到期日）。
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = ROOT / "guji_manager" / "config"
BASE = ROOT / "tests" / "data" / "book_keyed_config_baseline.json"
_R = re.compile(r"(?<![0-9a-z])(9[0-9a-z]{9})(?![0-9a-z])")
EXEMPT_TABLES = {
    "book_traits.json", "book_rules.json",          # 性质表／规则表
    "ref_coverage.json",                            # 量出来的覆盖审计（measured，带 expires）
    "blank_pages.json", "col_leak_waivers.json", "zero_text_known.json", "table_todo_exclude.json",
    "seg_shown_pending.json", "gold_nonclick.tsv",  # 页／格级个案（看过图、写明依据）
    "answerer_tiers.tsv",                           # 例外（GM2 12-28）：按事件号查作答者档，事件号里的书 id 只是事件的定位，不是按书的行为；不按书分流
    "glyphlib_retired.tsv",                         # 逐例个案（CV3 2027-01-01）：共享刻例库里来源书已停用／改标的刻例，键是实例号，书 id 只是刻例的出处定位；不按书分流
    "human_origin_legacy.tsv",                      # 逐行个案表（GM 12-28，CV0 #160）：按 (ws, 事件号) 放过历史裁定，ws 只是行的定位；截止后只减不增（test_human_legacy）
}


def _count(p: Path) -> int:
    return len(set(_R.findall(p.read_text(encoding="utf-8", errors="replace"))))


def test_book_keyed_config_files_only_shrink():
    base = json.loads(BASE.read_text(encoding="utf-8"))["files"]
    bad = []
    for p in sorted(CFG.iterdir()):
        if not p.is_file() or p.suffix not in (".json", ".tsv", ".yaml", ".yml", ".txt") or p.name in EXEMPT_TABLES:
            continue
        n = _count(p)
        if n > base.get(p.name, 0):
            bad.append(f"config/{p.name}：{n} 个书 id（基线 {base.get(p.name, 0)}）")
    assert not bad, ("config/ 里新增了按书登记的名单（请改用书性质表＋规则表；临时例外走账校准登记表并带到期日）：\n" + "\n".join(bad))


def test_baseline_has_no_stale_rows():
    base = json.loads(BASE.read_text(encoding="utf-8"))["files"]
    stale = [f for f, n in base.items() if not (CFG / f).exists() or _count(CFG / f) == 0 or _count(CFG / f) < n]
    assert not stale, "基线可以减小了（只许减少，改完请同步把数字改小或删行）：" + "、".join(stale)

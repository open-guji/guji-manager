"""新开关准入（GM3 12-27，GM2 定稿 §一.3）：代码里写死的书 id 只许减少，不许增加。要给某本书特殊行为，加书性质＋规则表，不写常量。"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "guji_manager"
_R = re.compile(r"""["'](9[0-9a-z]{9})["']""")


def test_book_id_constants_only_shrink():
    base = json.loads((ROOT / "tests" / "data" / "book_id_baseline.json").read_text(encoding="utf-8"))["files"]
    grew = []
    for p in sorted(PKG.rglob("*.py")):
        if p.name == "book_policy.py":
            continue
        n = len(set(_R.findall(p.read_text(encoding="utf-8", errors="replace"))))
        rel = p.relative_to(PKG).as_posix()
        if n > base.get(rel, 0):
            grew.append(f"{rel}：{n} 个（基线 {base.get(rel, 0)}）")
    assert not grew, "代码里新增了写死的书 id（请改用书性质表＋规则表，见 doc 或 guji policy show）：\n" + "\n".join(grew)

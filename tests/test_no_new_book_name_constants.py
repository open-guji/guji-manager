"""新增写死书名准入（P3 性质模型，GM2 12-28）：代码里整串等于某本书名的字符串常量（如 "殿本"、"史記"）只许减少，不许增加。
test_no_new_book_id_constants 管书 id；这条管书名——换个写法（不写 id、写书名）也绕不开。要给某本书特殊行为：书性质＋规则表。
扫描：guji_manager 下 .py 的 AST 里，值整串等于书名（性质表登记的书名＋下面的别名）的字符串常量，按文件计个数（不数文档字符串与注释）。
基线 tests/data/book_name_baseline.json；减少后把数字改小（--write 重生成）。"""
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "guji_manager"
BASE = ROOT / "tests" / "data" / "book_name_baseline.json"
ALIASES = {"殿本", "康熙", "史记", "四库全书总目", "四库总目", "朱枫林集", "全上古三代秦汉三国六朝文"}


def _names() -> set[str]:
    t = json.loads((PKG / "config" / "book_traits.json").read_text(encoding="utf-8"))["books"]
    return {b["name"] for b in t.values() if b.get("name")} | ALIASES


def scan() -> dict[str, int]:
    names = _names()
    out: dict[str, int] = {}
    for p in sorted(PKG.rglob("*.py")):
        if p.name == "book_policy.py":
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        doc_ids = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body \
                    and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
                doc_ids.add(id(n.body[0].value))
        hits = sum(1 for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                   and id(n) not in doc_ids and n.value in names)
        if hits:
            out[p.relative_to(PKG).as_posix()] = hits
    return out


def test_book_name_constants_only_shrink():
    base = json.loads(BASE.read_text(encoding="utf-8"))["files"]
    grew = [f"{f}：{n} 处（基线 {base.get(f, 0)}）" for f, n in scan().items() if n > base.get(f, 0)]
    assert not grew, "代码里新增了写死的书名常量（请改用书性质表＋规则表，见 guji policy show）：\n" + "\n".join(grew)


def test_baseline_not_stale():
    cur = scan()
    stale = [f for f, n in json.loads(BASE.read_text(encoding="utf-8"))["files"].items() if cur.get(f, 0) < n]
    assert not stale, "基线可以减小了（只许减少）：" + "、".join(stale)


if __name__ == "__main__":      # python tests/test_no_new_book_name_constants.py --write
    if "--write" in sys.argv:
        BASE.write_text(json.dumps({"_说明": "manager 代码里写死的书名字符串常量个数基线（P3 12-28）：只许减少；迁到书性质后改小。留下的原因见 ai-team domain/GM/GM2/性质模型-P3-1228/README.md 第七节。", "files": scan()}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(scan())

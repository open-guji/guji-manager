"""新增 GUJI_* 环境变量准入（GM4 清开关 12-27，GM2 提议；做法同 test_no_new_book_id_constants：只减不增）。

规矩：改变行为的开关不要用环境变量堆。代码（guji_manager／scripts／tools 的 .py，加 .github/workflows）里出现的每个 GUJI_* 名字，必须落在下面之一，否则这条测试红：
  ① tests/data/env_registry.json 的 legacy（12-27 的存量，只许减不许增；变量删了就同步从 legacy 里去掉，否则也红）；
  ② 资源常数：guji_manager/config/resources.json 登记的名字（环境变量＝GUJI_<名>）；
  ③ 在「账校准登记表」(tools/dianjiao/ai_hold/账校准登记表.tsv) 或书性质表／规则表 (config/book_traits.json、book_rules.json) 里出现过——即临时例外或书性质已登记；
  ④ tests/data/env_registry.json 的 allowed：凭据、数据库地址、身份、路径等「非行为」类，每个要写 class 和用途（可增，评审把关）；
  ⑤ tests/data/env_registry.json 的 allow_new：确需新增的临时开关（GM3 的口径并入）：必须写 reason、expires（YYYY-MM-DD，到期仍在代码里就红）、maps_to（对应的性质或登记表行，如 EX-0xx／book_traits 的键）。
要给某本书特殊行为：加书性质＋规则；临时例外：进账校准登记表（带到期日）；多快多大多久：进 resources.json。

扫描办法与限制：按 AST 抓「整串等于 GUJI_XXX 的字符串常量」（读、设、传给子进程都算），workflow 按正则抓。
拼接出来的名字：抓 f"GUJI_{x}"、"GUJI_" + x 这类前缀拼接，要登记进 baseline 的 dynamic（文件:前缀）；
抓不到的：完全在运行时从数据里拼出来、或从别的字符串切出来的名字，以及 shell 脚本里的名字。
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "tests" / "data" / "env_registry.json"
NAME = re.compile(r"GUJI_[A-Z0-9_]+")
EXACT = re.compile(r"GUJI_[A-Z0-9_]+")
PREFIX = re.compile(r"GUJI_[A-Z0-9_]*")
REGISTRY_FILES = [ROOT / "tools/dianjiao/ai_hold/账校准登记表.tsv", ROOT / "guji_manager/config/book_traits.json", ROOT / "guji_manager/config/book_rules.json"]


def scan() -> tuple[dict[str, set[str]], set[str]]:
    """（名字→出现的文件, 动态前缀 {文件:前缀}）。"""
    names: dict[str, set[str]] = {}
    dyn: set[str] = set()
    for d in ("guji_manager", "scripts", "tools"):
        for p in sorted((ROOT / d).rglob("*.py")):
            rel = p.relative_to(ROOT).as_posix()
            if rel == "guji_manager/retired_env.py":      # 已退役名清单本身（启动扫描用），不算「代码里新增的变量」
                continue
            try:
                tree = ast.parse(p.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                continue
            for n in ast.walk(tree):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and EXACT.fullmatch(n.value):
                    if n.value.endswith("_"):
                        dyn.add(f"{rel}:{n.value}")
                    else:
                        names.setdefault(n.value, set()).add(rel)
                if isinstance(n, ast.JoinedStr) and len(n.values) > 1 and isinstance(n.values[0], ast.Constant) \
                        and isinstance(n.values[0].value, str) and PREFIX.fullmatch(n.values[0].value):
                    dyn.add(f"{rel}:{n.values[0].value}")
                if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add) and isinstance(n.left, ast.Constant) \
                        and isinstance(n.left.value, str) and PREFIX.fullmatch(n.left.value) and not isinstance(n.right, ast.Constant):
                    dyn.add(f"{rel}:{n.left.value}")
    for p in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        for m in set(NAME.findall(p.read_text(encoding="utf-8"))):
            names.setdefault(m, set()).add(p.relative_to(ROOT).as_posix())
    return names, dyn


INTERNAL = re.compile(r"_+GUJI_[A-Z0-9_]+")


def scan_internal() -> dict[str, set[str]]:
    """带下划线前缀的内部传递变量（如 _GUJI_WAIVERS）：不算开关，但也不许悄悄新增——换个下划线就绕开准入不行。"""
    out: dict[str, set[str]] = {}
    for d in ("guji_manager", "scripts", "tools"):
        for p in sorted((ROOT / d).rglob("*.py")):
            try:
                tree = ast.parse(p.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                continue
            for n in ast.walk(tree):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and INTERNAL.fullmatch(n.value):
                    out.setdefault(n.value, set()).add(p.relative_to(ROOT).as_posix())
    return out


def registered() -> set[str]:
    out: set[str] = set()
    rf = ROOT / "guji_manager" / "config" / "resources.json"
    if rf.exists():
        out |= {"GUJI_" + k for k in json.loads(rf.read_text(encoding="utf-8")) if not k.startswith("_")}
    for p in REGISTRY_FILES:
        if p.exists():
            out |= set(NAME.findall(p.read_text(encoding="utf-8")))
    return out


def _base() -> dict:
    return json.loads(BASE.read_text(encoding="utf-8"))


def _allow_new_problems(base: dict, names) -> tuple[set, list]:
    """allow_new 里每条要有 reason／expires／maps_to 且没过期；返回（有效的名字, 问题）。"""
    from datetime import date
    ok, bad = set(), []
    for n, a in (base.get("allow_new") or {}).items():
        if not (a.get("reason") and a.get("expires") and a.get("maps_to")):
            bad.append(f"{n}：allow_new 要写 reason、expires、maps_to")
        elif a["expires"] < date.today().isoformat():
            bad.append(f"{n}：allow_new 已过期（{a['expires']}），请删代码里的开关并从 allow_new 去掉，或改走性质表／登记表")
        else:
            ok.add(n)
    return ok, bad


def test_no_new_unregistered_env_vars():
    base = _base()
    names, _ = scan()
    allow_ok, allow_bad = _allow_new_problems(base, names)
    assert not allow_bad, "；".join(allow_bad)
    ok = set(base["legacy"]) | set(base["allowed"]) | registered() | allow_ok
    new = sorted(n for n in names if n not in ok)
    assert not new, (
        "代码里新增了未登记的环境变量：" + "、".join(f"{n}（{sorted(names[n])[0]}）" for n in new)
        + "\n  按性质登记，别新增开关：\n  · 某本书的特殊行为 → config/book_traits.json 加性质＋book_rules.json 加规则；"
        "\n  · 临时例外（有到期日）→ tools/dianjiao/ai_hold/账校准登记表.tsv 加一行；"
        "\n  · 多快多大多久的常数 → guji_manager/config/resources.json（读 resources.get）；"
        "\n  · 凭据／数据库地址／身份／路径这类非行为的 → tests/data/env_registry.json 的 allowed，写 class 和 用途；"
        "\n  · 实在要临时加开关 → env_registry.json 的 allow_new，写 reason、expires、maps_to。")


def test_legacy_list_only_shrinks():
    base = _base()
    names, _ = scan()
    stale = sorted(n for n in base["legacy"] if n not in names)
    assert not stale, "这些变量代码里已经没有了，请从 tests/data/env_registry.json 的 legacy 里删掉（基线只许减）：" + "、".join(stale)
    dup = sorted(set(base["legacy"]) & set(base["allowed"]))
    assert not dup, "同一个名字不能既在 legacy 又在 allowed：" + "、".join(dup)


def test_allowed_entries_have_class_and_purpose():
    for n, v in _base()["allowed"].items():
        assert v.get("class") in ("凭据", "数据库地址", "身份", "路径", "运行层"), f"{n}：class 要写 凭据／数据库地址／身份／路径／运行层"
        assert str(v.get("用途", "")).strip(), f"{n}：要写用途"


def test_internal_vars_registered_with_purpose_and_sites():
    """内部传递变量（下划线开头）必须在 env_registry.json 的 internal 里登记用途、谁写、谁读，且代码里已没有的要删。
    它只能是父进程→子进程的传递，不许让人设来改行为（人要改行为走性质表／登记表／allow_new）。"""
    reg = _base().get("internal", {})
    found = scan_internal()
    new = sorted(n for n in found if n not in reg)
    assert not new, "新增了内部传递变量，请在 tests/data/env_registry.json 的 internal 登记 用途／写／读：" + "、".join(f"{n}（{sorted(found[n])[0]}）" for n in new)
    stale = sorted(n for n in reg if n not in found)
    assert not stale, "这些内部变量代码里已没有，请从 internal 删掉：" + "、".join(stale)
    for n, v in reg.items():
        assert all(str(v.get(k, "")).strip() for k in ("用途", "写", "读")), f"{n}：internal 要写 用途、写（谁设）、读（谁读）"
        for k in ("写", "读"):
            for f in str(v[k]).split("、"):
                assert (ROOT / f.strip()).exists(), f"{n}：{k} 里的文件 {f} 不存在"


def test_dynamic_prefixes_only_known():
    base = _base()
    _, dyn = scan()
    new = sorted(d for d in dyn if d not in set(base["dynamic"]))
    assert not new, "出现新的拼接式环境变量名（抓不全，禁止）：" + "、".join(new) + "；确需拼接，先写进 tests/data/env_registry.json 的 dynamic 并说明原因"
    gone = sorted(d for d in base["dynamic"] if d not in dyn)
    assert not gone, "这些拼接前缀代码里已没有，请从 dynamic 里删掉：" + "、".join(gone)


if __name__ == "__main__":      # python tests/test_env_registry.py --write：按现状重生成 legacy／dynamic（只在『删了变量』时用；加新名字不要用它绕过评审）
    names, dyn = scan()
    old = json.loads(BASE.read_text(encoding="utf-8")) if BASE.exists() else {"allowed": {}}
    ok = set(old.get("allowed", {})) | registered()
    legacy = sorted(n for n in names if n not in ok)
    if "--write" in sys.argv:
        if BASE.exists():
            legacy = [n for n in legacy if n in set(old.get("legacy", []))] if "--shrink-only" in sys.argv else legacy
        out = {"_说明": "GUJI_* 环境变量准入基线（GM4 12-27）：legacy 只许减；allowed 是非行为类（写 class 和用途）；dynamic 是已知的拼接前缀。规则见 tests/test_env_registry.py。",
               "legacy": legacy, "allowed": old.get("allowed", {}), "allow_new": old.get("allow_new", {}), "dynamic": sorted(dyn)}
        BASE.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(legacy), len(dyn))

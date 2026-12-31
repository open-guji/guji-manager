"""2d 出口判停闸里 2b、2d 两步的验收（12-31）。

判停闸（``guji text launch prepare --gate-only``）原来只数「算法再处理」（切分）和首次入库新字（2c）。
实查（12-31）：切分硬闸只挡 char_card／char_grid 出页，不挡 2d 出口，11 部在制书里 8 部一条证据都没记，
记过的多数还对着旧包；按对分类器没挂（``stages.pair`` 缺）也不报错、只是静默不跑。这里补两项，缺了就判停：

- 2b：工作区有本册切分硬闸证据（``guji pipeline seg hardgate``）、复核通过、且量的就是这次要过闸的包；
- 2d：本册生效配置里挂了按对分类器（``params.glyph_match.stages.pair.model``）。

确要越过给理由（``--allow-no-hardgate``／``--allow-no-pair``），理由印进输出和收口清单目录。
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .. import seg_hardgate


def hardgate_problems(ws: Path, book: str, label: str) -> list[str]:
    """2b：没有证据、复核不过、或证据量的不是这个包 → 列出问题。"""
    path = seg_hardgate.evidence_path(ws, book)
    ok, lines = seg_hardgate.check(ws, book)
    bad = [] if ok else [x.strip().lstrip("✗ ") for x in lines[1:]]
    if path.exists():
        pack = json.loads(path.read_text(encoding="utf-8")).get("pack")
        if pack != label:
            bad.append(f"硬闸证据量的是包 {pack}，这次过闸的是 {label}：按本次的包重跑 seg check 后重记")
    return bad


def effective_config(py: str, ws: Path, book: str, env: dict) -> dict:
    """``guji book show <册> --effective --json``；读不到就抛（不能把没读到当挂了）。"""
    r = subprocess.run([py, "-m", "open_guji_cv.cli_v2", "book", "show", book, "--effective", "--json", "-w", str(ws)],
                       capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[-300:])
    return json.loads(r.stdout[r.stdout.index("{"):])


def pair_problems(doc: dict) -> list[str]:
    """2d：生效配置里没挂按对分类器 → 列出问题。"""
    eff = doc.get("effective") or {}
    stages = (((eff.get("params") or {}).get("glyph_match") or {}).get("stages")) or {}
    if (stages.get("pair") or {}).get("model"):
        return []
    return ["生效配置没挂按对分类器（params.glyph_match.stages.pair.model）：形近字对不会做按图补判，挂上后从 glyph_match 重跑"]


def check(py: str, ws: Path, book: str, label: str, env: dict, out: Path,
          allow_no_hardgate: str = "", allow_no_pair: str = "") -> bool:
    """跑两项并打印结论，写 ``step2_exit.json``；过（或已给理由越过）返回 True。"""
    b2 = hardgate_problems(ws, book, label)
    try:
        d2 = pair_problems(effective_config(py, ws, book, env))
    except Exception as e:  # noqa: BLE001
        d2 = [f"读不到本册生效配置（{type(e).__name__}: {str(e)[:200]}）"]
    passed = True
    result = {"book": book, "label": label}
    for key, name, bad, why in (("2b", "2b 切分硬闸", b2, allow_no_hardgate), ("2d", "2d 按对分类器", d2, allow_no_pair)):
        why = (why or "").strip()
        result[key] = {"problems": bad, "waived": why if bad and why else ""}
        if not bad:
            print(f"✓ {name}过")
        elif why:
            print(f"⚠ {name}没过，按理由越过（{why}）：" + "；".join(bad))
        else:
            print(f"✗ {name}没过：" + "；".join(bad))
            passed = False
    out.mkdir(parents=True, exist_ok=True)
    (out / "step2_exit.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return passed

"""第二步 README 小步表的「命令」列与 `guji pipeline commands` 一致（GM 线 P1 做完标志，Book 12-03 定）。

每个反引号里的命令：写了 `guji <步> <命令>` 的，命令必须属于那一步（跨步命令如 2e 的 `guji feedback land` 写所属步前缀）；
只写命令名的（`status`、`job precheck／submit／show`）按第二步算；`tools/…` 脚本不算命令，要先写「脚本」二字。
"""
from __future__ import annotations

import re
from pathlib import Path

from guji_manager import steps

README = Path(__file__).resolve().parents[1] / "doc" / "2-自动化流程" / "README.md"


def _rows() -> dict[str, str]:
    rows = {}
    for line in README.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\|\s*(2[a-e])\b[^|]*\|[^|]*\|[^|]*\|([^|]*)\|", line)
        if m:
            rows[m.group(1)] = m.group(2)
    return rows


def _commands(cell: str) -> list[tuple[str, str]]:
    """反引号片段 → (步, 命令)。"""
    out = []
    for span in re.findall(r"`([^`]+)`", cell):
        if span.startswith(("tools/", "scripts/")):
            assert "脚本" in cell, f"脚本 {span} 要标「脚本」，别当命令写"
            continue
        toks = span.split()
        if toks[0] == "guji" and toks[1] in steps.PUBLIC:
            out.append(("public", toks[1]))           # 公共命令写 `guji <命令>`，不加步前缀
            continue
        if toks[0] == "guji":
            step, toks = toks[1], toks[2:]
            assert step in steps.STEPS, f"{span}：{step} 不是步名"
        else:
            step = "pipeline"
        if step == "pipeline" and toks and toks[0].startswith("<"):
            continue                                  # guji pipeline <管线> <册>：跑管线本身
        out.append((step, toks[0]))
    return out


def test_readme_has_all_substeps():
    assert sorted(_rows()) == ["2a", "2b", "2c", "2d", "2e"]


def test_readme_commands_belong_to_their_step():
    bad = []
    for sub, cell in _rows().items():
        cmds = _commands(cell)
        assert cmds, f"{sub} 命令列是空的"
        for step, cmd in cmds:
            if step != "public" and steps.STEP_OF.get(cmd) != step:
                bad.append(f"{sub}: guji {step} {cmd}（实属 {steps.STEP_OF.get(cmd, '无')}）")
    assert not bad, "README 小步表命令与 guji <步> commands 对不上：\n" + "\n".join(bad)

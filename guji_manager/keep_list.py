"""换包保留清单（GUJI_SWAP_KEEP_LIST）的唯一解析函数：swap（load_keep_list）、land_gate、日后 land-web／collect 都读这一个。

TSV，制表符分列，``#`` 开头和表头行（第 1 列不是数字）跳过。列：
  1. u            身份号，认格只靠它
  2. 新格键       可空，只作核对
  3. 理由
  4. keep_human   ``keep_human``／``1``／``是``／``yes``／``true``＝人裁／读者票的格也保站上现字（换包线 218b558f／ceec30f9，已生效）
  5. action       GM4 land_gate 规格第 3 节：``keep_cur``（缺省，保现字）／``put_char:<字>``（落指定字）／``to_pending``（落 □ 挂待审）
     ``drop_new``（0.8.108）＝**新包里新出现、书文本来没有的假格不要加进书文**（如康熙 03:37:2:2 书名框上边线）；第 2 列新格键和第 3 列理由必填，
                  只认逐格列出的格键（不支持通配），命中 0 格报错，有人裁／读者票的格不许 drop；缺键或缺理由则退回 keep_cur 并记错
  6. 依据         ``put_char`` 必填（事件 id 或用户点选文档 id），没有则这一行的 action 作废、退回 keep_cur 并记错
旧格式（3、4 列）照读，action 缺省 keep_cur。**解析宁紧不松**：认不出的 action、缺依据的 put_char 一律退回 keep_cur（保站上现字，不比旧行为松），并在 ``errors`` 里列出。
目前换包只执行 keep_cur／keep_human；put_char、to_pending 只解析和记录（land_gate shadow），落地等「让换包落地统一用字写法」线接。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

KEEP_HUMAN_WORDS = ("keep_human", "1", "是", "yes", "true")
NOT_KEEP_HUMAN_WORDS = ("0", "否", "no", "false")      # 明确写「不是」；空＝没标；其余写法一律算错（不能悄悄当成没标，人裁会照落）
ACTIONS = ("keep_cur", "put_char", "to_pending", "drop_new", "new_blank")


@dataclass
class KeepRow:
    u: int
    key: str = ""
    reason: str = ""
    keep_human: bool = False
    action: str = "keep_cur"
    char: str = ""
    evidence: str = ""


def parse_keep_list(path: str | Path) -> tuple[list[KeepRow], list[str]]:
    """返回 (行, 错误)。读不了文件抛 OSError（调用方照旧）。"""
    rows: list[KeepRow] = []
    errs: list[str] = []
    bad_kh: list[str] = []
    for n, ln in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not ln.strip() or ln.startswith("#"):
            continue
        c = [x.strip() for x in ln.split("\t")]
        if not c[0].isdigit():
            continue
        g = lambda i: c[i] if len(c) > i else ""  # noqa: E731
        kh = g(3).lower()
        if kh and kh not in KEEP_HUMAN_WORDS and kh not in NOT_KEEP_HUMAN_WORDS:
            errs.append(f"第 {n} 行 u={int(c[0])}：keep_human 列不认的值「{g(3)}」（只认 {'／'.join(KEEP_HUMAN_WORDS)}；不标就留空，或写 {'／'.join(NOT_KEEP_HUMAN_WORDS)}）")
            bad_kh.append(errs[-1])
        r = KeepRow(u=int(c[0]), key=g(1), reason=g(2), keep_human=kh in KEEP_HUMAN_WORDS, evidence=g(5))
        act = g(4)
        name, _, arg = act.partition(":")
        if not act:
            pass
        elif name not in ACTIONS:
            errs.append(f"第 {n} 行 u={r.u}：不认的 action「{act}」，按 keep_cur")
        elif name == "put_char":
            if len(arg) != 1:
                errs.append(f"第 {n} 行 u={r.u}：put_char 要写成 put_char:<一个字>，按 keep_cur")
            elif not r.evidence:
                errs.append(f"第 {n} 行 u={r.u}：put_char:{arg} 缺依据列（第 6 列），按 keep_cur")
            else:
                r.action, r.char = "put_char", arg
        elif name == "to_pending":
            r.action = "to_pending"
        elif name == "drop_new":
            if not r.key or not r.reason:
                errs.append(f"第 {n} 行 u={r.u}：drop_new 必须写新格键（第 2 列）和理由（第 3 列），按 keep_cur")
            else:
                r.action = "drop_new"
        elif name == "new_blank":
            if not r.key or not r.reason:
                errs.append(f"第 {n} 行 u={r.u}：new_blank 必须写新格键（第 2 列）和理由（第 3 列），按 keep_cur")
            elif arg and len(arg) != 1:
                errs.append(f"第 {n} 行 u={r.u}：new_blank 可写成 new_blank:<一个字>（新格先放这个字，缺省 □），按 keep_cur")
            else:
                r.action, r.char = "new_blank", arg
        rows.append(r)
    if bad_kh:       # keep_human 写错＝本想保人裁的格会照人裁落：停下，不悄悄当成没标（KX 12-22）
        raise ValueError("保留清单 keep_human 列有不认的值，请改后重跑：\n" + "\n".join(bad_kh))
    return rows, errs

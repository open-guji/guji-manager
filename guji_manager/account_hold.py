"""加停落（GM2 12-28）：登记表和旧名单一次加两处，带原因与登记人。撤停用 ``account_release``。

只改登记表、不改旧名单，或只改旧名单、不改登记表，都会让两处对不上（land_stop 取并集，撤的那种错更隐蔽）；这里一次写两处。
用法（缺省只预演）：
  python -m guji_manager.account_hold --book 汉书 --ws 988g89tszv --vol 33 --grain 页 --key 128 --reason "页内错位，等换包" --by WYG [--apply] [--push]
  u 格再加：--grain u --key <u> --cell 33:128:2:5 --text 字 --ledger 账字
状态缺省「已知错位」；``--state 换图待核`` 只给页。
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from pathlib import Path

from . import account_registry as R
from .account_release import _git, write_all


def new_rows(book, ws, vol, grain, key, state, reason, by, cell="", text="", ledger="", today=None) -> tuple[list[str], str, str]:
    """→ (登记表行, 旧名单文件名, 旧名单新行文本)。"""
    today = today or date.today().isoformat()
    if state not in ("已知错位", "换图待核"):
        raise SystemExit(f"本命令只加 已知错位／换图待核（别的状态改登记表机制行）：{state}")
    if grain == "u" and state != "已知错位":
        raise SystemExit("u 格只能是 已知错位")
    if not reason.strip():
        raise SystemExit("--reason 必填：为什么停")
    key = str(int(key))
    vol = R._vol(vol)
    if grain == "页":
        src = "换图待核.tsv" if state == "换图待核" else "停落名单-页.tsv"
        why = reason.strip()
        leg = "\t".join([book, ws, vol, key, why]) + "\n"
    else:
        if not (cell and text and ledger):
            raise SystemExit("u 格要 --cell 书文格 --text 书文字 --ledger 账字")
        src = "停落名单-u.tsv"
        why = f"书文格{cell} 书文字{text} 账字{ledger}"
        leg = "\t".join([book, ws, vol, cell, key, text, ledger]) + "\n"
    row = R.fill_ext([book, ws, vol, grain, key, state, why, R.RELEASE[state], src, today, by])
    return row, src, leg


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ("book", "ws", "vol", "grain", "key", "reason", "by"):
        ap.add_argument(f"--{k}", required=True)
    ap.add_argument("--state", default="已知错位")
    ap.add_argument("--cell", default="")
    ap.add_argument("--text", default="")
    ap.add_argument("--ledger", default="")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--push", action="store_true")
    a = ap.parse_args(argv)
    if a.grain not in ("页", "u"):
        raise SystemExit("--grain 是 页 或 u")
    row, src, leg = new_rows(a.book, a.ws, a.vol, a.grain, a.key, a.state, a.reason, a.by, a.cell, a.text, a.ledger)
    R.read(R.REGISTRY_F)
    rows = list(R._rows(R.REGISTRY_F, len(R.HEADER)))
    if any(r[1] == row[1] and R._vol(r[2]) == row[2] and r[3] == row[3] and r[4] == row[4] and r[6] == row[6] for r in rows):
        print("登记表里已有同键同原因的行，不重复加")
        return 0
    print(f"将加：{a.book} 册{row[2]} {a.grain} {row[4]} {a.state}（{row[6][:40]}）→ 登记表＋{src}")
    if not a.apply:
        print("（预演；加 --apply 才改文件并提交）")
        return 0
    path = R._DIR / src
    txt = path.read_text(encoding="utf-8") if path.exists() else ""
    if txt and not txt.endswith("\n"):
        txt += "\n"
    write_all(rows + [row], {path: (txt + leg, 1)})
    root = R.REGISTRY_F.parents[3]
    _git("add", str(R.REGISTRY_F), str(path), cwd=root)
    _git("commit", "-qm", f"停落：加 {a.book} 册{row[2]} {a.grain}{row[4]}（{a.by}：{a.reason[:40]}）", cwd=root)
    print("已加两处并提交")
    if a.push:
        _git("push", "origin", "HEAD:dev", cwd=root)
        print("已推 dev")
    return 0


if __name__ == "__main__":
    sys.exit(main())

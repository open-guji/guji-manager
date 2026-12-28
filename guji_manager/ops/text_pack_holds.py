"""每日监控：书文没跟上 main 包而停着的册／格（text_pack_gate，GM2 12-28）。

收单落字与对账每趟把「因对不上而停」的格数记在本机 ~/.cache/guji/text_pack_gate/holds.json（对上了就清）。
本脚本只读这份记录：先列停着超过 7 天的，再列其余；没有停着的只打一行「无」。要在收单／对账实际跑的那台机上跑才有数。
用法：python -m guji_manager.ops.text_pack_holds
"""
from __future__ import annotations

from ..text_pack_gate import LONG_HOLD_DAYS, hold_report


def main() -> int:
    rows = hold_report()
    if not rows:
        print("text_pack_gate：本机没有因对不上而停着的册／格")
        return 0
    for title, sel in ((f"停着超过 {LONG_HOLD_DAYS} 天", [r for r in rows if r["long"]]), ("其余", [r for r in rows if not r["long"]])):
        if sel:
            print(f"[{title}] {len(sel)} 项")
            for r in sel:
                print(f"  {r['key']}  {r['n']} 格  自 {r['first']}（{r['days']} 天，最近 {r['last']}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

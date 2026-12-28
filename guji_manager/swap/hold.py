"""换包暂缓（12-22 后汉书「一」格事故）：所有改 book-text 的换包路径共用这一处判断。

事故：换包对账把待审（未放行）单画格「一」当成多余格删掉、又在同位新增复制邻字的格（「各一等」→「各等等」），改坏正文。
修好并带回归用例前，所有书一律不自动换包；拦下的册记进 ``<工作区>/reports/_swap_held.tsv`` 等修好后补做
（``guji swap main-audit`` 对 book-text 与 ★ main 包不同切分的册本来就会列出，是同一件事的另一路核对）。

* ``GUJI_SWAP_HOLD``：暂缓名单（逗号分隔：``*``＝全部，``书ID:册``，``书ID:*``＝整书）；缺省 ``*``；设成空串＝不暂缓。
* 放行：``--waive swap_hold_waive=<理由>``（理由必填；``guji swap book-text --waive-hold 理由`` 同义）。放行只给手动、人盯着的单册换包。
"""
from __future__ import annotations
from .. import waive as _waive

import os
import sys
import time
from pathlib import Path

DEFAULT_HOLD = "*"
#: 放行口的最低版本（总管 12-22）：低于它的 manager 带不了新换包规则（保书文／有字格不删／来源三档），放行也不认；发 0.8.89 时随版本号一并生效
MIN_WAIVE_VERSION = (0, 8, 89)


def _version() -> tuple[int, ...]:
    try:
        from .. import __version__
        return tuple(int(x) for x in __version__.split("-")[0].split(".")[:3])
    except Exception:
        return (0, 0, 0)


def is_held(text_id: str, vol: str) -> bool:
    held = os.environ.get("GUJI_SWAP_HOLD", DEFAULT_HOLD).replace(" ", "").split(",")
    return "*" in held or f"{text_id}:{vol}" in held or f"{text_id}:*" in held


def waiver() -> str:
    return _waive.reason("swap_hold_waive")


#: 放行（swap_hold_waive）路径上，解除前提缺项是否拦下（总管 12-28：手动单册也一样，全唐文 022／037 没保护就换会把真字换成 □）；不适用的情形见 hold_lift._na_123
WAIVE_ENFORCE = True


def _lift_block(text_id: str, vol: str, ws, *, enforce: bool) -> str | None:
    from .hold_lift import lift_preconditions
    try:
        miss = lift_preconditions(text_id, vol, ws)
    except Exception as e:  # noqa: BLE001 —— 自查本身出错按缺处理
        miss = [f"自查出错（{type(e).__name__}: {str(e)[:100]}）"]
    if not miss:
        return None
    why = f"换包暂缓解除前提缺 {len(miss)} 条：" + "；".join(miss)
    if enforce:
        return why
    print(f"⚠ {why}（放行路径只告警）", file=sys.stderr)
    return None


def check(text_id: str, vol: str, ws: Path | str | None = None, *, via: str = "") -> str | None:
    """该册现在能不能换包：能返回 None；拦下返回原因（并记「待对账」）。有放行理由则放行并打一行。
    解除前提（hold_lift.lift_preconditions）：册不在暂缓名单时必须齐，缺项拦下；放行路径按 WAIVE_ENFORCE。"""
    if not is_held(text_id, vol):
        blk = _lift_block(text_id, vol, ws, enforce=True)
        if blk:
            _record(text_id, vol, ws, via)
        return blk
    w = waiver()
    if w and _version() < MIN_WAIVE_VERSION:
        why = (f"换包暂缓：manager {'.'.join(map(str, _version()))} 低于 {'.'.join(map(str, MIN_WAIVE_VERSION))}，放行不认（旧版没有保书文／有字格不删规则）；升级后再放行")
        _record(text_id, vol, ws, via)
        return why
    if w:
        print(f"⚠ 换包暂缓被放行：{text_id}:{vol}（理由：{w}）", file=sys.stderr)
        return _lift_block(text_id, vol, ws, enforce=WAIVE_ENFORCE)
    why = (f"换包暂缓：{text_id}:{vol} 不落 book-text（12-22 对账把待审「一」格当多余格删、新增复制邻字的格，修好带回归用例前一律不自动换；"
           f"GUJI_SWAP_HOLD 缺省 *）。已记「待对账」。手动确要换：加 --waive-hold <理由>（或设 --waive swap_hold_waive=理由）")
    _record(text_id, vol, ws, via)
    return why


def _record(text_id: str, vol: str, ws, via: str) -> None:
    try:
        root = Path(ws or os.environ.get("GUJI_WORKSPACE") or ".")
        f = root / "reports" / "_swap_held.tsv"
        f.parent.mkdir(parents=True, exist_ok=True)
        new = not f.exists()
        with f.open("a", encoding="utf-8") as fh:
            if new:
                fh.write("time\ttext_id\tvol\tvia\n")
            fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\t{text_id}\t{vol}\t{via}\n")
    except OSError:
        pass

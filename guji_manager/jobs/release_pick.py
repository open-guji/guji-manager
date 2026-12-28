"""执行机该跟哪个正式 tag：runner 自更新（`runner._fetch_release`）和准备段的 `ensure_manager.sh` 共用这一个函数。

只用标准库：`ensure_manager.sh` 在 manager 还没装好／还是旧版时就要用它，直接从 dev 取这个文件跑
（`git show origin/dev:guji_manager/jobs/release_pick.py | python3 - …`），所以这里不许 import 本包别的东西。

规则（2026-12-28，GM2；0.8.203 试跑时 cc-C-1 被准备段拉到最新 tag，名单没管住）：
- 名单（dev 上 `guji_manager/config/self_claim_target.json`）读得到、写法对：取「最新正式 tag 与本机目标（单机条目先于 default）的较小者」；
  目标比所有 tag 都旧回退最新。`default` 写成空／null＝明确放开，跟最新正式 tag。
- 名单读不到、格式坏、条目写法不对、既没有本机条目也没有 default 键：**保持本机现有版本不动**，不跟最新 tag
  （原先是跟最新，网络抖一下就会让一台机器越过名单）；本机版本读不出来（新机器）才跟最新。
- 本机版本低于「最低版本」（floor，任务库里这张单／这批单要求的 manager 版本，由调用方传）才升到最低版本对应的 tag
  （没有恰好那个就取不低于它的最小 tag）。
返回 (tag 或 None, 说明)；说明非空时调用方要写日志，并写进心跳备注。"""
from __future__ import annotations

import json
import re
import sys

Ver = tuple[int, int, int]
_VER = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")


def parse_ver(v) -> Ver | None:
    m = _VER.fullmatch(str(v).strip()) if v is not None else None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def parse_tags(lines) -> list[tuple[Ver, str]]:
    """`git ls-remote --tags` 的输出行（或一行一个 tag 名）→ 按版本排好的 [(版本, 'vX.Y.Z')]；rc、带后缀的不收。"""
    tags: dict[Ver, str] = {}
    for ln in lines:
        m = re.search(r"(?:refs/tags/)?(v(\d+)\.(\d+)\.(\d+))$", ln.strip())
        if m:
            tags[(int(m.group(2)), int(m.group(3)), int(m.group(4)))] = m.group(1)
    return sorted(tags.items())


def decide(worker: str, text: str | None) -> tuple[str, Ver | None, str]:
    """名单文本 → (kind, 目标版本, 说明)。kind：ok＝有目标；latest＝名单明确放开；keep＝名单不可用，保持本机版本。"""
    if not text or not text.strip():
        return "keep", None, "没取到自领机目标版本名单，保持本机版本"
    try:
        doc = json.loads(text)
        if not isinstance(doc, dict):
            raise ValueError("不是对象")
    except ValueError as e:
        return "keep", None, f"自领机目标版本名单格式坏（{str(e)[:60]}），保持本机版本"
    for key in (worker, "default"):
        if key not in doc:
            continue
        v = doc.get(key)
        if v is None or (isinstance(v, str) and not v.strip()):
            if key == worker:
                continue                      # 本机条目写空：看 default
            return "latest", None, ""         # default 空＝明确放开
        t = parse_ver(v)
        if t:
            return "ok", t, f"目标版本 {v}（{'本机条目' if key == worker else 'default'}）"
        return "keep", None, f"名单里 {key} 的版本 {v!r} 写法不对，保持本机版本"
    return "keep", None, "名单里既没有本机条目也没有 default，保持本机版本"


def pick(tags: list[tuple[Ver, str]], worker: str, text: str | None, current: Ver | None = None,
         floor: Ver | None = None) -> tuple[str | None, str]:
    """见模块说明。tags 空返回 (None, 说明)，调用方退回 main。"""
    if not tags:
        return None, "远端没有正式 tag"
    kind, target, note = decide(worker, text)
    latest = tags[-1][1]
    if kind == "ok":
        ok = [t for t in tags if t[0] <= target]
        best = ok[-1][1] if ok else latest
        if not ok:
            note = f"目标 {target} 比所有正式 tag 都旧，跟最新正式 tag"
    elif kind == "latest":
        best = latest
    else:                                      # keep
        if current is None:
            best, note = latest, note.replace("保持本机版本", "本机版本读不出来，跟最新正式 tag")
        else:
            ok = [t for t in tags if t[0] <= current]
            best = ok[-1][1] if ok else latest
    if floor is not None and current is not None and current < floor:
        up = [t for t in tags if t[0] >= floor]
        pin = up[0][1] if up else latest
        if parse_ver(pin) > (parse_ver(best) or (0, 0, 0)) or kind == "keep":
            best = pin
            note = (note + "；" if note else "") + f"本机 {'.'.join(map(str, current))} 低于最低版本 {'.'.join(map(str, floor))}，升到 {pin}"
    return best, note


def main(argv: list[str]) -> int:
    """`release_pick.py WHO [--target 名单文件] [--current X.Y.Z] [--floor X.Y.Z] < tag 行`：stdout 打 tag，stderr 打说明。"""
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("who")
    ap.add_argument("--target")
    ap.add_argument("--current")
    ap.add_argument("--floor")
    a = ap.parse_args(argv)
    text = None
    if a.target:
        try:
            text = open(a.target, encoding="utf-8").read()
        except OSError:
            text = None
    tag, note = pick(parse_tags(sys.stdin.read().splitlines()), a.who, text, parse_ver(a.current), parse_ver(a.floor))
    if note:
        print(note, file=sys.stderr)
    if tag:
        print(tag)
    return 0 if tag else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

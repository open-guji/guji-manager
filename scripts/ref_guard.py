# -*- coding: utf-8 -*-
"""真写防呆（GM4 12-28，GM2/GM3 同意）：收单和 land-web 真写中心库／book-text 前，先核实际装的 manager 是什么版本。

规矩：真写只认两种 ref——已发布的 ``vX.Y.Z`` tag，或登记过的临时分支（``tools/dianjiao/ai_hold/真写登记分支.txt``，一行一个分支名，
运行时从 manager dev 取）。从 dev 或别的分支派的，只许干跑；不是干跑就在装代码之前退出 1 并写明原因。登记读不到按不许真写处理。
核的是**实际安装**的 manager：collect-all 装的是工作流所在 ref（github.ref_name），land-web 装的是 MANAGER_TAG，两处都用本脚本，
并用 ``--verify-checkout`` 核检出目录的 HEAD 确实是该 ref 的提交（不是别的）。只用标准库，装代码之前就能跑。

用法：python3 ref_guard.py --ref <ref> --dry true|false [--registry 文件] [--verify-checkout 目录]
退出码：0 放行，1 拒绝。
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys

_TAG = re.compile(r"^v\d+\.\d+\.\d+$")


def norm_ref(ref: str) -> str:
    ref = (ref or "").strip()
    for p in ("refs/tags/", "refs/heads/"):
        if ref.startswith(p):
            return ref[len(p):]
    return ref


def read_registry(path: str | None, today: str | None = None) -> set[str] | None:
    """登记的临时分支名集合。每行四列（TAB 分隔）：分支名、原因、登记人、到期日（YYYY-MM-DD）。
    缺原因／登记人／到期日、日期写错、已过期的行一律不认（在 dev 上能改登记文件就等于能放行分支，所以要有人负责、有期限）。
    文件不存在、读不到、一个有效行都没有→None（按不许真写处理）。"""
    import datetime as dt
    if not path:
        return None
    today = today or dt.date.today().isoformat()
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return None
    ok: set[str] = set()
    for ln in lines:
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        c = [x.strip() for x in ln.split("\t")]
        if len(c) < 4 or not all(c[:4]) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", c[3]) or c[3] < today:
            print(f"[ref_guard] 登记行不认（缺原因／登记人／到期日，或已过期）：{c[0] if c else ln!r}")
            continue
        ok.add(c[0])
    return ok or None


def allow_real_write(ref: str, dry: bool, registry: set[str] | None) -> tuple[bool, str]:
    """(放行?, 原因)。干跑一律放行；真写只认 vX.Y.Z tag 或登记过的临时分支。"""
    r = norm_ref(ref)
    if dry:
        return True, f"干跑，ref={r or '(空)'} 放行"
    if not r:
        return False, "取不到要装的 ref，不许真写"
    if _TAG.match(r):
        return True, f"已发布 tag {r}，放行真写"
    if registry is None:
        return False, f"ref={r} 不是发布 tag，且临时分支登记读不到（按不许真写处理）"
    if r in registry:
        return True, f"登记过的临时分支 {r}，放行真写"
    return False, f"ref={r} 不是发布 tag、也不在临时分支登记里：只许干跑，不许真写（要真写请用 vX.Y.Z tag，或先在 真写登记分支.txt 里登记）"


def checkout_is(ref: str, checkout_dir: str) -> tuple[bool, str]:
    """检出目录的 HEAD 确实是远端该 ref（tag 或分支）指向的提交。核不了就当不是。"""
    r = norm_ref(ref)
    try:
        head = subprocess.run(["git", "-C", checkout_dir, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        out = subprocess.run(["git", "-C", checkout_dir, "ls-remote", "origin", f"refs/tags/{r}", f"refs/tags/{r}^{{}}", f"refs/heads/{r}"],
                             capture_output=True, text=True, check=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"核不了检出目录（{type(e).__name__}）"
    shas = {ln.split()[0] for ln in out.splitlines() if ln.strip()}
    if head in shas:
        return True, f"检出 HEAD {head[:10]} 就是 {r}"
    return False, f"检出 HEAD {head[:10]} 不是远端 {r} 指向的提交（{sorted(s[:10] for s in shas)}）"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", required=True)
    ap.add_argument("--dry", default="false")
    ap.add_argument("--registry")
    ap.add_argument("--verify-checkout")
    a = ap.parse_args(argv)
    dry = str(a.dry).strip().lower() in ("1", "true", "yes")
    ok, why = allow_real_write(a.ref, dry, read_registry(a.registry))
    if ok and not dry and a.verify_checkout:
        ok, why2 = checkout_is(a.ref, a.verify_checkout)
        why = f"{why}；{why2}"
    print(("[ref_guard] 放行：" if ok else "[ref_guard] 拒绝：") + why)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

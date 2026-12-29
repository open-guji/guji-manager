"""撤账校准登记表的行并登记删行闸（GM2 12-27）：撤行 → 提交 → 把这次提交号写进 删行已核.txt → 再提交，一步做完，不靠人记。

登记表和旧三份名单（停落名单-页／-u、换图待核）一次同撤，不会只改一处（只改一处不生效：land_stop 取两边并集）。
用法（缺省只预演，不改文件）：
  python -m guji_manager.account_release --key 988g25ri0x:2:页:7 --key 988g25ri0x:2:u:99:换图 \\
      --evidence "CV0 核对记录：ai-team domain/CV/A22/…" [--apply] [--push]

``--key`` 写 ``ws:册:粒度:键[:原因里含的字]``；同页有多行（多原因）时，原因片段只撤匹配的那一行，不写就撤该页全部行。
``--evidence`` 必填：核对记录出处（换图待核凭 CV0 核对记录；其他状态写谁核的、核了什么）。
闸的规矩：掉一成以上的删行要在 删行已核.txt 登记提交号才放；这里登记的就是撤行那次提交的号。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from . import account_registry as R

VERIFIED_F = R._DIR / "删行已核.txt"


def _match(row: list[str], keys: list[tuple]) -> bool:
    for ws, vol, grain, key, why in keys:
        if row[1] == ws and R._vol(row[2]) == R._vol(vol) and row[3] == grain and row[4] == str(int(key)) and (not why or why in row[6]):
            return True
    return False


def plan(rows: list[list[str]], keys: list[tuple]) -> tuple[list[list[str]], list[list[str]]]:
    keep, gone = [], []
    for r in rows:
        (gone if _match(r, keys) else keep).append(r)
    return keep, gone


AUTO_STATES = ("换图待核",)       # 只有这类允许脚本自动登记删行已核；别的状态登记只能用户或 GM2 做


def check_gone(gone: list[list[str]], evidence: str, ai_team: Path | None = None, approved_by: str = "") -> None:
    """自动登记的前提（GM4 审，12-27）：撤的行全是 换图待核，且 --evidence 看得出是真实记录出处。不满足就报错、不动文件。"""
    other = [r for r in gone if r[5] not in AUTO_STATES]
    if other and len(approved_by.strip()) >= 4:        # 书线自决（用户 12-24）：状态不是换图待核的撤行，由书线写明「谁批的」就能一次撤两处；不写就还是只能手工登记
        other = []
    if other:
        raise SystemExit(f"{len(other)} 行状态不是{'／'.join(AUTO_STATES)}（如 {other[0][1]}/{other[0][2]}/{other[0][4]} {other[0][5]}）："
                         "这类行撤了要在 删行已核.txt 登记：加 --approved-by \"谁批的（书线负责人或用户原话出处）\" 才由本脚本一并登记")
    ev = evidence.strip()
    if len(ev) < 12 or "/" not in ev:
        raise SystemExit("--evidence 要写核对记录的真实出处（ai-team 里的路径或链接），不能是一句空话")
    if ai_team is not None and ev.startswith("domain/") and not (ai_team / ev.split()[0].split("：")[-1]).exists():
        raise SystemExit(f"--evidence 指的文件在 ai-team 里查不到：{ev[:80]}")


LEGACY_HOLD_F = R._DIR / "换图待核.tsv"


def legacy_text_after(gone: list[list[str]], path: Path = LEGACY_HOLD_F) -> tuple[str, int] | None:
    """切换期：旧名单「换图待核.tsv」里和这次撤掉的 换图待核 页行同键的行也去掉（只这一份；旧「停落名单-页」里的同页行不动）。
    → (新文本, 去掉的行数)；文件不存在返回 None。"""
    if not path.exists():
        return None
    keys = {(r[1], R._vol(r[2]), int(r[4])) for r in gone if r[5] == "换图待核" and r[3] == "页"}
    out, n = [], 0
    for ln in path.read_text(encoding="utf-8").splitlines(keepends=True):
        c = ln.split("\t")
        if ln.strip() and not ln.startswith("#") and c[0] != "书" and len(c) >= 4:
            try:
                if (c[1], R._vol(c[2]), int(c[3])) in keys:
                    n += 1
                    continue
            except ValueError:
                pass
        out.append(ln)
    return "".join(out), n


LEGACY_SRC = ("停落名单-页.tsv", "换图待核.tsv", "停落名单-u.tsv")


def legacy_edits(gone: list[list[str]], d: Path | None = None) -> dict[Path, tuple[str, int]]:
    """撤掉的登记表行 → 同来源旧名单里的对应行也去掉。页行按（ws,册,页,原因）、u 行按（ws,册,u）对；来源列不在三份旧名单里的行（登记表自己加的）不动旧名单。
    → {旧名单路径: (新文本, 去掉的行数)}，只含真有改动的。"""
    d = d or R._DIR
    out: dict[Path, tuple[str, int]] = {}
    for src in LEGACY_SRC:
        rows = [r for r in gone if r[8] == src]
        path = d / src
        if not rows or not path.exists():
            continue
        if src == "停落名单-u.tsv":
            keys = {(r[1], R._vol(r[2]), int(r[4])) for r in rows}
        else:
            keys = {(r[1], R._vol(r[2]), int(r[4]), r[6]) for r in rows}
        keep, n = [], 0
        for ln in path.read_text(encoding="utf-8").splitlines(keepends=True):
            c = ln.rstrip("\n").split("\t")
            hit = False
            if ln.strip() and not ln.startswith("#") and c[0] != "书" and len(c) >= (5 if src == "停落名单-u.tsv" else 4):
                try:
                    if src == "停落名单-u.tsv":
                        hit = (c[1], R._vol(c[2]), int(c[4])) in keys
                    else:
                        hit = (c[1], R._vol(c[2]), int(c[3]), c[4] if len(c) > 4 else "") in keys
                except (ValueError, IndexError):
                    hit = False
            if hit:
                n += 1
            else:
                keep.append(ln)
        if n:
            out[path] = ("".join(keep), n)
    return out


def write_all(reg_rows: list[list[str]], edits: dict[Path, tuple[str, int]], reg_path: Path | None = None) -> None:
    """登记表和若干旧名单同成同败：先各写临时文件，再依次替换；任何一步失败，全部还原。"""
    reg_path = reg_path or R.REGISTRY_F
    olds = {reg_path: reg_path.read_bytes(), **{p: p.read_bytes() for p in edits}}
    tmps = {p: p.with_name(p.name + f".{os.getpid()}.part") for p in olds}
    try:
        R.write(reg_rows, tmps[reg_path])
        for p, (txt, _n) in edits.items():
            tmps[p].write_text(txt, encoding="utf-8")
        for p in olds:
            os.replace(tmps[p], p)
    except BaseException:
        for p, b in olds.items():
            p.write_bytes(b)
        raise
    finally:
        for t in tmps.values():
            t.unlink(missing_ok=True)


def write_both(reg_rows: list[list[str]], legacy: tuple[str, int] | None, reg_path: Path | None = None, legacy_path: Path | None = None) -> None:
    """登记表和旧换图待核.tsv 同成同败：先各写临时文件，再依次替换；替换途中任何一步失败，两边都还原成原样。"""
    reg_path = reg_path or R.REGISTRY_F
    legacy_path = legacy_path or LEGACY_HOLD_F
    reg_old = reg_path.read_bytes()
    leg_old = legacy_path.read_bytes() if legacy is not None and legacy_path.exists() else None
    reg_tmp = reg_path.with_name(reg_path.name + f".{os.getpid()}.part")
    leg_tmp = legacy_path.with_name(legacy_path.name + f".{os.getpid()}.part")
    try:
        R.write(reg_rows, reg_tmp)
        if legacy is not None:
            leg_tmp.write_text(legacy[0], encoding="utf-8")
        os.replace(reg_tmp, reg_path)
        if legacy is not None:
            os.replace(leg_tmp, legacy_path)
    except BaseException:
        reg_path.write_bytes(reg_old)
        if leg_old is not None:
            legacy_path.write_bytes(leg_old)
        raise
    finally:
        reg_tmp.unlink(missing_ok=True)
        leg_tmp.unlink(missing_ok=True)


def _git(*a, cwd: Path) -> str:
    r = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"git {' '.join(a)} 失败：{r.stderr.strip()[:200]}")
    return r.stdout.strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--key", action="append", required=True)
    ap.add_argument("--evidence", required=True, help="核对记录出处（必填）")
    ap.add_argument("--approved-by", default="", help="状态不是换图待核的行要写：谁批的撤（书线负责人或用户原话出处）")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--push", action="store_true")
    a = ap.parse_args(argv)
    keys = []
    for k in a.key:
        p = k.split(":", 4)
        if len(p) < 4 or p[2] not in ("页", "u"):
            raise SystemExit(f"--key 写法 ws:册:页|u:键[:原因片段]，收到 {k}")
        keys.append((p[0], p[1], p[2], p[3], p[4] if len(p) > 4 else ""))
    R.read(R.REGISTRY_F)          # 登记表读不出（缺失／空／乱码／状态不认识）就不撤、不登记：抛 RegistryUnreadable
    rows = [r for r in R._rows(R.REGISTRY_F, len(R.HEADER))]
    keep, gone = plan(rows, keys)
    print(f"登记表 {len(rows)} 行，将撤 {len(gone)} 行，剩 {len(keep)} 行")
    unmatched = [k for k in keys if not any(_match(r, [k]) for r in rows)]
    if unmatched:
        raise SystemExit(f"这些 --key 在登记表里一行都没有：{unmatched}")
    ai = Path(os.environ["GUJI_AI_TEAM"]) if os.environ.get("GUJI_AI_TEAM") else None
    check_gone(gone, a.evidence, ai, a.approved_by)
    if not a.apply:
        for r in gone[:20]:
            print("  撤", r[1], r[2], r[3], r[4], r[5])
        print("（预演；加 --apply 才改文件并提交）")
        return 0
    root = R.REGISTRY_F.parents[3]
    edits = legacy_edits(gone)
    write_all(keep, edits)
    print("旧名单同撤：" + ("、".join(f"{p.name} {n} 行" for p, (_t, n) in edits.items()) or "无（这些行只在登记表里）"))
    _git("add", str(R.REGISTRY_F), *[str(p) for p in edits], cwd=root)
    _git("commit", "-qm", f"账校准登记表撤 {len(gone)} 行：{a.evidence[:60]}", cwd=root)
    sha = _git("rev-parse", "HEAD", cwd=root)
    with open(VERIFIED_F, "a", encoding="utf-8") as fh:
        fh.write(f"{sha[:10]} 账校准登记表.tsv 撤行 {len(gone)} 行：{a.evidence}" + (f"（批准：{a.approved_by.strip()}）" if a.approved_by.strip() else "") + "\n")
    _git("add", str(VERIFIED_F), cwd=root)
    _git("commit", "-qm", f"删行已核：登记 {sha[:8]}（账校准登记表撤 {len(gone)} 行）", cwd=root)
    print(f"已撤 {len(gone)} 行并登记 {sha[:10]}")
    if a.push:
        _git("push", "origin", "HEAD:dev", cwd=root)
        print("已推 dev")
    return 0


if __name__ == "__main__":
    sys.exit(main())

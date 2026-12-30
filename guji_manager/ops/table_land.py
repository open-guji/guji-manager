"""把一份表格包落进 book-text（guji-format 12）。

表格包＝一个目录，里面 ``char.json``（v0.9）和 ``cord.json``（v0.5），只收有表格的页（跨页的表各页一起给）：

- ``char.json``：``book_id``、``volume``、``pages[]``（表格短行 ``kind: "table"``、格内空行 ``cells: []``、``tables``）、顶层 ``tables[]``；
  字格的 ``u`` 不用写，写了也不看——一律由本命令发；同页的正文列可带可不带，书文那列已有字就以书文为准；
- ``cord.json``：每个字格的框、``pages[].tables``（单元格框），``canvas`` 的宽高要与书文 cord 的同页一致（框在网站页图坐标上）。

做的事：取最新 dev → 表格短行换进这几页（u 按框继承，新格接着「身份账、书文两边最大的号」往上发）→ 标点专名按 u 跟过去
→ 按格内空行重写制表符 → 升 patch → schema、``local_check.py --dev`` 全过才提交。缺省只演练，``--push`` 才推 dev。
版本、制表符、作废号、索引目录都不用包里给。

用法（guji 环境里）：
  python -m guji_manager.ops.table_land 988g3f0wsu 08 --in <包目录> --book-text <book-text 仓> --note "三代世表" [--provenance GUJI-n --push]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from .. import tables as T


def ledger_floor(text_id: str, vol: str) -> int:
    """中心库身份账里这一册发过的最大号（含作废）。读不到抛错——账可能已往前发过号，不核就会撞。"""
    from .. import land_web as L
    db = L._d1()
    names = [n for n in L.ledger_names(db, text_id) if n.lstrip("0") == vol.lstrip("0")]
    sets = L.ledger_u_sets(db, text_id, names)
    if names and not all(sets.values()):
        raise RuntimeError(f"身份账 {names} 读出来是空的")
    return max((max(s) for s in sets.values()), default=0)


def load_pack(d: Path, stem: str) -> tuple[dict, dict, list]:
    """表格包：char.json、cord.json，可另带 punct.json（正文列的标点 ``[{anchor, mark, pos}]``）。"""
    out = []
    for k in ("char", "cord"):
        f = next((p for p in (d / f"{k}.json", d / f"{stem}.{k}.json") if p.exists()), None)
        if f is None:
            raise T.TableError(f"{d} 里没有 {k}.json")
        out.append(json.loads(f.read_text(encoding="utf-8")))
    f = next((p for p in (d / "punct.json", d / f"{stem}.punct.json") if p.exists()), None)
    return out[0], out[1], json.loads(f.read_text(encoding="utf-8")) if f else []


def collect_table_pending(char: dict, pages: list[int] | set[int]) -> list[dict]:
    """扫描刚落进书文的表格页（``kind == "table"``），提取缺字/无法识别的格位供开待审单。
    只收确定异常（空字、□、▣、〓 或带 ``unk``），不把正常表内字批量灌进待审。"""
    want = set(pages)
    todo: list[dict] = []
    for pg in char.get("pages") or []:
        if pg.get("page") not in want:
            continue
        for col in pg.get("columns") or []:
            if col.get("kind") != "table":
                continue
            for cell in col.get("cells") or []:
                if not isinstance(cell, dict):
                    continue
                ch = str(cell.get("c") or "")
                unk = cell.get("unk")
                if ch in ("", "□", "▣", "〓") or unk:
                    reason = "ref_lacuna" if ch in ("", "□", "▣", "〓") else "lib_unrecognized"
                    todo.append({
                        "cell": cell.get("a"),
                        "u": cell.get("u"),
                        "c": ch,
                        "reason": reason,
                        "unk": unk,
                        "note": f"表格落书文自动检出：{ch or '<空>'}" + (f"（{unk}）" if unk else ""),
                    })
    return todo


def land(wt: Path, vdir: Path, stem: str, pack: dict, pack_cord: dict, *, floor: int, note: str, prov: str | None, marks: list | None = None) -> dict:
    """在 book-text 工作树里落好、升版、跑完检查，不提交。返回报告（``records``＝版本记录行）；不过抛 ``TableError``。"""
    from ..formats.guji_char_cord import check, dumps, validate
    from ..swap import booktext as B
    for p in (wt / "scripts", wt / "scripts" / "book-text"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    import cell_uid as CU          # noqa: PLC0415  book-text 自己的公用库：与它的校验器同一份规则
    import original_version as OV  # noqa: PLC0415
    import table_check as TC       # noqa: PLC0415
    f = {k: vdir / f"{stem}.{k}.json" for k in ("char", "cord", "punct", "entity", "norm")}
    docs = {k: B._load(p) for k, p in f.items()}
    old_char = B._load(f["char"])
    if not old_char or not docs["cord"]:
        raise T.TableError(f"{vdir} 里没有 {stem}.char.json／cord.json")
    rep = T.merge_pack(docs["char"], docs["cord"], pack, pack_cord, floor)
    char, cord = docs["char"], docs["cord"]
    try:
        want, odd = TC.tabs(char)
        res = TC.resolve(char)
    except TC.Bad as e:
        raise T.TableError(str(e)) from e
    rep["grid"] = {t["id"]: res[t["id"]]["size"] for t in char.get("tables") or []}
    rep["pending_todo"] = collect_table_pending(char, rep["pages"])
    rep["tab_unsure"] = [f"p{p} 第{t}块 {list(at)}" for p, t, at in odd if p in rep["pages"]]
    moved = []
    for ln in ("punct", "entity", "norm"):
        if docs[ln]:
            n, review = CU.relink(char, ln, docs[ln], old_char)
            moved += [f"{ln} {a}→{b or '对不上'}：{why}" for _i, a, b, why in review]
    rep["relink_review"] = moved
    if docs["punct"]:
        rep["tabs_removed"], rep["tabs"] = T.put_tabs(docs["punct"], char, want, odd, rep["pages"])
        rep["marks"] = T.put_marks(docs["punct"], char, marks or [])
        rep["breaks"] = T.put_breaks(docs["punct"], char, rep["body_added"])
    errs = check(char, cord, docs["norm"]) + validate(char, "char")[:20] + validate(cord, "cord")[:20]
    if errs:
        raise T.TableError("落出来的文件不合格式：" + "；".join(errs[:8]))
    for k, d in docs.items():
        if d:
            if k in ("char", "cord"):
                f[k].write_text(dumps(d), encoding="utf-8", newline="\n")
            else:
                OV.dump_like(str(f[k]), d)
    records = []
    for ln in ("text", *(["punct"] if rep.get("tabs") or rep.get("tabs_removed") or rep.get("breaks") or rep.get("marks") else [])):
        p = B._run([sys.executable, "scripts/book-text/bump_original.py", vdir, "--line", ln, "--level", "patch", "--chapter", stem,
                    "--note", note if ln == "text" else f"{note}：{'制表符' if rep.get('tabs') or rep.get('tabs_removed') else '正文列标点' if rep.get('marks') else '分段符'}"], wt)
        if p.returncode or "注意" in p.stderr:
            raise T.TableError(f"升版 {ln} 没过：{(p.stdout + p.stderr).strip()[-800:]}")
        records += [x.strip() for x in p.stdout.splitlines() if x.startswith("版本记录:")]
    rep["records"] = B.stamp_records(records, prov)
    B.sync_headings_keep_unreadable(wt, vdir)
    pid = B.private_ids_in(vdir, stem)
    if pid:
        raise T.TableError(f"产物里有会员号／匿名号：{pid}")
    lc = B._run([sys.executable, "scripts/local_check.py", "--dev"], wt)
    rep["local_check"] = lc.stdout.strip()
    if lc.returncode:
        raise T.TableError("local_check --dev 不过：\n" + (lc.stdout + lc.stderr).strip()[-3000:])
    return rep


def message(title: str, rep: dict) -> str:
    u = f"新发 u {rep['u_new'][0]}–{rep['u_new'][1]}（{rep['new']} 格）" if rep["u_new"] else "没有新发 u"
    body = [f"第 {'、'.join(map(str, rep['pages']))} 页；{'；'.join(f'{k} {s}×{t}' for k, (s, t) in rep['grid'].items() if k in rep['tables'])}",
            f"{u}，沿用 {rep['kept_u']} 格，作废 {len(rep['gone'])}、并号 {len(rep['into'])}；制表符 {rep.get('tabs', 0)} 处"]
    if rep["body_added"]:
        body.append(f"同页正文列补进 {'、'.join(rep['body_added'])}")
    if rep.get("marks"):
        body.append(f"正文列补标点 {len(rep['marks'])} 处")
    if rep["tab_unsure"]:
        body.append(f"整栏只有一格空开、没插制表符：{'、'.join(rep['tab_unsure'])}")
    if rep.get("pending_todo"):
        body.append(f"表内待审候选 {len(rep['pending_todo'])} 格（缺字或 unk）")
    return "\n".join([title, "", *body, "", *rep["records"]]) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m guji_manager.ops.table_land", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("text_id")
    ap.add_argument("vol", help="册号，写法同 book-text 的文件名（如 08）")
    ap.add_argument("--in", dest="pack", required=True, type=Path, help="表格包目录（char.json、cord.json）")
    ap.add_argument("--book-text", required=True, type=Path)
    ap.add_argument("--worktree", type=Path, help="缺省 <book-text>-table")
    ap.add_argument("--note", required=True, help="一句话：落了什么表")
    ap.add_argument("--provenance", help="出处：GUJI-n／op_／evt_；--push 必须有")
    ap.add_argument("--floor", type=int, help="演练时读不到中心库身份账才用：自己给发号下限（不能与 --push 同用）")
    ap.add_argument("--push", action="store_true", help="检查全过后提交并推 dev；缺省只演练、改动留在 worktree 里看")
    ap.add_argument("--emit-pending", type=Path, help="把表内检出的待审候选（缺字/unk）写到 JSONL 文件，供后续开待审单")
    a = ap.parse_args(argv)
    from ..swap import booktext as B
    prov = B.resolve_provenance(a.provenance, a.note)
    if a.push and not prov:
        ap.error("--push 要给 --provenance（GUJI-n／op_／evt_）")
    if a.push and a.floor is not None:
        ap.error("--floor 只给演练用；真落要读得到身份账")
    src = a.book_text.resolve()
    wt = (a.worktree or Path(f"{src}-table")).resolve()
    rel = B._bt_dir(Path("."), a.text_id).as_posix().lstrip("./")
    for attempt in range(3):
        B._worktree(src, wt, branch="table-land", sparse=(rel, "index"))
        try:
            pack, pack_cord, marks = load_pack(a.pack, a.vol)
            floor = a.floor if a.floor is not None else ledger_floor(a.text_id, a.vol)
            old = B._load(wt / rel / "default" / f"{a.vol}.char.json")
            rep = land(wt, wt / rel / "default", a.vol, pack, pack_cord, floor=floor, note=a.note, prov=prov, marks=marks)
            from .. import land_stop      # 停落名单：写书文的路都过（同 do_book）
            why = land_stop.guard_write(a.text_id, a.vol, old, B._load(wt / rel / "default" / f"{a.vol}.char.json")) if a.push else None
            if why:
                raise T.TableError(why)
        except (T.TableError, RuntimeError) as e:
            print(f"✗ 没落：{e}", file=sys.stderr)
            return 1
        msg = message(f"{a.vol}：{a.note}（表格，patch）", rep)
        print(rep.pop("local_check"))
        print("\n" + msg)
        for x in rep["body_nobox"]:
            print(f"  没补：正文列 {x} 在包的 cord 里缺字框，书文这列仍缺")
        for x in rep["relink_review"]:
            print("  待看：", x)
        if a.emit_pending and rep.get("pending_todo"):
            a.emit_pending.parent.mkdir(parents=True, exist_ok=True)
            a.emit_pending.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rep["pending_todo"]) + "\n", encoding="utf-8")
            print(f"  已写出表内待审候选 {len(rep['pending_todo'])} 格 → {a.emit_pending}")
        if not a.push:
            print(f"演练通过，没有提交；改动在 {wt}")
            return 0
        from .. import dryguard
        dryguard.guard("book-text 推送（表格）")
        B._git(wt, "add", "-A", "--", rel)
        _base = B._git(wt, "rev-parse", "HEAD").strip()
        subprocess.run(["git", "-C", str(wt), "commit", "-q", "-F", "-"], input=msg, text=True, check=True)
        from . import blank_regress as _BR
        _why = _BR.guard_commit(wt, _base)
        if _why:
            print(f"✗ 没推：{_why}", file=sys.stderr)
            return 1
        p = subprocess.run(["git", "-C", str(wt), "push", "-q", "origin", "HEAD:dev"], capture_output=True, text=True)
        if p.returncode == 0:
            print(f"已推 dev：{B._git(wt, 'rev-parse', '--short', 'HEAD').strip()}")
            top = B._load(wt / rel / "default" / f"{a.vol}.char.json").get("u_max")
            print(f"ⓘ 表格格的号只写进书文、没登身份账。接着在工作区跑 `guji uid set-umax {a.vol} {top} --write` 抬账上限并推中心库"
                  f"（账上限已不低于 {top} 时不用跑）")
            return 0
        print(f"  推送被拒（多半别人先推了），取新 dev 重落第 {attempt + 2} 次：{B.scrub(p.stderr.strip()[-200:])}", file=sys.stderr)
    print("✗ 连推三次都没成", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

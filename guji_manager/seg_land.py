"""网站「调整切分」票 → 整列钉（manual-cells）草稿＋叠框图（只出稿，不写钉、不改书文）。

来历：Sheldon 12-29 要网站审阅卡能拖四边、加折线点调整一格的切分（kaiyuanguji-web `docs/审阅卡切分调整-设计.md`）。
票随 `seg` 一起交（seg/1：上折线＋下折线，左右直边，`page_px@top-left`，带 `wh`、`cells_sha`、`orig`），
land-web 对能落字的票（与选字同一权限）把它原样记进人裁事件 `payload.seg`（见 `land_web.seg_payload`）；
这里把它换成 cv 认的整列钉草稿，交切分线人看叠框图后用 `guji seg pin --write` 或照草稿写钉。

为什么只出稿：cv 的 manual-cells 只收矩形（列图坐标），折线进不去；改钉会重切整列、牵动格号与 u，
按 12-29 协调者定的口径（记事件＋出切分钉草稿）先不自动写。折线怎么进 cv 归 CV／GM 定。

换算：页坐标（左上原点）→ 右上原点 `x_tr = (W-1) - x` → 列图坐标：cv `ColumnMapper` 只有列图→页的方向，
这里用牛顿迭代反解（数值雅可比，几步就收敛；直线页、三段折线页、ruled、自由版式都通用）。
矩形取法：上沿 y0＝上折线在格宽内的平均 y，下沿 y1＝下折线平均 y，左右取两条折线端点 x 的平均；
相邻格被新框压到的那一边跟着让（上一格 y1 ≤ 新 y0，下一格 y0 ≥ 新 y1），其他格不动。

    python -m guji_manager.seg_land --votes 票.jsonl --out 输出目录 [--book 册]

票文件每行一张**原票**（`web_inbox.fetch_ballots` 的 value）：要有 `_vol`／`vol`、`a`、`seg`。
不要从人裁事件的 `payload.seg` 拼：现行网页票走「确认原行」、不另写事件，事件里捞不全（CV0 12-29 复核）。
原票里的 `book` 是网站书 ID，不是册名；册名取 `_vol`，没有就按 `vol` 对产物根下的册目录。
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

A_RE = re.compile(r"^(\d+):(\d+):(\d+)([ab]{0,2})(?:\.([1-9]))?$")
SEG_SPACE = "page_px@top-left"
MAX_PTS = 24
MIN_GAP = 4.0
MIN_WIDTH = 4.0


# ── 形状校验（与网页 segedit/shape.ts、边缘 seg.js、Worker segadjust.ts 同口径） ──

def _line_ok(line, W: float, H: float) -> str | None:
    if not isinstance(line, list) or not 2 <= len(line) <= MAX_PTS:
        return f"折线点数要 2–{MAX_PTS}"
    last = None
    for p in line:
        if not (isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in p)):
            return "点要是 [x, y] 两个数"
        if not (0 <= p[0] <= W and 0 <= p[1] <= H):
            return "点出了页面"
        if last is not None and not p[0] >= last + 1:
            return "折线 x 要从左到右、相邻至少差 1"
        last = p[0]
    return None


def _y_at(line, x: float) -> float:
    if x <= line[0][0]:
        return float(line[0][1])
    for (x0, y0), (x1, y1) in zip(line, line[1:]):
        if x <= x1:
            return float(y0 + (y1 - y0) * (x - x0) / (x1 - x0))
    return float(line[-1][1])


def seg_shape_error(seg) -> str | None:
    """seg/1 形状不合法 → 原因；合法 → None。"""
    if not isinstance(seg, dict) or seg.get("v") != 1:
        return "不是 seg/1"
    if seg.get("space") != SEG_SPACE:
        return f"坐标系要是 {SEG_SPACE}"
    wh = seg.get("wh")
    if not (isinstance(wh, list) and len(wh) == 2 and all(isinstance(v, (int, float)) and v > 0 for v in wh)):
        return "wh 要是页宽高"
    W, H = float(wh[0]), float(wh[1])
    t, b = seg.get("top"), seg.get("bottom")
    for nm, ln in (("上", t), ("下", b)):
        e = _line_ok(ln, W, H)
        if e:
            return f"{nm}折线：{e}"
    xl = (t[0][0] + b[0][0]) / 2
    xr = (t[-1][0] + b[-1][0]) / 2
    if xr - xl < MIN_WIDTH:
        return "框太窄"
    xs = sorted({p[0] for p in t + b if xl <= p[0] <= xr} | {xl, xr})
    if any(_y_at(b, x) - _y_at(t, x) < MIN_GAP for x in xs):
        return "上下折线靠得太近或交叉"
    return None


# ── 页坐标 → 列图坐标 ──

def page_to_col(mapper, W: int, x_tl: float, y: float, guess: tuple[float, float], iters: int = 30) -> tuple[float, float] | None:
    """左上原点页坐标 → 列图 (x, y)：牛顿迭代解 `mapper.to_page_tr(x, y) == ((W-1) - x_tl, y)`；不收敛返回 None。"""
    tx, ty = (W - 1) - float(x_tl), float(y)
    x, yy = float(guess[0]), float(guess[1])
    h = 0.5
    for _ in range(iters):
        fx, fy = mapper.to_page_tr(x, yy)
        rx, ry = fx - tx, fy - ty
        if abs(rx) < 0.05 and abs(ry) < 0.05:
            return x, yy
        ax, ay = mapper.to_page_tr(x + h, yy)
        bx, by = mapper.to_page_tr(x, yy + h)
        j11, j21 = (ax - fx) / h, (ay - fy) / h
        j12, j22 = (bx - fx) / h, (by - fy) / h
        det = j11 * j22 - j12 * j21
        if abs(det) < 1e-9:
            return None
        dx = (rx * j22 - ry * j12) / det
        dy = (ry * j11 - rx * j21) / det
        x, yy = x - dx, yy - dy
    fx, fy = mapper.to_page_tr(x, yy)
    return (x, yy) if abs(fx - tx) < 0.5 and abs(fy - ty) < 0.5 else None


def seg_to_col(seg: dict, mapper, W: int, guess: tuple[float, float]) -> dict | None:
    """seg/1（页坐标）→ 列图坐标：{x0, x1, y0, y1, top, bottom}（top/bottom 为列图折线，左右按列图 x 排）。"""
    def conv(line):
        out = []
        for x, y in line:
            p = page_to_col(mapper, W, x, y, guess)
            if p is None:
                return None
            out.append([round(p[0], 1), round(p[1], 1)])
        return sorted(out)
    t, b = conv(seg["top"]), conv(seg["bottom"])
    if t is None or b is None:
        return None

    def mean_y(line):
        xs0, xs1 = line[0][0], line[-1][0]
        if xs1 <= xs0:
            return sum(p[1] for p in line) / len(line)
        n = 32
        return sum(_y_at(line, xs0 + (xs1 - xs0) * (i + 0.5) / n) for i in range(n)) / n
    return {"x0": round((t[0][0] + b[0][0]) / 2, 1), "x1": round((t[-1][0] + b[-1][0]) / 2, 1),
            "y0": round(mean_y(t), 1), "y1": round(mean_y(b), 1), "top": t, "bottom": b}


# ── 套进整列草稿 ──

def apply_to_cells(cells: list[dict], slot: int, sub: str | None, box: dict) -> tuple[list[dict], list[str]]:
    """把一格换成新矩形，压到的上下邻格让开。→ (新格表, 备注)。找不到这一格抛 KeyError。"""
    out = [dict(c) for c in cells]
    sub = sub or None
    i = next((k for k, c in enumerate(out) if int(c["slot"]) == int(slot) and (c.get("sub") or None) == sub), None)
    if i is None:
        raise KeyError(f"列里没有第 {slot}{sub or ''} 格")
    me = out[i]
    notes = [f"第 {slot}{sub or ''} 格 y {me['y0']}–{me['y1']} → {box['y0']}–{box['y1']}，x {me['x0']}–{me['x1']} → {box['x0']}–{box['x1']}"]
    me.update({k: box[k] for k in ("x0", "x1", "y0", "y1")})
    for c in out:
        if c is me:
            continue
        cs = c.get("sub") or None
        if sub is not None and cs is not None and cs != sub:       # 夹注另一半（同格号、另一行）不动
            continue
        if c["y1"] <= me["y1"] and c["y0"] < me["y0"] and c["y1"] > me["y0"]:       # 上邻被压
            notes.append(f"上邻第 {c['slot']}{c.get('sub') or ''} 格下沿 {c['y1']} → {me['y0']}")
            c["y1"] = me["y0"]
        elif c["y0"] >= me["y0"] and c["y1"] > me["y1"] and c["y0"] < me["y1"]:     # 下邻被压
            notes.append(f"下邻第 {c['slot']}{c.get('sub') or ''} 格上沿 {c['y0']} → {me['y1']}")
            c["y0"] = me["y1"]
    return out, notes


def sha_state(seg: dict, current: str | None) -> str:
    """票上的切分指纹与现行比：same／stale／unknown（任一方没有）。@alt 后缀只比主体。"""
    a = str(seg.get("cells_sha") or "")
    if not a or not current:
        return "unknown"
    return "same" if a == current or a.split("@")[0] == str(current).split("@")[0] else "stale"


def vote_vol(v: dict, root=None) -> str:
    """票 → 册名（产物目录名）。`_vol`（land-web 补的）优先；原票只有 `vol`，对 `root` 下的册目录认别名。"""
    if v.get("_vol"):
        return str(v["_vol"])
    raw = str(v.get("vol") or "")
    if not raw:
        return str(v.get("book") or "")
    from .u_migrate import book_of_prefix
    root = Path(root) if root else None
    books = [p.name for p in root.iterdir() if p.is_dir()] if root and root.is_dir() else []
    return book_of_prefix(raw, books)


def draft_for_vote(v: dict, store=None, overlay_dir: Path | None = None) -> dict:
    """一张带 seg 的票 → 草稿报告 {id, status, why?, item?, notes, overlay?}。status：draft／stale／skip。"""
    from . import seg_pin as SP
    seg = v.get("seg") or {}
    if store is None:
        from ._cv import ProductStore
        store = ProductStore()
    vol = vote_vol(v, getattr(store, "root", None))
    m = A_RE.match(str(v.get("_bt_a") or v.get("a") or ""))
    rep: dict = {"vol": vol, "a": v.get("a"), "u": v.get("u"), "item": v.get("item"), "voter_role": v.get("role"), "notes": []}
    err = seg_shape_error(seg)
    if err:
        return {**rep, "status": "skip", "why": f"形状不合法：{err}"}
    if not m or not vol:
        return {**rep, "status": "skip", "why": "没有册或格位"}
    if m.group(5):
        return {**rep, "status": "skip", "why": "叠格（.n）不收切分调整"}
    page, col, slot, sub = int(m.group(1)), int(m.group(2)), int(m.group(3)), (m.group(4) or None)
    from ._cv import page_key
    from ._cv import steps as _s  # noqa: F401
    from ._cv import page_cells_sha
    from .formats.cut_lines import page_mappers
    st = store
    try:
        cur = page_cells_sha(vol, page, st)
    except Exception:  # noqa: BLE001
        cur = None
    rep["cells_sha"] = {"vote": seg.get("cells_sha"), "now": cur, "state": sha_state(seg, cur)}
    if rep["cells_sha"]["state"] == "stale":
        return {**rep, "status": "stale", "why": "票之后这页重切过：框对不上现行切分，只列出、不出稿"}
    mappers, pw = page_mappers(st, vol, page_key(page))
    mp = mappers.get(col)
    if mp is None or pw is None:
        return {**rep, "status": "skip", "why": "本机没有这一列的列窗（先 products pack fetch）"}
    if int(pw) != int(round(float(seg["wh"][0]))):
        rep["notes"].append(f"页宽 {pw} 与票上 wh {seg['wh'][0]} 不同：按票上坐标原样换算，请看叠框图核")
    try:
        d, prev = SP.draft_from_data(vol, page, col, store=st)
    except SP.PinError as e:
        return {**rep, "status": "skip", "why": str(e)}
    me = next((c for c in d.cells if int(c["slot"]) == slot and (c.get("sub") or None) == sub), None)
    if me is None:
        return {**rep, "status": "skip", "why": f"起稿（{d.source}）里没有第 {slot}{sub or ''} 格：格号与网页对不上（备选切法／重切），请人看"}
    guess = ((me["x0"] + me["x1"]) / 2, (me["y0"] + me["y1"]) / 2)
    box = seg_to_col(seg, mp, int(pw), guess)
    if box is None:
        return {**rep, "status": "skip", "why": "页坐标换不回列图（映射不收敛）"}
    before = [dict(c) for c in d.cells]
    try:
        cells, notes = apply_to_cells(d.cells, slot, sub, box)
    except KeyError as e:
        return {**rep, "status": "skip", "why": str(e)}
    errs, warns = SP.lint_cells(cells)
    d.cells = cells
    rep["notes"] += notes + [f"折线（列图）上 {box['top']}，下 {box['bottom']}：manual-cells 只收矩形，取平均 y；折线留在事件 payload.seg"]
    if warns:
        rep["notes"] += [f"提示：{w}" for w in warns]
    if errs:
        return {**rep, "status": "skip", "why": "草稿格式不过：" + "；".join(errs)}
    why = f"网站调整切分（{v.get('role') or '本人'}票，条目 {v.get('item')}）"
    rep["pin"] = SP.make_item(d, why, prev)
    rep["from"] = d.source
    if overlay_dir is not None:
        p = SP.overlay(d, before, overlay_dir / f"{vol}_{page}_{col}.png")
        if p is not None:
            rep["overlay"] = str(p)
    return {**rep, "status": "draft"}


def landable(v: dict) -> bool:
    """与选字同一权限（Sheldon 12-29）：能直接落字的票（`voter.may_land`）或 editor 确认过的读者票。"""
    from .voter import may_land
    td = v.get("_td") if isinstance(v.get("_td"), dict) else {}
    return bool(may_land(v) or td.get("confirmed"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m guji_manager.seg_land", description="网站调整切分票 → 整列钉草稿＋叠框图（不写钉）")
    ap.add_argument("--votes", required=True, help="票 jsonl（每行一张，含 seg、a、_vol／book）")
    ap.add_argument("--out", required=True, help="输出目录：drafts.jsonl、report.md、overlay/*.png")
    ap.add_argument("--book", default="", help="只看这一册")
    ap.add_argument("--all", action="store_true", help="不按落字权限过滤（缺省只收能落字的票）")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from ._cv import ProductStore
    root = ProductStore().root
    votes = [json.loads(l) for l in Path(a.votes).read_text(encoding="utf-8").splitlines() if l.strip()]
    votes = [v for v in votes if isinstance(v.get("seg"), dict) and (not a.book or vote_vol(v, root) == a.book)]
    reps = []
    for v in votes:
        if not a.all and not landable(v):
            reps.append({"vol": vote_vol(v, root), "a": v.get("a"), "status": "skip", "why": "读者票未确认（与选字同一权限）"})
            continue
        try:
            reps.append(draft_for_vote(v, overlay_dir=out / "overlay"))
        except Exception as e:  # noqa: BLE001 —— 一张票出错不挡别的
            reps.append({"vol": vote_vol(v, root), "a": v.get("a"), "status": "skip", "why": f"出错：{e}"})
    with open(out / "drafts.jsonl", "w", encoding="utf-8") as f:
        for r in reps:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    lines = ["# 网站调整切分 → 整列钉草稿", "", f"共 {len(reps)} 张票：" + "，".join(f"{k} {sum(1 for r in reps if r['status'] == k)}" for k in ("draft", "stale", "skip")), ""]
    for r in reps:
        lines.append(f"- {r.get('vol')} {r.get('a')}：{r['status']}" + (f"（{r['why']}）" if r.get("why") else "")
                     + (f"，叠框图 {r['overlay']}" if r.get("overlay") else ""))
        for n in r.get("notes") or []:
            lines.append(f"  - {n}")
    lines += ["", "草稿只出不写：看过叠框图，用 `guji seg pin <册:页:列> --move …` 或照 drafts.jsonl 的 pin 写钉，再走 seg_pins_check → db sync → 交单 --from row_segment。"]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(reps)} 张票，草稿 {sum(1 for r in reps if r['status'] == 'draft')}；见 {out / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

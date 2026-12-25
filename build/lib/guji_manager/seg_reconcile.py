"""`guji seg reconcile`：待审里的切分类条目 ↔ `guji seg check` 列清单，按列对账（Agent 12-15，切分检测梯子 L2）。

两边各看一半：待审是下游看到的症状，seg check 是上游几何判据。对账出三张表：

- 盲区：待审标了切分类原因（seg_defect／seg_page_unaligned／seg_col_unaligned／col_width_out_of_band），
  seg check 却没把这一列当结构问题（没记录、公用清格、对位）。要么 seg check 少了判据（回灌尺子 `seg ruler`），
  要么待审标签不是几何原因（证人 hold、降级残留，见 `待审原因码`）；看图分清。
- 放行漏：seg check 报了结构问题（需钉子、格号不符、版式不符、钉子未生效、cv丢笔），该列却没有任何待审条目。
  可能是 seg check 误报，也可能是真切坏被放行了；按册随机抽看图定查准。
- 别的原因压着：seg check 报结构问题，该列有待审但不是切分类原因（多是 ref_ocr_diff 等）。切坏格被写成字问题。

只读列清单与待审，不动产物。列清单是 `guji seg check` 输出目录里的 `列清单.tsv`。
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

SEG_REASONS = {"seg_defect", "seg_page_unaligned", "seg_col_unaligned", "col_width_out_of_band"}
STRUCT = {"需钉子", "格号不符", "版式不符", "钉子未生效", "cv丢笔"}
NOT_STRUCT = {"公用清格", "对位（○）"}


def load_pending(path: str | Path) -> list[dict]:
    """`guji pending ls <册> --json --state open` 的输出（前面有提示行也行）。"""
    t = Path(path).read_text(encoding="utf-8")
    return json.loads(t[t.index("["):])


def reconcile(vol: str, items: list[dict], rows: list[dict]) -> dict:
    allp: dict = defaultdict(list)
    seg: dict = defaultdict(list)
    for it in items:
        parts = str(it.get("cell", "")).split(":")
        if len(parts) < 3:
            continue
        key = (int(parts[0]), int(parts[1]))
        r = (it.get("doc") or {}).get("pending_reason") or ""
        allp[key].append(r)
        if r in SEG_REASONS:
            seg[key].append((r, parts[2], (it.get("doc") or {}).get("pending_reason_cause") or ""))
    chk = {}
    for r in rows:
        v, pg, col = r["列"].split(":")
        chk[(int(pg), int(col))] = r
    blind = [k for k in seg if k not in chk or chk[k]["处置"] in NOT_STRUCT]
    leaked = [k for k, r in chk.items() if r["处置"] in STRUCT and k not in allp]
    masked = [k for k, r in chk.items() if r["处置"] in STRUCT and k in allp and k not in seg]
    return {"vol": vol, "chk": chk, "allp": allp, "seg": seg, "blind": sorted(blind),
            "leaked": sorted(leaked), "masked": sorted(masked),
            "n_struct": sum(1 for r in chk.values() if r["处置"] in STRUCT)}


def write(res: dict, out: Path) -> str:
    out.mkdir(parents=True, exist_ok=True)
    v, chk, allp, seg = res["vol"], res["chk"], res["allp"], res["seg"]

    def w(name: str, keys, extra) -> None:
        with (out / name).open("w", encoding="utf-8") as f:
            f.write("册\t页\t列\t说明\n")
            for k in keys:
                f.write(f"{v}\t{k[0]}\t{k[1]}\t{extra(k)}\n")

    w("对账-盲区.tsv", res["blind"], lambda k: "；".join(sorted({f"{r}({c})" if c else r for r, _, c in seg[k]}))
      + "｜seg check：" + (chk[k]["处置"] + " " + chk[k]["各项"][:60] if k in chk else "无记录"))
    w("对账-放行漏.tsv", res["leaked"], lambda k: chk[k]["处置"] + " " + chk[k]["各项"][:80])
    w("对账-别的原因压着.tsv", res["masked"], lambda k: chk[k]["处置"] + "｜待审：" + ",".join(sorted({x for x in allp[k] if x})))
    ns = sum(len(x) for x in seg.values())
    return (f"册{v}：待审 {sum(len(x) for x in allp.values())} 格，切分类 {ns} 格／{len(seg)} 列；seg check 结构列 {res['n_struct']}\n"
            f"  盲区（待审标切分类、seg check 未报结构）：{len(res['blind'])} 列\n"
            f"  放行漏（seg check 报结构、该列无任何待审）：{len(res['leaked'])} 列\n"
            f"  别的原因压着（seg check 报结构、该列待审非切分类）：{len(res['masked'])} 列\n"
            f"  明细：{out}/对账-*.tsv")


def run(vol: str, pending_json: str | Path, check_dir: str | Path, out: str | Path | None = None) -> str:
    cd = Path(check_dir)
    with (cd / "列清单.tsv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    return write(reconcile(vol, load_pending(pending_json), rows), Path(out) if out else cd)

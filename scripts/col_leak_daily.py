#!/usr/bin/env python3
"""每天跑一遍「有墨 0 格列」自检（图像侧）：对每册 main 包取定字层＋列窗口＋印，对照原图，出 GM3 §5.2 metrics jsonl（CV2，12-22）。

与 `cut_health_daily.py`（纯 JSON、不看图）并存对照：那边的 ZERO_CELL_COLS 是「n_cells＝0 的列」，这边的 UNCOVERED_INK_COLS 是
「0 格而原图有正文量级的墨」；整列漏切全部只告警。判据与阈值见 `guji_manager/col_leak.py`、阈值表 `config/cut_conservation.json`。

用法（要先 eval "$(python3 guji-dev-secret/gsecrets.py export)"，书仓已 `guji db pull -w . --no-rebuild --no-glyph`）：
  python3 scripts/col_leak_daily.py --repo /path/书仓 --book-id 988g89tszv --vols 01,02,… --out metrics/2026-12-22.jsonl [--tsv 明细.tsv]
每册：取包约 4 秒、拉原图约 2 秒、扫约 10 秒；一次一册、不并发；扫完删包和原图。没取到包发 PACK_MISSING，没读到原图的图像侧指标发 null＋MISSING（不写 0）。
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from guji_manager import col_leak as CL  # noqa: E402
from guji_manager.ops import cut_health as CH  # noqa: E402

STEPS = "border_detect,border_detect_gate,column_warp,column_crop,column_geometry,char_decide,seed_admit,seal_detect,row_segment"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--book-id", required=True)
    ap.add_argument("--vols", required=True, help="册号，逗号分隔（两位）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tsv", help="把被报的列逐行写到这里（页、列、原因、墨…）")
    ap.add_argument("--thresholds", help="阈值表 json，缺省包内 config/cut_conservation.json")
    a = ap.parse_args()
    thr = CL.load_thresholds(a.thresholds)
    try:
        from guji_manager.pending_stats import load_nonbody
        nb_all = load_nonbody(a.book_id)
    except Exception as e:  # noqa: BLE001 —— 读不到中心库就不扣声明的非正文页（报得多，不是少）
        print(f"（没读到册配置的非正文页：{type(e).__name__}，不扣）", file=sys.stderr)
        nb_all = {}
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    tsv = open(a.tsv, "a", encoding="utf-8") if a.tsv else None
    bad = 0
    with open(a.out, "a", encoding="utf-8") as f:
        for v in a.vols.split(","):
            tmp = tempfile.mkdtemp(prefix="colleak_")
            raw = Path(a.repo) / "data_full" / v
            had_raw = raw.exists()          # 原来就有的原图不删，只删这次拉的
            try:
                r = subprocess.run(["guji", "products", "pack", "fetch", v, "-w", a.repo, "--to", tmp, "--steps", STEPS],
                                   capture_output=True, text=True)
                vd = Path(tmp) / v
                if r.returncode or not vd.is_dir():
                    print(f"✗ {v}: 取包失败 {r.stderr.strip()[-80:]}", file=sys.stderr)
                    f.write(json.dumps(CH.missing_line(a.book_id, v, ts, r.stderr.strip()[-120:] or "无产物", src="col_leak@v1"), ensure_ascii=False) + "\n")
                    bad += 1
                    continue
                subprocess.run(["guji", "source", "pull", v, "-w", a.repo], capture_output=True, text=True)

                from guji_manager import faint_read as FR
                _fy = next((y for y in (Path(a.repo) / "books" / f"{v}.yaml", Path(a.repo) / "books" / f"{int(v)}.yaml") if y.exists()), None)
                _fcfg = FR.faint_cfg(_fy)      # 册配置 faint_binarize 点名的淡印页：转黑白，与 cv 同口径

                def get(p, _raw=raw, _fcfg=_fcfg):
                    fp = _raw / f"{p}.png"
                    if not fp.exists():
                        return None
                    from PIL import Image
                    return FR.apply(Image.open(fp), p, _fcfg)

                res = CL.check_pack(vd, get, nb_all.get(str(int(v)), {}), thr, book_id=a.book_id)
                for line in CL.metric_lines(a.book_id, v, res, ts, pack_label="main"):
                    f.write(json.dumps(line, ensure_ascii=False) + "\n")
                if tsv:
                    for x in res["uncovered_cols"]:
                        tsv.write("\t".join(map(str, [a.book_id, v, x["页"], x["列"], x["原因"], x["类型"], x["墨"]])) + "\n")
                    for x in res.get("col_miss_pages", []):
                        tsv.write("\t".join(map(str, [a.book_id, v, x["页"], "整列漏切" + x["类"], "col_miss", x["缺列x"], x["墨"]])) + "\n")
                print(v, f"页{res['checked_pages']}（读图{res['ink_pages']}）有墨0格列 {len(res['uncovered_cols'])}、中间空洞列 {len(res['interior_zero_cols'])}")
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
                if not had_raw:
                    shutil.rmtree(raw, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

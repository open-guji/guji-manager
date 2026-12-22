#!/usr/bin/env python3
"""每天跑一遍 cut-health：对每册 main 包取 row_segment＋border_detect_gate，出 GM3 §5.2 metrics jsonl（CV2，12-22）。

用法（要先 eval "$(python3 guji-dev-secret/gsecrets.py export)"，书仓已 `guji db pull -w . --no-rebuild --no-glyph`）：
  python3 scripts/cut_health_daily.py --repo /path/书仓 --book-id 988g44mdch --vols 01,02,… --out metrics/2026-12-22.jsonl
不给 --vols 就取工作区里册配置的全部册。三书 103 册约 40 分钟（每册取包约 4 秒＋秒级统计）；一次一册、不并发。
推到 ai-team `domain/CV/A22/metrics/YYYY-MM-DD.jsonl` 由调用方做（按 GM3 §5.2：不放令牌、不放原图路径）。
"""
import argparse, json, shutil, subprocess, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from guji_manager.ops import cut_health as CH  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--book-id", required=True)
    ap.add_argument("--vols")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    vols = a.vols.split(",") if a.vols else sorted(p.stem for p in (Path(a.repo) / "开书包" / "books").glob("*.yaml"))
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    bad = 0
    with open(a.out, "a", encoding="utf-8") as f:
        for v in vols:
            tmp = tempfile.mkdtemp(prefix="cuth_")
            try:
                r = subprocess.run(["guji", "products", "pack", "fetch", v, "-w", a.repo, "--to", tmp, "--steps",
                                    "row_segment,border_detect_gate"], capture_output=True, text=True)
                vd = next(Path(tmp).iterdir(), None)
                if r.returncode or vd is None:
                    print(f"✗ {v}: 取包失败 {r.stderr.strip()[-80:]}", file=sys.stderr)
                    f.write(json.dumps(CH.missing_line(a.book_id, v, ts, r.stderr.strip()[-120:] or "无产物", window="pack:main"), ensure_ascii=False) + "\n")
                    bad += 1
                    continue
                sc = CH.scan_vol(vd)
                for line in CH.metric_lines(a.book_id, v, sc, ts, window="pack:main"):
                    f.write(json.dumps(line, ensure_ascii=False) + "\n")
                ev = CH.evaluate(sc["metrics"])
                print(v, {k: x for k, x in ev.items() if x in ("WARN", "BLOCK", "MISSING")} or "OK")
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

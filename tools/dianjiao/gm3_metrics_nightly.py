"""gm3_metrics 每晚入口（只读）：按 seq 增量把各书 AI 放行事件拉到本机 → 调 gm3_metrics 出指标 → 写当天 jsonl。

- 取数：DecisionsClient.rows_page(level="ai")，按书一次一本、串行、页间停 1 秒；每书把 next_seq 记在 state/<ws>.seq，事件追加到 state/<ws>.jsonl
  （第二次起只拉新增）。不用 LIKE，不逐格查，不碰 pending_items。
- 出文件：<out-dir>/YYYY-MM-DD.jsonl（日期＝洛杉矶日期）。**不静默**：不管成败都写文件，第一行恒为
  FLEET.ALL.ALL.GM3L.RUN_STATUS（1＝全书成功，0＝有书失败，detail.failed 列书与原因；quality BAD 表示整次没出结果）；
  任何失败进程退出码 1。没出当天文件本身也是信号：scada 看 RUN_STATUS 的 ts 超过 26 小时就报。
- 只出不需要书仓的指标：放行字不在候选、刻形字对、AI_CONSUMED_NULL、（有 --void-archive 时）撤回率、基准年龄（--gates）。
  落地漏落（LAND_*）要 book-text 现字索引或 GM2 的 ai-gap，等 GM2 的落地索引生成器后接入（--ai-gap／--landed 透传）。
- 推送：本脚本不推 git；由执行机任务／CI 在跑完后把文件 commit 到 ai-team main（只 add 自己的文件，先 pull --rebase）。
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gm3_metrics as gm  # noqa: E402

DEFAULT_WS = ["988g25ri0x", "988g44mdch", "988g89tszv", "995ejelvk0", "99k3i35yww", "988mhdsvsz", "988g3f0wsu", "96mid1ogzk"]


def pull_ws(client, ws: str, state: Path, sleep_s: float = 1.0, max_pages: int = 200) -> tuple[int, int]:
    """增量拉一本书的 AI 事件，返回 (新增行数, 当前 next_seq)。"""
    seq_f, rows_f = state / f"{ws}.seq", state / f"{ws}.jsonl"
    seq = int(seq_f.read_text()) if seq_f.exists() else 0
    n = 0
    with rows_f.open("a", encoding="utf-8") as fo:
        for _ in range(max_pages):
            rows, nxt, more = client.rows_page(ws, since_seq=seq, level="ai")
            for r in rows:
                fo.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += len(rows)
            seq = max(seq, nxt)
            seq_f.write_text(str(seq))  # 每页落一次，中途断了下次接着拉
            if not more:
                break
            time.sleep(sleep_s)
        else:
            raise RuntimeError(f"{ws}: 超过 {max_pages} 页还有更多（停在 seq {seq}，下次接着拉）")
    return n, seq


def carve_for(specs: list[str], ws: str) -> str | None:
    """该书用哪张刻形表；没有就 None（不能拿别的书的表来算）。"""
    for sp in specs or []:
        if "=" in sp:
            w, _, path = sp.partition("=")
            if w == ws:
                return path
        elif ws == "995ejelvk0":
            return sp
    return None


def fetch_book_config(ws: str, state: Path) -> str | None:
    """只读拉该书的书层配置（config/book_defaults.yaml、books/*.yaml，约 4 秒、几百 KB）到数据目录，返回数据目录；拉不到返回 None。"""
    import os
    import subprocess
    wsd = state / "ws" / ws
    wsd.mkdir(parents=True, exist_ok=True)
    (wsd / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
    r = subprocess.run(["guji", "db", "pull", "-w", str(wsd), "--only", "config/book_defaults.yaml", "config/codepoints.yaml", "books/"],
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(f"拉书层配置失败 rc={r.returncode}: {(r.stderr or r.stdout)[-200:]}")
    home = Path(os.environ.get("GUJI_DATA_HOME", str(Path.home() / ".guji-data")))
    d = home / "main" / ws
    return str(d) if d.is_dir() else None


def la_date(now: datetime) -> str:
    return (now.astimezone(timezone.utc) - timedelta(hours=8)).strftime("%Y-%m-%d")  # 洛杉矶标准时间（冬令）；夏令差 1 小时可忽略


def run(a, client=None) -> int:
    now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else datetime.now(timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    state = Path(a.state_dir)
    state.mkdir(parents=True, exist_ok=True)
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows_out: list[dict] = []
    failed: dict[str, str] = {}
    pulled: dict[str, int] = {}
    if client is None and not a.no_pull:
        try:
            from guji_manager.decisions_client import DecisionsClient
            client = DecisionsClient()
        except BaseException as e:  # 含 SystemExit（没令牌）
            failed["*"] = f"连中心库失败：{e}"
    for ws in a.ws:
        if "*" in failed:
            break
        try:
            if not a.no_pull:
                pulled[ws], _ = pull_ws(client, ws, state, a.sleep)
            ev = state / f"{ws}.jsonl"
            if not ev.exists():
                raise RuntimeError("本机没有事件文件")
            with tempfile.TemporaryDirectory() as td:
                o = Path(td) / "o.jsonl"
                argv = ["--ws", ws, "--events", str(ev), "--out", str(o), "--now", ts]
                if a.book_config and not a.no_pull:
                    cd = fetch_book_config(ws, state)
                    if cd:
                        argv += ["--carve-from-config", cd, "--norm-dir", cd]
                else:
                    tsv = carve_for(a.carve_tsv, ws)
                    if tsv:
                        argv += ["--carve-tsv", tsv]
                if a.void_archive:
                    argv += ["--void-archive", a.void_archive]
                gm.main(argv)
                rows_out += [json.loads(x) for x in o.read_text(encoding="utf-8").splitlines() if x.strip()]
        except BaseException as e:
            if isinstance(e, KeyboardInterrupt):
                raise
            failed[ws] = f"{type(e).__name__}: {e}"[:300]
    if a.snapshot and not a.active:
        try:
            sm = json.loads(Path(a.snapshot).read_text(encoding="utf-8")).get("series_matrix") or []
            a.active = ",".join(x["series_id"] for x in sm if (x.get("active_vols") or 0) > 0)
        except Exception as e:
            failed["snapshot"] = f"{type(e).__name__}: {e}"[:300]
    if a.gates:
        try:
            with tempfile.TemporaryDirectory() as td:
                o = Path(td) / "o.jsonl"
                argv = ["--gates", a.gates, "--out", str(o), "--now", ts]
                if a.active:
                    argv += ["--active", a.active]
                gm.main(argv)
                rows_out += [json.loads(x) for x in o.read_text(encoding="utf-8").splitlines() if x.strip()]
        except BaseException as e:
            failed["bench"] = f"{type(e).__name__}: {e}"[:300]
    ok = not failed
    status = {"ts": ts, "tag": "FLEET.ALL.ALL.GM3L.RUN_STATUS", "value": 1 if ok else 0, "n": len(a.ws),
              "window": f"day:{la_date(now)}", "unit": "count", "quality": "GOOD" if ok else "BAD", "src": gm.SRC + "+nightly",
              "detail": {"failed": failed, "pulled": pulled, "rows": len(rows_out)}}
    path = out_dir / f"{la_date(now)}.jsonl"
    if not ok and path.exists():  # 同一天已有成功的完整文件，别拿失败的覆盖它；失败另存 .failed.jsonl（退出码仍是 1）
        try:
            if json.loads(path.read_text(encoding="utf-8").splitlines()[0]).get("value") == 1:
                path = out_dir / f"{la_date(now)}.failed.jsonl"
        except Exception:
            pass
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [status] + rows_out), encoding="utf-8")
    print(f"{'✓' if ok else '✗'} {path}：{len(rows_out)} 行；失败 {failed or '无'}", file=sys.stderr)
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="gm3_metrics 每晚入口（只读，增量拉事件，不静默）")
    ap.add_argument("--ws", nargs="*", default=DEFAULT_WS)
    ap.add_argument("--state-dir", required=True, help="本机增量状态目录（每书 .seq／.jsonl）")
    ap.add_argument("--out-dir", required=True, help="输出目录（ai-team 的 domain/GM/GM3/metrics）")
    ap.add_argument("--carve-tsv", action="append", default=[],
                    help="刻形字对表，可多次：WS=路径（只用于该书）；不带 WS= 的路径只用于全唐文 995ejelvk0（现只有它有表）。没有表的书出 CARVE_TABLE_ROWS=-1（无数据），不出刻形命中率行，绝不写 0")
    ap.add_argument("--book-config", action="store_true", default=True,
                    help="（缺省开）刻形表和放行闸同一来源：拉每本书的书层配置，用 collect.carve_pairs_env；此时 --carve-tsv 不用")
    ap.add_argument("--no-book-config", dest="book_config", action="store_false")
    ap.add_argument("--void-archive")
    ap.add_argument("--gates", help="scada gates.json（先用 curl 取到本机）")
    ap.add_argument("--active", help="活跃书 id，逗号分隔（配 --gates；也可用 --snapshot 自动取）")
    ap.add_argument("--snapshot", help="scada snapshot.json：自动取活跃书（series_matrix.active_vols>0）")
    ap.add_argument("--sleep", type=float, default=1.0, help="页间停几秒")
    ap.add_argument("--no-pull", action="store_true", help="不连库，只用本机已有事件文件（测试）")
    ap.add_argument("--now")
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""cv 发版护栏自动化（用户 12-01 同意、CV0 定口径；GM2 维护）。由 .github/workflows/cv-guard-auto.yml 定时跑，不用 AI。

每轮（tick）做的事，状态存在 `--state` 目录（workflow 里是本仓 guard-auto 分支的检出，跑完提交回去）。
**护栏不挡发版**（用户 12-01 定）：rc 上只跑 manager 全套，绿了就可打 tag；护栏整轮在 tag 之后跑，有回归走下一个 PATCH。
**只有升 MINOR 的版（X.Y.0）跑护栏、分析、升基线；PATCH 版（X.Y.Z，Z>0）不跑护栏**（用户 12-01 定），rc 全套照跑。
1. `git ls-remote` 看 cv 的 rc/vX.Y.Z 头和 vX.Y.Z tag（只看 ≥ `--since` 的版本）。
2. 还没打 tag 的 rc：头稳定 `--stable-min` 分钟后在 rc 头配本仓 manager 跑真全套，结果 send.py 发 CV0（绿＝可打 tag）。
   rc 换头就在新头上重跑。
3. 新 MINOR tag（X.Y.0）：在 tag 提交上 `guji bench guard --job --heavy` 交整轮（金标钉交单时测试集仓 HEAD）。
4. 交了的轮：`guard --collect`；跑齐后出总表初稿＋逐单判定，按 CV0 口径认「同前已知」（同 bench＋书＋状态＋五类＋原因类，
   上一轮或 known.json），报告 send.py 发 CV0：有新不过就列单号，请看是不是 cv 引起、要不要下一个 PATCH 修。
5. 出了报告的轮：`guji bench baseline --promote vX.Y.Z --auto`：持平或变好的自动升基线，
   其余（变差没越线、金标变化、口径变了、已知不升清单 no_promote.json 里的…）发 GM2 出卡给用户点。

本地试：`python scripts/cv_guard_auto.py tick --state /tmp/st --cv ~/open-guji-cv --dry-run`（只打印要做什么，不交单、不发消息）。
把手动交的一轮接进来：`python scripts/cv_guard_auto.py adopt --state … --ver 0.10.14 --manifest <清单> --head <rc 头>`。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess as sp
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

CV_URL = os.environ.get("GUJI_CV_GIT_URL", "https://github.com/open-guji/open-guji-cv.git")
MANAGER_URL = os.environ.get("GUJI_MANAGER_GIT_URL", "https://github.com/open-guji/guji-manager.git")
RELAY_URL = os.environ.get("CLAUDE_RELAY_URL", "https://relay.open-guji.com/send/send-to-roster")
STATE_WEB = os.environ.get("GUARD_STATE_WEB", "https://github.com/open-guji/guji-manager/blob/guard-auto")
VER = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def vkey(v: str) -> tuple[int, int, int]:
    m = VER.match(v)
    if not m:
        raise ValueError(v)
    return tuple(int(x) for x in m.groups())  # type: ignore[return-value]


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def age_min(ts: str) -> float:
    t = dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    return (dt.datetime.now(dt.timezone.utc) - t).total_seconds() / 60


def run(cmd: list[str], cwd=None, timeout=None, check=False, env=None) -> sp.CompletedProcess:
    print("$ " + " ".join(map(str, cmd)), flush=True)
    r = sp.run(cmd, cwd=cwd, timeout=timeout, text=True, capture_output=True, env=env)
    out = (r.stdout or "") + (r.stderr or "")
    print(out[-6000:], flush=True)
    if check and r.returncode != 0:
        raise SystemExit(f"命令失败（{r.returncode}）：{' '.join(map(str, cmd))}")
    return r


# ------------------------------------------------------------------ 远端
def parse_ls_remote(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """→ ({版本: rc 头}, {版本: tag 指向的提交})。"""
    rc, tags, raw = {}, {}, {}
    for line in text.splitlines():
        if "\t" not in line:
            continue
        sha, ref = line.split("\t", 1)
        if ref.startswith("refs/heads/rc/"):
            v = ref[len("refs/heads/rc/"):].lstrip("v")
            if VER.match(v):
                rc[v] = sha
        elif ref.startswith("refs/tags/v"):
            name = ref[len("refs/tags/v"):]
            peeled = name.endswith("^{}")
            name = name[:-3] if peeled else name
            if VER.match(name):
                if peeled or name not in raw:
                    raw[name] = sha
    tags.update(raw)
    return rc, tags


def remote() -> tuple[dict[str, str], dict[str, str]]:
    r = run(["git", "ls-remote", CV_URL, "refs/heads/rc/*", "refs/tags/v*"], timeout=120, check=True)
    return parse_ls_remote(r.stdout)


def latest_manager_tag() -> str | None:
    r = run(["git", "ls-remote", "--tags", MANAGER_URL, "refs/tags/v*"], timeout=120)
    vs = [ref.rsplit("/", 1)[-1].lstrip("v").replace("^{}", "") for _, ref in
          (ln.split("\t", 1) for ln in r.stdout.splitlines() if "\t" in ln)]
    vs = [v for v in vs if VER.match(v)]
    return max(vs, key=vkey) if vs else None


def cv_checkout(cv: Path, sha: str, install: bool = True) -> None:
    run(["git", "fetch", "-q", "--depth", "1", "origin", sha], cwd=cv, timeout=600, check=True)
    run(["git", "checkout", "-q", "--detach", sha], cwd=cv, check=True)
    if install:
        run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "-e", str(cv)], timeout=600, check=True)


def tree_of(cv: Path, ref: str) -> str | None:
    r = sp.run(["git", "rev-parse", f"{ref}^{{tree}}"], cwd=cv, text=True, capture_output=True)
    if r.returncode != 0:
        sp.run(["git", "fetch", "-q", "--depth", "1", "origin", ref], cwd=cv, capture_output=True, timeout=600)
        r = sp.run(["git", "rev-parse", f"{ref}^{{tree}}"], cwd=cv, text=True, capture_output=True)
    return r.stdout.strip() if r.returncode == 0 else None


# ------------------------------------------------------------------ 状态
class State:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.f = root / "state.json"
        self.d = json.loads(self.f.read_text(encoding="utf-8")) if self.f.exists() else {"rounds": {}}

    def save(self) -> None:
        self.f.write_text(json.dumps(self.d, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    def round(self, ver: str) -> dict | None:
        return self.d["rounds"].get(ver)

    def list_json(self, name: str) -> list[dict]:
        p = self.root / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []

    def rdir(self, ver: str) -> Path:
        p = self.root / "rounds" / ver
        p.mkdir(parents=True, exist_ok=True)
        return p

    def prev_judged(self, ver: str) -> tuple[str | None, list[dict]]:
        """比 `ver` 低、已出结论的最近一轮的逐单判定。"""
        cands = [v for v, r in self.d["rounds"].items() if vkey(v) < vkey(ver) and r.get("verdict") and r.get("judged")]
        if not cands:
            return None, []
        v = max(cands, key=vkey)
        p = self.root / self.d["rounds"][v]["judged"]
        return v, (json.loads(p.read_text(encoding="utf-8")) if p.exists() else [])


# ------------------------------------------------------------------ 通知
def notify(to: str, msg: str, dry: bool) -> None:
    tok = os.environ.get("CLAUDE_RELAY_TOKEN")
    if dry or not tok:
        print(f"[{'只看' if dry else '没有 CLAUDE_RELAY_TOKEN，不发'}] → {to}：\n{msg}\n", flush=True)
        return
    body = json.dumps({"to": to, "message": msg}).encode("utf-8")
    req = urllib.request.Request(RELAY_URL, data=body, method="POST", headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {tok}", "User-Agent": "guji-guard-auto/1.0"})
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=400) as r:
                print(f"已发 {to}：HTTP {r.status}", flush=True)
                return
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"发 {to} 失败（{e}），{30 * (i + 1)}s 后重试", flush=True)
            time.sleep(30 * (i + 1))
    raise SystemExit(f"发 {to} 三次都失败")


def web(state: State, p: Path | str) -> str:
    rel = Path(p).resolve().relative_to(state.root.resolve()).as_posix() if Path(p).is_absolute() else str(p)
    return f"{STATE_WEB}/{rel}"


# ------------------------------------------------------------------ 全套
def run_suite(manager: Path, cv: Path, out: Path) -> dict:
    """在当前检出的 cv 上跑 manager 真全套（不加 --cv-core），→ {passed, failed, errors, skipped}。"""
    link = manager / "_cv"
    if not link.exists():
        link.symlink_to(cv.resolve())
    xml = out.with_suffix(".xml")
    run([sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider", "-n", "auto", f"--junitxml={xml}"],
        cwd=manager, timeout=3600, env={**os.environ, "GUJI_FETCH_MIN_FREE_GB": "1"})
    return suite_counts(xml)


def suite_counts(xml: Path) -> dict:
    if not xml.exists():
        return {"passed": 0, "failed": 0, "errors": 1, "skipped": 0, "note": "没有出 junit 结果（跑崩）"}
    root = ET.parse(xml).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    t = sum(int(s.get("tests", 0)) for s in suites)
    f = sum(int(s.get("failures", 0)) for s in suites)
    e = sum(int(s.get("errors", 0)) for s in suites)
    k = sum(int(s.get("skipped", 0)) for s in suites)
    failed = [f"{c.get('classname')}::{c.get('name')}" for c in root.iter("testcase")
              if c.find("failure") is not None or c.find("error") is not None]
    return {"passed": t - f - e - k, "failed": f, "errors": e, "skipped": k, "failed_names": failed[:20]}


# ------------------------------------------------------------------ 各阶段
def submit(state: State, ver: str, r: dict, a) -> None:
    out = Path(a.work) / "bench-results"
    mmin = a.manager_min or latest_manager_tag()
    cmd = ["guji", "bench", "guard", "--job", "--heavy", "--cv", r["head"], "--out", str(out),
           "--why", f"自动护栏 rc/v{ver} {r['head'][:8]}"]
    if mmin:
        cmd += ["--manager-min", mmin]
    if a.dry_run:
        print(f"[只看] 会交：{' '.join(cmd)}")
        return
    before = set((out / "guard-jobs").glob("*.json")) if (out / "guard-jobs").exists() else set()
    run(cmd, timeout=3600, check=True)
    new = sorted(set((out / "guard-jobs").glob("*.json")) - before)
    if not new:
        raise SystemExit("guard --job 没写出清单")
    dst = state.rdir(ver) / f"{r['head'][:8]}-{new[-1].name}"
    shutil.copy(new[-1], dst)
    r.update(manifest=str(dst.relative_to(state.root)), submitted_at=now(), manager_min=mmin)
    print(f"清单 → {dst}")


def collect(state: State, ver: str, r: dict, a) -> None:
    man = state.root / r["manifest"]
    if a.dry_run:
        print(f"[只看] 会收：guji bench guard --collect {man}")
        return
    res = run(["guji", "bench", "guard", "--collect", str(man)], timeout=3600)
    if res.returncode == 2:
        r["last_collect"] = now()
        print(f"v{ver}：还有单没跑完")
        return
    judged = man.with_name(man.stem + "-判定.json")
    table = man.with_name(man.stem + "-总表初稿.md")
    if not judged.exists():
        r["collect_error"] = (res.stdout or "")[-500:] + (res.stderr or "")[-500:]
        print(f"v{ver}：收单没出判定（退出码 {res.returncode}），下轮再试")
        return
    rows = json.loads(judged.read_text(encoding="utf-8"))
    finish_verdict(state, ver, r, rows, table, judged, a)


def finish_verdict(state: State, ver: str, r: dict, rows: list[dict], table: Path, judged: Path, a) -> None:
    from guji_manager.bench import autoguard as AG
    pv, prev = state.prev_judged(ver)
    extra = state.list_json("known.json")
    known = AG.known_keys(prev, extra)
    v = AG.verdict(rows, known)
    stale = AG.stale_known(rows, extra)
    append_verdict(table, v, pv, stale)
    suite = r.get("suite") or {}
    suite_red = bool(suite.get("failed") or suite.get("errors"))
    r.update(judged=str(judged.relative_to(state.root)), table=str(table.relative_to(state.root)), verdict={
        "at": now(), "total": v["total"], "ok": v["ok"], "known_bad": len(v["known_bad"]),
        "new_bad": [f"{x['id']} {x['bench']}·{x['book']} {x['status']}【{x['cls']}】" for x in v["new_bad"]],
        "suite_red": suite_red, "stale_known": [f"{e['bench']}·{e['book']}" for e, _ in stale]})
    head = f"【GM2 自动护栏→CV0】cv v{ver}（{r['head'][:8]}，发版后护栏，不挡发版）："
    st = (f"manager 真全套 {suite.get('passed')} 过／{suite.get('failed', 0) + suite.get('errors', 0)} 红"
          if suite else "manager 真全套没跑")
    if not v["new_bad"] and not suite_red:
        msg = (f"{head}无新回归。护栏 {v['total']} 张：过 {v['ok']}、已知不过 {len(v['known_bad'])}"
               f"（同前，按同 bench＋书＋状态＋原因类认）；{st}。总表：{web(state, table)}")
        if stale:
            msg += f"\n可撤已知 {len(stale)} 条（本轮没对上，请确认后从 known.json 撤）：" + "、".join(
                f"{e['bench']}·{e['book']}" for e, _ in stale)
    else:
        lines = [f"{x['id']} {x['bench']}·{x['book']}：{x['status']}【{x['cls']}】{(x.get('rcls') or '')} "
                 f"{'；'.join(x.get('why') or [])[:160]}" for x in v["new_bad"][:20]]
        msg = (f"{head}有 {len(v['new_bad'])} 张新不过，请看是不是 cv 引起的、要不要下一个 PATCH 修：\n" + "\n".join(lines)
               + (f"\n另 manager 真全套红：{'、'.join(suite.get('failed_names') or [])[:400]}" if suite_red else "")
               + f"\n已知不过 {len(v['known_bad'])} 张。{st}。总表：{web(state, table)}")
    if v.get("unchecked"):
        msg += (f"\n其中 {len(v['unchecked'])} 张主指标护栏没带 --against 对照（primary_drop／flip_worse 未判，不当过）："
                + "、".join(f"{x['bench']}·{x['book']}" for x in v["unchecked"][:12]))
    notify("CV0", msg, a.dry_run)
    r["notified_at"] = now()


def append_verdict(table: Path, v: dict, prev_ver: str | None, stale: list | None = None) -> None:
    L = ["", "## 自动判定（cv_guard_auto）", "",
         f"比对上一轮：{('v' + prev_ver) if prev_ver else '无（首轮，只认 known.json）'}；「同前已知」＝同 bench＋书＋状态＋五类＋原因类（CV0 12-01）。", "",
         f"- 新不过 {len(v['new_bad'])} 张" + ("：" + "、".join(f"{x['id']} {x['bench']}·{x['book']}" for x in v["new_bad"]) if v["new_bad"] else "")]
    na = [r for r in (v.get("unchecked") or [])]
    if na:
        L += [f"- 未对照 {len(na)} 张（主指标有方向、没带 --against，primary_drop 没判，不当过）：" + "、".join(f"{x['id']} {x['bench']}·{x['book']}" for x in na)]
    if v["known_bad"]:
        L += [f"- 已知不过 {len(v['known_bad'])} 张：", ""]
        L += [f"  - {x['id']} {x['bench']}·{x['book']} {x['status']}【{x['cls']}】{x.get('rcls') or ''}：{why}"
              for x, why in v["known_bad"]]
    if stale:
        L += ["", f"## 可撤已知（{len(stale)}）", "",
              "> known.json 里本轮没对上任何不过单的条目（CV0 12-01）：CV0 确认后从清单撤。", ""]
        L += [f"- {e['bench']}·{e['book']}（{e.get('status')}【{e.get('cls')}】，负责 {e.get('owner') or '?'}）：{now}"
              for e, now in stale]
    with table.open("a", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


PRIMARY_YAML = "guards/primary.yaml"
PRIMARY_HEAD = """# 主指标绝对下限护栏（GM2 cv_guard_auto 升基线时写，CV2 12-20）：下限＝baseline−margin（比例类 margin 缺省 0.05）。
# 同 bench+ws+metric 一行，升基线覆盖。不手改；要改在 cv_guard_auto 升基线或 PR 里写理由。
guards:
"""


def write_primary_guards(ds: Path, promoted: list[dict], ver: str, dry: bool, push: bool = True) -> int:
    """自动升基线成功的单里，主指标有方向 min 的，把 {bench, ws, metric, dir: min, baseline, margin} 写进 dataset guards/primary.yaml，
    commit 并推（dataset 直接 commit，先 pull --rebase）。返回写／改的行数。"""
    import yaml
    rows: dict[tuple, dict] = {}
    f = ds / PRIMARY_YAML
    if f.exists():
        for g in (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("guards") or []:
            rows[(g["bench"], g["ws"], g["metric"])] = g
    n = 0
    for x in promoted:
        pv = x.get("primary") or {}
        if pv.get("dir") != "min" or not pv.get("name") or not isinstance(pv.get("value"), (int, float)):
            continue
        k = (x["bench"], x["book"], pv["name"])
        new = {"bench": x["bench"], "ws": x["book"], "metric": pv["name"], "dir": "min", "baseline": pv["value"],
               "margin": 0.02 if x["bench"] == "cut-2d" else 0.05, "since": f"{now()[:10]} cv v{ver}"}
        if rows.get(k) != new:
            rows[k] = new
            n += 1
    if not n or dry:
        return n
    body = PRIMARY_HEAD + "".join("  - " + json.dumps(g, ensure_ascii=False) + "\n"
                                  for _, g in sorted(rows.items()))
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(body, encoding="utf-8")
    if not push:
        return n
    run(["git", "-C", str(ds), "add", PRIMARY_YAML])
    run(["git", "-C", str(ds), "commit", "-qm",
         f"guards/primary.yaml：cv v{ver} 升基线写主指标下限 {n} 行（cv_guard_auto）\n\nCo-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"])
    run(["git", "-C", str(ds), "pull", "-q", "--rebase", "origin", "main"])
    run(["git", "-C", str(ds), "push", "-q", "origin", "HEAD"])
    return n


def promote(state: State, ver: str, r: dict, tag_sha: str, a) -> None:
    cv = Path(a.cv)
    t_tag, t_head = tree_of(cv, tag_sha), tree_of(cv, r["head"])
    if not t_tag or t_tag != t_head:
        r["promote"] = {"at": now(), "skipped": f"tag 树 {str(t_tag)[:12]} 与护栏所跑 rc 头树 {str(t_head)[:12]} 不同"}
        notify("GM2", f"【自动护栏】cv v{ver} 已发，但 tag 的树与护栏所跑 rc 头 {r['head'][:8]} 不同，没自动升基线，"
                      f"请护栏线程看（多半是打 tag 前 rc 又换了头）。", a.dry_run)
        return
    man = state.root / r["manifest"]
    out = man.with_name(man.stem + "-升基线.json")
    cmd = ["guji", "bench", "baseline", "--promote", f"v{ver}", "--from", str(man), "--auto", "--cv-repo", str(cv),
           "--promote-out", str(out)]
    hold = promote_hold_list(state)
    if hold:
        hp = state.rdir(ver) / "不升清单.json"
        hp.write_text(json.dumps(hold, ensure_ascii=False, indent=1), encoding="utf-8")
        cmd += ["--hold-list", str(hp)]
    if a.dry_run:
        cmd.append("--dry-run")
    res = run(cmd, timeout=3600)
    if res.returncode != 0 or not out.exists():
        r["promote_error"] = ((res.stdout or "") + (res.stderr or ""))[-500:]
        print(f"v{ver}：promote 出错，下轮再试")
        return
    p = json.loads(out.read_text(encoding="utf-8"))
    if a.dry_run:
        print(f"[只看] 会升 {len(p['promoted'])}、留卡 {len(p['held'])}")
        return
    r["promote"] = {"at": now(), "promoted": len(p["promoted"]), "held": len(p["held"]), "file": str(out.relative_to(state.root))}
    if True:   # 没给 --dataset（Actions 里推不了 dataset 仓）：写到状态目录 primary-guards/guards/primary.yaml，GM2 再搬进 dataset
        try:
            ds, push = (Path(a.dataset), True) if getattr(a, "dataset", None) else (state.root / "primary-guards", False)
            r["promote"]["primary_guard_rows"] = write_primary_guards(ds, p["promoted"], ver, a.dry_run, push)
        except Exception as e:  # noqa: BLE001 —— 写不上不挡升基线，下轮升基线时覆盖补写
            r["promote"]["primary_guard_error"] = f"{type(e).__name__}: {str(e)[:200]}"
    msg = f"【自动护栏】cv v{ver} 已发：自动升基线 {len(p['promoted'])} 张（持平或变好）"
    if p["held"]:
        ids = " ".join(str(h["id"]) for h in p["held"])
        lines = [f"#{h['id']} {h['bench']}·{h['book']}：{h['why']}" for h in p["held"][:30]]
        msg += (f"；{len(p['held'])} 张要用户点卡才升：\n" + "\n".join(lines)
                + f"\n用户点「升」后执行：guji bench baseline --promote v{ver} --from <清单> --only-jobs {ids}"
                  f"（清单 {web(state, man)}）")
    else:
        msg += "；没有要用户点卡的。"
    msg += f"\n明细：{web(state, out)}"
    notify("GM2", msg, a.dry_run)
    # 没升的单列进总表、随结论发 CV0（CV0 12-01）
    if r.get("table"):
        append_unpromoted(state.root / r["table"], p)
    if p["held"] or p.get("skipped"):
        notify("CV0", f"【GM2 自动护栏→CV0】cv v{ver} 升基线：自动升 {len(p['promoted'])} 张；没升 "
                      f"{len(p['held'])} 张留卡、{len(p.get('skipped') or [])} 张不升（单号与原因见总表「没升基线的单」）："
                      f"{web(state, state.root / r['table']) if r.get('table') else web(state, out)}", a.dry_run)


HOLD_RCLS = ("金标变化", "bench 缺陷", "bench缺陷")


def promote_hold_list(state: State) -> list[dict]:
    """自动升基线一律不升的（CV0 12-01）：no_promote.json 全部，加 known.json 里 status=regressed 的、
    原因类（rcls／match_rcls）为金标变化或 bench 缺陷的。"""
    from guji_manager.bench import autoguard as AG
    out = [dict(e, why=e.get("why") or "已知不升清单") for e in state.list_json("no_promote.json")]
    for e in AG.live_known(state.list_json("known.json")):
        rc = f"{e.get('rcls') or ''} {e.get('match_rcls') or ''}"
        why = ("已知 regressed" if e.get("status") == "regressed"
               else next((f"已知·{k}" for k in HOLD_RCLS if k in rc), None))
        if why:
            out.append({"bench": e.get("bench"), "book": e.get("book"), "why": why + (f"：{e['why']}" if e.get("why") else "")})
    return [e for e in out if e.get("bench") and e.get("book")]


def append_unpromoted(table: Path, p: dict) -> None:
    held, skipped = p.get("held") or [], p.get("skipped") or []
    L = ["", f"## 没升基线的单（留卡 {len(held)}、不升 {len(skipped)}；自动升 {len(p.get('promoted') or [])}）", ""]
    L += [f"- 留卡 #{h['id']} {h['bench']}·{h['book']}：{h['why']}" for h in held]
    L += [f"- 不升 {w}" for w in skipped]
    with table.open("a", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


# ------------------------------------------------------------------ 主流程
def suite_on_rc(state: State, ver: str, head: str, a) -> None:
    """rc 头稳定后跑 manager 真全套，结果发 CV0（绿＝可打 tag；护栏不挡发版，用户 12-01 定）。"""
    r = state.round(ver)
    if r is None or r.get("rc_head") != head:
        if r and r.get("rc_head"):
            print(f"v{ver}：rc 换头 {r['rc_head'][:8]} → {head[:8]}，全套重跑")
        r = state.d["rounds"].setdefault(ver, {"history": []})
        r.update(rc_head=head, seen_at=now())
        r.pop("suite", None)
        return
    if r.get("suite") or a.no_suite:
        return
    if age_min(r["seen_at"]) < a.stable_min:
        print(f"v{ver}：rc 头 {head[:8]} 才 {age_min(r['seen_at']):.0f} 分钟，等稳定")
        return
    if a.dry_run:
        print(f"[只看] v{ver}：会在 rc 头 {head[:8]} 跑 manager 全套")
        return
    cv_checkout(Path(a.cv), head)
    su = {"at": now(), "head": head, **run_suite(Path(a.manager), Path(a.cv), Path(a.work) / f"suite-{ver}")}
    r["suite"] = su
    red = su.get("failed", 0) + su.get("errors", 0)
    if red:
        msg = (f"【GM2 自动护栏→CV0】cv rc/v{ver} 头 {head[:8]}：manager 真全套 {su['passed']} 过／{red} 红，先别打 tag：\n"
               + "\n".join(su.get("failed_names") or [])[:1500])
    else:
        msg = (f"【GM2 自动护栏→CV0】cv rc/v{ver} 头 {head[:8]}：manager 真全套 {su['passed']} 过／0 红，可打 tag。"
               "护栏整轮在 tag 后自动跑（不挡发版，有回归走下一个 PATCH）。")
    notify("CV0", msg, a.dry_run)


def tick(a) -> int:
    state = State(Path(a.state))
    rc, tags = remote()
    since = vkey(a.since)
    for ver in sorted(set(rc) | set(tags), key=vkey):
        if vkey(ver) < since:
            continue
        if ver not in tags:
            suite_on_rc(state, ver, rc[ver], a)
            state.save()
            continue
        if vkey(ver)[2] != 0 and not (state.round(ver) or {}).get("manifest"):
            continue                                      # PATCH 版不跑护栏（用户 12-01 定：只在升 MINOR 时跑）
        r = state.d["rounds"].setdefault(ver, {"history": []})
        if not r.get("manifest"):
            r["head"] = tags[ver]                         # 护栏钉 tag 提交（升基线时树＝tag 树）
            if a.dry_run:
                print(f"[只看] v{ver}：会在 tag {tags[ver][:8]} 交护栏整轮")
                continue
            cv_checkout(Path(a.cv), tags[ver])
            submit(state, ver, r, a)
        elif not r.get("verdict"):
            collect(state, ver, r, a)
        if r.get("verdict") and r.get("manifest") and not r.get("promote"):
            promote(state, ver, r, tags[ver], a)
        state.save()
    state.save()
    return 0


def adopt(a) -> int:
    """把手动交的一轮清单接进来（如 v0.10.14 试跑），之后照常收单、出结论、发版后升基线。"""
    state = State(Path(a.state))
    src = Path(a.manifest)
    head = a.head or json.loads(src.read_text(encoding="utf-8")).get("cv")
    dst = state.rdir(a.ver) / f"{str(head)[:8]}-{src.name}"
    shutil.copy(src, dst)
    state.d["rounds"][a.ver] = {"head": head, "seen_at": now(), "manifest": str(dst.relative_to(state.root)),
                                "submitted_at": now(), "adopted": True, "history": []}
    if a.suite_passed is not None:
        state.d["rounds"][a.ver]["suite"] = {"at": now(), "passed": a.suite_passed, "failed": 0, "errors": 0,
                                            "skipped": 0, "note": "手动跑"}
    state.save()
    print(f"v{a.ver} 接入：{dst}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tick", help="看一轮：交单／收单／升基线")
    t.add_argument("--state", required=True, help="状态目录（guard-auto 分支检出）")
    t.add_argument("--cv", required=True, help="cv 仓检出（会切到 rc 头并 pip install -e）")
    t.add_argument("--dataset", default=None, help="open-guji-dataset 检出：自动升基线后把主指标下限写进 guards/primary.yaml 并推（不给就不写）")
    t.add_argument("--manager", default=str(Path(__file__).resolve().parents[1]), help="manager 检出（跑全套）")
    t.add_argument("--work", default=os.path.expanduser("~/guard-auto-work"))
    t.add_argument("--since", default=os.environ.get("GUARD_AUTO_SINCE", "0.10.14"), help="只管 ≥ 这版")
    t.add_argument("--stable-min", type=float, default=float(os.environ.get("GUARD_AUTO_STABLE_MIN", "20")))
    t.add_argument("--manager-min", default=None, help="单上的 manager 下限（缺省 manager 最新 tag）")
    t.add_argument("--no-suite", action="store_true", help="不跑 manager 全套")
    t.add_argument("--dry-run", action="store_true")
    d = sub.add_parser("adopt", help="接入手动交的一轮清单")
    d.add_argument("--state", required=True)
    d.add_argument("--ver", required=True)
    d.add_argument("--manifest", required=True)
    d.add_argument("--head", default=None, help="rc 头完整提交（缺省读清单里的 cv）")
    d.add_argument("--suite-passed", type=int, default=None, help="手动跑过的全套通过数")
    a = p.parse_args(argv)
    if a.cmd == "adopt":
        a.ver = a.ver.lstrip("v")
        return adopt(a)
    Path(a.work).mkdir(parents=True, exist_ok=True)
    return tick(a)


if __name__ == "__main__":
    raise SystemExit(main())

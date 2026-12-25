"""按名单把刻例图恢复成某个钉版快照（如 g24）里的原图：写前守卫＋干跑（GM2 12-22，殿本 125 条图被换错）。

背景：殿本 12-06 两批 `refresh_patches.py` 把一批刻例图换成邻格的字（ai-team
domain/CV/CV4/殿本字形库陈旧刻例-2026-12-21/刻例图被换错-根因-1222.md）。恢复不走 `glyph_refresh`（那是「新图要不要换」的守卫，
拿现库错图比会误拦），而是**按名单、按来源快照**把图换回去，并且：

- 名单文件有 sha256，进清单头；范围只限名单里的实例号，别的一概不碰。
- 缺省**只干跑**，出 `restore_plan.tsv`（每条的状态）和 `restore_plan.json`（名单 sha、库路径、中心库 rev、各状态条数）。
- 写前逐条核：现库图 sha 是名单写的「错图 sha」才换（中间被别人改过的跳过并报）；已等于来源图的算 `already`；
  来源图从 R2 取、核 sha 对得上，且与钉版清单里 patches/ 项的 sha 一致。
- 来源图自身和字标是否一致另判（同字稳定刻例 NCC，或名单里已有人看图的说明）：不一致／拿不准的列 `recheck`，**不恢复**，
  走「按现格原页图重取」那条线（那是另一张清单，经换图守卫）。
- 真写（`apply=True`，要同时给名单 sha 前缀确认）：旧图先存档（`<out>/old_png/<sha>.png`），`refresh_instance_patch`
  换图并重算派生（不动人裁、准入、字标；`updated_at` 是真实写入时间，不倒填），每条追加一行到 `restore_log.jsonl`
  （实例号、字、恢复时间、原因、来源快照、旧图 sha、新图 sha、名单 sha、写前中心库 rev）。写前看写库锁、记回滚点是执行者（ZM-切分）的事。

不写中心库：真写只改本机 glyph.db，之后走正常 `guji db push --with-glyph`。
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .glyph_ncc import ncc
from .glyph_refresh import _decode, stable_pngs

COLS = ["key", "char", "state", "klass", "cur_sha256", "src_sha256", "list_cur_sha256", "ncc_src", "ncc_cur", "n_stable",
        "roundtrip_same", "note"]
NCC_OK = 0.8             # 来源图与同字稳定刻例的最高 NCC 不低于它，且高于现库图 → 认为来源图和字标一致


def _sha(b: bytes | None) -> str:
    return hashlib.sha256(b).hexdigest() if b else ""


def read_list(path) -> tuple[list[dict], str]:
    """名单 tsv（表头含 `实例号`，可含 `刻例字`、`现库(g27)图sha256`、`g24库图sha256…`、`看图`）→ (行, 名单文件 sha256)。"""
    raw = Path(path).read_bytes()
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig")), delimiter="\t"))
    head = rows[0]

    def col(*names):
        for n in names:
            for i, h in enumerate(head):
                if h.startswith(n):
                    return i
        return None
    ci, cc, cur, src, eye = col("实例号"), col("刻例字"), col("现库"), col("g24库图"), col("看图")
    if ci is None:
        raise SystemExit("名单要有「实例号」列")
    out = []
    for r in rows[1:]:
        if not r or not r[ci].strip():
            continue
        g = lambda i: r[i].strip() if i is not None and i < len(r) else ""   # noqa: E731
        out.append({"key": r[ci].strip(), "char": g(cc), "list_cur": g(cur), "list_src": g(src), "eye": g(eye)})
    keys = [o["key"] for o in out]
    if len(set(keys)) != len(keys):
        raise SystemExit("名单里有重复实例号")
    return out, _sha(raw)


def src_sha_map(manifest: dict) -> dict[str, str]:
    """钉版清单里 patches/ 项：实例号 → 图 sha256（v2 的实例号 `:`→`_`，bare 的 `:`→`~`）。"""
    return {i["path"]: i["sha256"] for i in manifest["items"] if i["path"].startswith("patches/")}


def patch_path(iid: str) -> list[str]:
    return ["patches/" + iid.replace(":", sep) + ".png" for sep in ("_", "~")]


def _roundtrip_same(png: bytes, canon) -> bool:
    """来源图（已是库里存的 canonical）再走一遍 `refresh_instance_patch` 的 to_canonical＋编码，字节还一样吗。不一样的话
    换回去的图 sha 对不上来源，恢复后读回要看像素而不是 sha。"""
    import importlib

    from .._cv import GlyphDB
    enc = importlib.import_module(GlyphDB.__module__).encode_png
    img = _decode(png)
    return img is not None and _sha(enc(canon(img))) == _sha(png)


def plan(db_path, rows: list[dict], manifest: dict, fetch, *, canon=None, fetch_png_by_sha=None) -> list[dict]:
    """逐条判定（只读）。``fetch(shas) -> {sha: bytes|None}`` 取来源图（R2）。返回判定行（列见 COLS）。"""
    if canon is None:
        from .._cv import to_canonical as canon
    smap = src_sha_map(manifest)
    out: list[dict] = []
    want: list[str] = []
    meta: dict[str, dict] = {}
    with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as c:
        for r in rows:
            iid = r["key"]
            o = {k: "" for k in COLS}
            o.update(key=iid, char=r["char"], list_cur_sha256=r["list_cur"])
            out.append(o)
            src = next((smap[p] for p in patch_path(iid) if p in smap), "")
            o["src_sha256"] = src
            row = c.execute("SELECT patch_png FROM instances WHERE instance_id=?", (iid,)).fetchone()
            if row is None or not row[0]:
                o["state"] = "no_instance"
                continue
            cur = bytes(row[0])
            o["cur_sha256"] = _sha(cur)
            if not src:
                o["state"] = "no_src_in_manifest"
                continue
            if r["list_src"] and r["list_src"] != src:
                o["state"], o["note"] = "list_src_mismatch", "名单写的来源图 sha 与钉版清单里的不同"
                continue
            if o["cur_sha256"] == src:
                o["state"] = "already"
                continue
            if r["list_cur"] and o["cur_sha256"] != r["list_cur"]:
                o["state"], o["note"] = "changed_since_list", "现库图不是名单写的那张（名单之后被改过），不动"
                continue
            o["state"] = "ready"
            want.append(src)
            meta[iid] = {"cur": cur, "eye": r["eye"]}
        blobs = fetch(sorted(set(want)))
        for o in out:
            if o["state"] != "ready":
                continue
            b = blobs.get(o["src_sha256"])
            if b is None:
                o["state"] = "no_src_blob"
                continue
            if _sha(b) != o["src_sha256"]:
                o["state"], o["note"] = "src_blob_sha_bad", "R2 取回的字节 sha 对不上"
                continue
            m = meta[o["key"]]
            stable = stable_pngs(c, o["key"], o["char"]) if o["char"] else []
            o["n_stable"] = len(stable)
            simg, cimg = _decode(b), _decode(m["cur"])
            sg = [_decode(p) for p in stable]

            def best(x):
                v = [ncc(x, t) for t in sg if t is not None] if x is not None else []
                v = [t for t in v if t is not None]
                return max(v) if v else None
            a, cu = best(simg), best(cimg)
            o["ncc_src"], o["ncc_cur"] = "" if a is None else a, "" if cu is None else cu
            o["roundtrip_same"] = "1" if _roundtrip_same(b, canon) else "0"
            eye = m["eye"]
            if a is not None and a >= NCC_OK and (cu is None or a > cu):
                o["klass"], o["note"] = "restore_src", "来源图与同字稳定刻例 NCC≥0.8 且高于现库图"
            elif eye and "g24图是" in eye and "现库图不是" in eye:
                o["klass"], o["note"] = "restore_src", "名单记有人 300px 看过：来源图是该字、现库图不是"
            else:
                o["klass"], o["note"] = "recheck", "来源图与字标是否一致拿不准：不恢复，交人看图（或按现格原页图重取，走换图守卫）"
            o["_blob"] = b
    return out


def write_plan(res: list[dict], out_dir, *, list_sha: str, list_path: str, db_path: str, src: str, rev) -> Path:
    od = Path(out_dir)
    od.mkdir(parents=True, exist_ok=True)
    with open(od / "restore_plan.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLS, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        w.writerows(res)
    from collections import Counter
    summ = {"list": str(list_path), "list_sha256": list_sha, "db": str(db_path), "source": src, "central_rev_before": rev,
            "planned_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "n": len(res),
            "state": dict(Counter(r["state"] for r in res)),
            "klass_of_ready": dict(Counter(r["klass"] for r in res if r["state"] == "ready")),
            "roundtrip_not_same": sum(1 for r in res if r["roundtrip_same"] == "0")}
    (od / "restore_plan.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    return od / "restore_plan.tsv"


def apply(db_path, res: list[dict], out_dir, *, list_sha: str, confirm: str, src: str, rev, reason: str) -> int:
    """真写本机 glyph.db（不写中心库）。只换 klass=restore_src 且 state=ready 的行；``confirm`` 必须是名单 sha256 的前 12 位。"""
    if not confirm or not list_sha.startswith(confirm) or len(confirm) < 12:
        raise SystemExit("真写要带 --confirm <名单 sha256 前 12 位>（核对过名单再写）")
    from .._cv import GlyphDB
    od = Path(out_dir)
    (od / "old_png").mkdir(parents=True, exist_ok=True)
    db = GlyphDB(db_path)
    n = 0
    try:
        with open(od / "restore_log.jsonl", "a", encoding="utf-8") as log:
            for r in res:
                if r["state"] != "ready" or r["klass"] != "restore_src":
                    continue
                cur = db.conn.execute("SELECT patch_png FROM instances WHERE instance_id=?", (r["key"],)).fetchone()
                cur = bytes(cur[0]) if cur and cur[0] else b""
                if _sha(cur) != r["cur_sha256"]:                 # 写前再核一次：干跑之后又被改过就跳过
                    continue
                (od / "old_png" / f"{_sha(cur)}.png").write_bytes(cur)
                db.refresh_instance_patch(r["key"], r["_blob"], bbox=None)
                n += 1
                log.write(json.dumps({"instance_id": r["key"], "char": r["char"], "restored_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                      "reason": reason, "source": src, "old_sha256": r["cur_sha256"], "src_sha256": r["src_sha256"],
                                      "list_sha256": list_sha, "central_rev_before": rev}, ensure_ascii=False) + "\n")
    finally:
        db.close()
    return n


def _fetch_r2(shas: list[str]) -> dict[str, bytes | None]:
    from .._cv import WorkerSource
    got = {s: None for s in shas}
    for sha, b in WorkerSource(branch="main").fetch_blobs(shas, skip_missing=True):
        got[sha] = b
    return got


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="按名单把刻例图恢复成钉版快照里的原图（缺省只干跑）")
    ap.add_argument("--list", required=True, help="名单 tsv（含「实例号」列；可含「刻例字」「现库(g27)图sha256」「g24库图sha256」「看图」）")
    ap.add_argument("--db", required=True, help="要核（真写时要改）的 glyph.db")
    ap.add_argument("--manifest", required=True, help="来源钉版清单 manifest.json（如 config/glyph-pack/g24/manifest.json）")
    ap.add_argument("--out", required=True, help="输出目录（restore_plan.tsv/json、旧图存档、恢复记录）")
    ap.add_argument("--rev", default=None, help="写前中心库 rev（记进计划和恢复记录，作回滚点）")
    ap.add_argument("--reason", default="殿本 12-06 刷图口径『库标＝现格文本』换错图，按来源快照恢复", help="恢复原因，记进恢复记录")
    ap.add_argument("--apply", action="store_true", help="真写本机 glyph.db（缺省只干跑）；要同时给 --confirm")
    ap.add_argument("--confirm", default="", help="名单 sha256 前 12 位")
    a = ap.parse_args(argv)
    rows, lsha = read_list(a.list)
    man = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
    src = f"g{man.get('n')}（rev {man.get('rev')}，摘要 {man.get('digest')}）"
    res = plan(a.db, rows, man, _fetch_r2)
    p = write_plan(res, a.out, list_sha=lsha, list_path=a.list, db_path=a.db, src=src, rev=a.rev)
    print(f"干跑清单：{p}\n名单 sha256：{lsha}\n{(Path(a.out) / 'restore_plan.json').read_text(encoding='utf-8')}")
    if a.apply:
        n = apply(a.db, res, a.out, list_sha=lsha, confirm=a.confirm, src=src, rev=a.rev, reason=a.reason)
        print(f"已恢复 {n} 条（本机 glyph.db；没写中心库）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

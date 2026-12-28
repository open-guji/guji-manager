"""参校覆盖登记自检（GM4 12-28 建议）：登记绑到空包或旧包要能被发现。
每册有 has_ref 页的，要求：① packs[册].label 是该册现行 main 标签（或同册别名的现行标签）；② 该标签的包里 align_ref 覆盖每个 has_ref 页，且这些页上对位字数非零。
② 直接按页和字数判，不看文件数（旧包切分步骤文件也不少，文件数看不出「没有识别结果」，12-28 全唐文 01–05 旧包就是这样：193 页切分文件齐、align_ref／seed_admit 为 0）。
纯函数 `problems()` 可离线测；`run()` 取真包（只取 align_ref，整包下载），给夜跑或手工用。"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path


FETCH_FAILED = "取包失败"      # counts_of 的返回值：下载／解包出错（与「包里真没有 align_ref」分开说）


def _pages(rgs, vol):
    out = set()
    for r in rgs:
        if r["vol"] == vol:
            a, b = r["pages"]
            out.update(range(a, b + 1))
    return out


def problems(entry: dict, current_labels, counts_of, ignore_stale: bool = False) -> list[str]:
    """entry＝登记里一本书；current_labels(vol)→该册现行标签列表；counts_of(vol)→{页: 对位字数}｜None（取不到包）。返回问题清单，空＝通过。"""
    out = []
    for vol, pk in sorted((entry.get("packs") or {}).items()):
        want = _pages(entry.get("has_ref") or [], vol) - _pages(entry.get("no_ref") or [], vol)
        if not want:
            continue
        if pk.get("label") not in (current_labels(vol) or []):
            if ignore_stale:      # --rebind 前的自检：标签过期正是 rebind 要处理的，由 plan_rebind 按指纹判，不在这里拦
                continue
            out.append(f"{vol} 册：登记标签 {pk.get('label')} 不是现行 main 标签")
            continue
        counts = counts_of(vol)
        if counts == FETCH_FAILED:
            out.append(f"{vol} 册：取包失败，登记的 {len(want)} 个有参校页没验（不是包里缺识别结果）")
            continue
        if counts is None:
            out.append(f"{vol} 册：包里没有 align_ref，登记的 {len(want)} 个有参校页验不了")
            continue
        empty = sorted(p for p in want if not counts.get(p))
        if empty:
            out.append(f"{vol} 册：登记有参校的页里 {len(empty)} 页在包里没有对位字（页 {empty[:5]}…）")
    return out


def cover_problems(entry: dict, vol: str, recomputed: dict | None, manifest_rc: dict | None, pointer_digests: dict | None) -> list[str]:
    """每周自检的指纹一层（0.8.206，GM4 12-28）：现行 main 包实算的 ref_cover（recomputed）要和 manifest 里的、指针里的摘要一致，
    并和登记对得上：登记有参校的页在实算里不能是低参校页，实算里的底本指纹要都在登记接受的 corp 里。
    manifest／指针没有摘要（0.8.206 之前标的旧包）→ 只核登记与实算，不报摘要不一致。"""
    out = []
    if recomputed is None:
        return [f"{vol} 册：取不到对位数据，指纹没核"]
    if manifest_rc and manifest_rc.get("digests") != recomputed["digests"]:
        out.append(f"{vol} 册：manifest 的摘要和包里实算的不一致")
    if pointer_digests and pointer_digests != recomputed["digests"]:
        out.append(f"{vol} 册：main 指针的摘要和包里实算的不一致")
    want = _pages(entry.get("has_ref") or [], vol) - _pages(entry.get("no_ref") or [], vol)
    low = sorted(p for p in want if str(p) in recomputed["pages"] and recomputed["pages"][str(p)][0] == 1)
    if low:
        out.append(f"{vol} 册：登记有参校的页里 {len(low)} 页现包按新判据是低参校（页 {low[:5]}…）")
    acc = set(((entry.get("packs") or {}).get(vol) or {}).get("corp") or [])
    hi_corp = {v[1] for v in recomputed["pages"].values() if v[0] == 0 and v[1]}      # 只看有参校页上的底本（低参校页本来就从严，不进接受集合）
    extra = sorted(hi_corp - acc) if acc else []
    if extra:
        out.append(f"{vol} 册：现包有登记没接受的参校底本指纹 {extra[:3]}")
    return out


def _ws_env(ws: str) -> None:
    """取包要认工作区 id：没有现成目录就建一个只含 workspace.yaml 的（夜跑机上没有 /tmp/ws_<id>）。"""
    import os
    d = Path(tempfile.gettempdir()) / f"ws_{ws}"
    d.mkdir(exist_ok=True)
    if not (d / "workspace.yaml").exists():
        (d / "workspace.yaml").write_text(f"id: {ws}\n", encoding="utf-8")
    os.environ["GUJI_WORKSPACE"] = str(d)


def run(reg_path: Path | None = None, books: list[str] | None = None, reg: dict | None = None, ignore_stale: bool = False) -> dict[str, list[str]]:
    """`reg`：给了就核这份内存里的登记（写登记前用），否则读文件。"""
    import os
    from . import collect as C
    from .datastore import packs as PK
    from .ref_cover import counts_from_products, pack_ref_cover
    if reg is None:
        reg = json.loads((reg_path or Path(C.__file__).parent / "config" / "ref_coverage.json").read_text(encoding="utf-8"))["books"]
    res = {}
    for ws, e in reg.items():
        if books and ws not in books:
            continue
        _ws_env(ws)
        cache: dict[str, dict | None] = {}
        cover: dict[str, tuple] = {}

        def counts_of(vol, ws=ws):
            if vol not in cache:
                root = Path(tempfile.mkdtemp(prefix="refself_"))
                pk = e["packs"][vol]
                names = [v for v in dict.fromkeys((vol, vol.zfill(2), vol.zfill(3))) if PK.main_label(v, ws=ws) == pk["label"]]
                try:
                    PK.fetch_products(names[0], root, label=pk["label"], force=True, steps=["cell_shrink", "align_ref", "char_decide"])
                    cache[vol] = counts_from_products(root, names[0])
                    try:        # 指纹一层：实算＋manifest＋指针摘要（0.8.206；读不到就只核登记，不报错）
                        mrc = (PK.pack_manifest(names[0], pk["label"], ws=ws) or {}).get("ref_cover")
                        rec = PK.main_record(names[0], ws=ws) or {}
                        cover[vol] = (pack_ref_cover(root, names[0]), mrc, rec.get("digests"))
                    except Exception:  # noqa: BLE001
                        cover[vol] = (pack_ref_cover(root, names[0]), None, None)
                except Exception:
                    cache[vol] = FETCH_FAILED
                finally:
                    shutil.rmtree(root, ignore_errors=True)      # 逐册取、用完即删（Ops 夜跑 3G 内存／盘上限）；只留各页字数，不留包
            return cache[vol]
        res[ws] = problems(e, lambda v, ws=ws: C.pack_labels_of(ws, v), counts_of, ignore_stale)
        for vol in sorted(cover, key=lambda v: (len(v), v)):
            if cover[vol][0] is not None:
                res[ws] += cover_problems(e, vol, *cover[vol])
    return res


def plan_rebind(entry: dict, vol: str, cur_label: str | None, new_sig: str | None) -> tuple[str, str]:
    """这册登记标签和现行 main 标签不一样时怎么办（纯函数）。→ (动作, 说明)：
    ok＝一致不用动；rebind＝页分类指纹没变，可自动把登记标签改成现行；report＝指纹变了，要人重测（has_ref 可能变）；
    skip＝读不到现行标签或指纹算不出，不更新（线上照旧从严）。"""
    pk = (entry.get("packs") or {}).get(vol)
    if not pk:
        return "skip", "登记里没有这册"
    if cur_label is None:
        return "skip", "读不到现行 main 标签"
    if pk.get("label") == cur_label:
        return "ok", ""
    if new_sig is None:
        return "skip", "新包指纹算不出（取包失败或没有 align_ref）"
    if new_sig == pk.get("sig"):
        return "rebind", f"页分类指纹没变，标签 {pk.get('label')} → {cur_label}"
    return "report", f"页分类指纹变了（{pk.get('sig')} → {new_sig}），要重测 has_ref，不自动更新"


def _log(log_path: Path, rows: list[dict]) -> None:
    with log_path.open("a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def reconcile_log(doc: dict, log_path: Path, now: str) -> int:
    """上次在「登记已替换、done 行未写」时被杀：记录里有 pending 没有对应 done，且登记现在的标签就是 pending 的新标签 → 补写 done（at 用补写时刻，note 标补齐）。
    登记标签不是 pending 的新标签（替换没成功）→ 不补，留着 pending 供人看。返回补了几行。"""
    if not log_path.exists():
        return 0
    rows = [json.loads(x) for x in log_path.read_text(encoding="utf-8").splitlines() if x.strip()]
    done = {r.get("id") for r in rows if r.get("state") == "done"}
    fix = []
    for r in rows:
        if r.get("state") == "pending" and r["id"] not in done:
            pk = ((doc["books"].get(r["ws"]) or {}).get("packs") or {}).get(r["vol"]) or {}
            if pk.get("label") == r["new"]:
                fix.append({**r, "state": "done", "at": now, "note": "重跑时按登记实况补齐"})
    _log(log_path, fix)
    return len(fix)


def apply_rebind(doc: dict, recs: list[dict], reg_path: Path, log_path: Path, now: str) -> int:
    """把 plan=rebind 的册写进登记，其余册（report／skip／ok）和 expires／measured_at 等一概不动。
    先在内存里改完；先写 pending 行，再把登记写临时文件 rename（写一半被杀不会截断登记），成功后补 done 行。
    中途被杀：重跑时 reconcile_log 按登记实况补 done。返回改了几册。"""
    import os
    todo = [r for r in recs if r["action"] == "rebind"]
    if not todo:
        return 0
    rows = [{"id": f"{now}:{r['ws']}:{r['vol']}", "at": now, "ws": r["ws"], "vol": r["vol"], "old": r["old"], "new": r["new"], "sig": r["sig"]} for r in todo]
    _log(log_path, [{**x, "state": "pending"} for x in rows])
    for r in todo:
        doc["books"][r["ws"]]["packs"][r["vol"]] = {"label": r["new"], "sig": r["sig"]}
    tmp = reg_path.with_name(reg_path.name + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, reg_path)
    _log(log_path, [{**x, "state": "done"} for x in rows])
    return len(todo)


def rebind(books: list[str] | None = None, apply: bool = False, reg_path: Path | None = None, log_path: Path | None = None) -> list[dict]:
    """标了新 main 之后跑：逐册比登记标签和现行 main，按 plan_rebind 处理。apply 才写登记并追加记录到
    config/ref_coverage_rebind.jsonl（旧标签、新标签、时间、指纹）；没 apply 只报。--apply 前先对当前登记跑一遍自检，不过就拒绝写
    （SystemExit，只报问题）。返回每册的处理结果。登记要作为提交推回 dev。"""
    from datetime import datetime, timezone
    from . import collect as C
    from .datastore import packs as PK
    from .ref_cover import sig_in_products
    cfg = Path(C.__file__).parent / "config"
    reg_path = reg_path or cfg / "ref_coverage.json"
    log_path = log_path or cfg / "ref_coverage_rebind.jsonl"
    doc = json.loads(reg_path.read_text(encoding="utf-8"))
    if apply:
        bad = {w: p for w, p in run(books=books, reg=doc["books"], ignore_stale=True).items() if p}
        if bad:
            raise SystemExit("登记自检不过，不写：" + json.dumps(bad, ensure_ascii=False)[:800])
    if apply:
        reconcile_log(doc, log_path, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    out = []
    for ws, e in doc["books"].items():
        if books and ws not in books:
            continue
        _ws_env(ws)
        for vol in sorted(e.get("packs") or {}, key=lambda v: (len(v), v)):
            cur, nm = None, vol
            for cand in dict.fromkeys((vol, vol.zfill(2), vol.zfill(3))):
                try:
                    cur = PK.main_label(cand, ws=ws)
                except Exception:
                    cur = None
                if cur:
                    nm = cand
                    break
            if cur is None or cur == e["packs"][vol].get("label"):
                out.append({"ws": ws, "vol": vol, "action": "skip" if cur is None else "ok", "why": "读不到现行 main 标签" if cur is None else ""})
                continue
            sig = None
            root = Path(tempfile.mkdtemp(prefix="refrebind_"))
            try:
                PK.fetch_products(nm, root, label=cur, force=True, steps=["align_ref"])
                sig = sig_in_products(root, nm)
            except Exception:
                sig = None
            finally:
                shutil.rmtree(root, ignore_errors=True)
            act, why = plan_rebind(e, vol, cur, sig)
            out.append({"ws": ws, "vol": vol, "action": act, "why": why, "old": e["packs"][vol].get("label"), "new": cur, "sig": sig})
    if apply:
        apply_rebind(doc, out, reg_path, log_path, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return out


if __name__ == "__main__":
    import sys
    if "--rebind" in sys.argv:
        res = rebind([a for a in sys.argv[1:] if not a.startswith("--")] or None, apply="--apply" in sys.argv)
        for r in res:
            if r["action"] not in ("ok",):
                print(r["ws"], r["vol"], r["action"], r["why"])
        print("共", len(res), "册，更新" if "--apply" in sys.argv else "册，待更新", sum(r["action"] == "rebind" for r in res), "册，要重测", sum(r["action"] == "report" for r in res), "册")
        sys.exit(1 if any(r["action"] == "report" for r in res) else 0)
    r = run(books=sys.argv[1:] or None)
    for ws, ps in r.items():
        print(ws, "通过" if not ps else f"{len(ps)} 个问题")
        for p in ps[:20]:
            print("  ", p)
    sys.exit(1 if any(r.values()) else 0)

"""撤裁定时处理来源库里挂在它上面的人裁刻例（GM2 12-23，CV0 #2870 借库撤销，方案 B）。

借库只认字形库里的 provenance；裁定被撤（`ruling_void`／`u_void`／钉已删）后，来源库里由它入库的刻例仍记 human，
借出去就还是人裁。本模块在**撤的当时**找出这些刻例并处理，借出去的天然干净：

1. ``affected``：按被撤事件号（去掉 ``~…`` 副本后缀）找 provenance=human 的准入（``evidence.event`` 或 ``human_event``）；
2. 同格同字另有**有效**人裁（别的事件、level=human、字相同、不在这次撤的 id 里）撑着 → **改挂**（证据事件号换成那条，原号记 ``reattached_from``），不退；
3. 没人撑的 → **退样本**（``ops.sample_retire``：删范本、来路 human_revoked_<日期>、evictions 记「只退样本 <批名>」，整行备份可恢复）；
4. 一次要退的超过 ``LIMIT``（20）→ 只列单、不自动退；
5. 只管这次新撤的事件，不回头清存量。

入口：``plan_local(store, data_dir, void_ids)``（纯文件，只读）、``apply_local(store, data_dir, void_ids, batch, backup)``。
CLI（本机已 pull 的工作区，GUJI_WORKSPACE 指向）：``python -m guji_manager.ops.void_retire --ids evt_a,evt_b --batch <批名> [--apply]``，写完走 ``guji db push --with-glyph``。
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from .sample_retire import FILES, REVOKED_PREFIX, _dump, _is_human, _read, retire

LIMIT = 20


def base_id(i: str) -> str:
    return str(i or "").split("~", 1)[0]


def _ev_of(a: dict) -> str:
    try:
        ev = a.get("evidence")
        ev = json.loads(ev) if isinstance(ev, str) else (ev or {})
    except Exception:  # noqa: BLE001
        ev = {}
    return str(ev.get("event") or ev.get("human_event") or "")


def _cell_key(iid: str) -> str:
    return iid[3:] if iid.startswith("v2:") else iid


def supporters(data_dir: Path, iid: str, char: str, voided: set[str]) -> str | None:
    """同格同字另有有效人裁（本机 feedback/decisions/<册>.jsonl）：返回那条事件号，没有返回 None。"""
    key = _cell_key(iid)
    vol = key.split(":", 1)[0]
    p = Path(data_dir) / "feedback" / "decisions" / f"{vol}.jsonl"
    if not p.exists():
        return None
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("cell_key") == key and r.get("value") == char and r.get("level") == "human" \
                and r.get("id") not in voided and base_id(r.get("id")) not in voided and r.get("kind", "confirm") in ("confirm", "char_decide"):
            return r["id"]
    return None


def plan_local(store: Path, data_dir: Path, void_ids) -> dict:
    voided = {base_id(i) for i in void_ids} | set(void_ids)
    adm = _read(Path(store) / "admissions.jsonl")
    ex_char = {r["instance_id"]: r["char"] for r in _read(Path(store) / "exemplars.jsonl")}
    reattach, retire_ids = [], []
    for a in adm:
        if not _is_human(a.get("provenance")):
            continue
        e = _ev_of(a)
        if not e or (e not in voided and base_id(e) not in voided):
            continue
        iid = a["instance_id"]
        ch = ex_char.get(iid) or a.get("char") or ""
        other = supporters(data_dir, iid, ch, voided) if ch else None
        (reattach if other else retire_ids).append({"instance_id": iid, "char": ch, "from": e, "to": other})
    over = len(retire_ids) > LIMIT
    return {"reattach": reattach, "retire": retire_ids, "over_limit": over, "limit": LIMIT,
            "note": f"要退 {len(retire_ids)} 个超过上限 {LIMIT}，只列单不自动退" if over else ""}


def apply_local(store: Path, data_dir: Path, void_ids, batch: str, backup: Path, *, force: bool = False) -> dict:
    store, backup = Path(store), Path(backup)
    p = plan_local(store, data_dir, void_ids)
    if p["over_limit"] and not force:
        return {**p, "applied": False}
    backup.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        if (store / f).exists():
            shutil.copy2(store / f, backup / f)
    if p["reattach"]:
        adm = _read(store / "admissions.jsonl")
        by = {r["instance_id"]: r for r in p["reattach"]}
        for a in adm:
            r = by.get(a["instance_id"])
            if not r:
                continue
            ev = a.get("evidence")
            d = json.loads(ev) if isinstance(ev, str) else dict(ev or {})
            d["reattached_from"] = r["from"]
            d["event"] = r["to"]
            a["evidence"] = json.dumps(d, ensure_ascii=False, sort_keys=True) if isinstance(ev, str) else d
        (store / "admissions.jsonl").write_text(_dump(adm), encoding="utf-8")
    out = {**p, "applied": True, "backup": str(backup)}
    if p["retire"]:
        out["retired"] = retire(store, {r["instance_id"] for r in p["retire"]}, batch, dry_run=False)
    return out


def main(argv=None) -> int:
    import argparse
    import os
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ids", required=True, help="被撤的事件号，逗号分隔")
    ap.add_argument("--batch", default="", help="退样本批名（撤销批号）")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true", help="超过上限也退（要有人点头）")
    a = ap.parse_args(argv)
    ws = os.environ.get("GUJI_WORKSPACE")
    if not ws:
        raise SystemExit("要 GUJI_WORKSPACE（本机已 pull 的工作区）")
    from .._cv import glyph_db_path  # noqa: F401
    from ..datastore.pull import workspace_id
    wid = workspace_id(Path(ws))
    data = Path(os.path.expanduser("~/.guji-data/main")) / wid
    store = Path(ws) / "output" / "glyph_store"
    ids = [x for x in a.ids.split(",") if x]
    if a.apply:
        if not a.batch:
            raise SystemExit("--apply 要 --batch")
        r = apply_local(store, data, ids, a.batch, Path("/tmp") / f"void_retire_bak_{int(time.time())}", force=a.force)
    else:
        r = plan_local(store, data, ids)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

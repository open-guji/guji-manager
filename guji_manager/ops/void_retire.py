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


import re

#: 作废原因里这些是「换了切分/页表、旧事件对不上现格」，不是裁定本身被否定：图和字多半仍对，不能退样本，应换挂新格号（按 u／框位）。
STALE_RE = re.compile(r"页表\s*rev|格号不在现行账|没字可比|重切|抄件|窗口对不上|u\s*迁移|换图源")


def classify_reason(reason: str | None, by: str | None = None) -> str:
    """``stale``（切分/页表变了、旧事件对不上现格；不退，换挂）或 ``real``（人为否定裁定：退样本／改挂有效人裁）。"""
    if str(by or "") == "u-migrate" or STALE_RE.search(str(reason or "")):
        return "stale"
    return "real"


def load_void_reasons(data_dir: Path) -> dict[str, tuple[str, str]]:
    """本机 feedback/lists/u_void/<册>.jsonl：事件号（含去 ~ 的根号）→ (原因, 谁)。u_unvoid 的取消。"""
    out: dict[str, tuple[str, str]] = {}
    d = Path(data_dir) / "feedback" / "lists" / "u_void"
    for f in sorted(d.glob("*.jsonl")) if d.exists() else []:
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            i = r.get("id")
            if not i:
                continue
            for k in (i, base_id(i)):
                if r.get("kind") == "u_unvoid":
                    out.pop(k, None)
                elif r.get("kind") == "u_void":
                    out[k] = (str(r.get("reason") or ""), str(r.get("by") or ""))
    return out


def _ev_of(a: dict) -> str:
    try:
        ev = a.get("evidence")
        ev = json.loads(ev) if isinstance(ev, str) else (ev or {})
    except Exception:  # noqa: BLE001
        ev = {}
    return str(ev.get("event") or ev.get("human_event") or "")


def _cell_key(iid: str) -> str:
    return iid[3:] if iid.startswith("v2:") else iid


def load_uid_map(data_dir: Path, vol: str) -> dict[str, int]:
    """本机 feedback/uid/<册>.jsonl（身份账，uid_ledger）：格号→u，同格后写的覆盖先写的（按 ts）。"""
    f = Path(data_dir) / "feedback" / "uid" / f"{vol}.jsonl"
    out: dict[str, tuple[str, int]] = {}
    if not f.exists():
        return {}
    for line in f.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        ts = str(r.get("ts") or "")
        for k, u in (r.get("map") or {}).items():
            if isinstance(u, int) and (k not in out or ts >= out[k][0]):
                out[k] = (ts, u)
    return {k: v[1] for k, v in out.items()}


def supporters(data_dir: Path, iid: str, char: str, voided: set[str], u=None, uid_map=None) -> str | None:
    """同格同字另有有效人裁：先按（册, u）查，再按格号查（殿本 4,627 条教训：旧格号失效，只看格键会大面积误判成「没有人裁」）。
    u 取自准入证据，没有就用身份账（本机 feedback/uid）里这格的 u；有 u 时只按 u 认（同册内 u 唯一，格号随切分变，不再比格号）；
    没有 u 才退到格号。「有效」口径同 human_follow：level=human，或已确认的读者票。返回那条事件号，没有返回 None。"""
    from ..human_follow import iter_valid_human
    key = _cell_key(iid)
    vol = key.split(":", 1)[0]
    if u is None:
        um = uid_map if uid_map is not None else load_uid_map(data_dir, vol)
        u = um.get(key)
    for r in iter_valid_human(Path(data_dir), vol):
        if r.get("value") != char or r.get("id") in voided or base_id(r.get("id")) in voided:
            continue
        ru = r.get("u")
        if u is not None and isinstance(ru, int):
            if ru == u:
                return r["id"]
            continue                   # u 都有且不同＝另一格，不算
        if r.get("cell_key") == key:
            return r["id"]
    return None


def _rehung_valid(a: dict, data_dir, reasons) -> bool:
    """已改挂到迁移副本且副本在决定表现行有效、撤因是 stale → 不处理（同 human_follow.rehung_ok，与每日计数同一判断）。"""
    from ..human_follow import rehung_ok
    ev = _ev_of(a)
    if not ev:
        return False
    rs, by = (reasons or {}).get(ev) or (reasons or {}).get(base_id(ev)) or ("", "")
    cause = classify_reason(rs, by)
    try:
        e = json.loads(a["evidence"]) if isinstance(a.get("evidence"), str) else (a.get("evidence") or {})
    except Exception:  # noqa: BLE001
        e = {}
    if not e.get("rebind_from"):
        return False
    ok = _decision_exists(data_dir, ev)
    return rehung_ok(e, ok, cause)


def _decision_exists(data_dir, event_id: str) -> bool:
    d = Path(data_dir) / "feedback" / "decisions"
    for f in d.glob("*.jsonl"):
        for l in f.read_text(encoding="utf-8").splitlines():
            if event_id in l:
                try:
                    r = json.loads(l)
                except Exception:  # noqa: BLE001
                    continue
                if r.get("id") == event_id and r.get("level") == "human":
                    return True
    return False


def _stale_marked(a: dict) -> bool:
    ev = a.get("evidence")
    try:
        d = json.loads(ev) if isinstance(ev, str) else (ev or {})
    except Exception:  # noqa: BLE001
        d = {}
    return bool(d.get("stale"))


def _u_of(a: dict):
    ev = a.get("evidence")
    try:
        d = json.loads(ev) if isinstance(ev, str) else (ev or {})
    except Exception:  # noqa: BLE001
        d = {}
    u = d.get("u")
    return u if isinstance(u, int) else None


def _ai_fixed(a: dict) -> bool:
    """来路由 human 改正为 auto 的 AI 批样本：evidence 带 prov_fix（来路改正的留痕）。"""
    ev = a.get("evidence")
    try:
        ev = json.loads(ev) if isinstance(ev, str) else (ev or {})
    except Exception:  # noqa: BLE001
        ev = {}
    return bool(ev.get("prov_fix"))


def plan_local(store: Path, data_dir: Path, void_ids, reasons: dict | None = None) -> dict:
    voided = {base_id(i) for i in void_ids} | set(void_ids)
    if reasons is None:
        reasons = load_void_reasons(data_dir)
    adm = _read(Path(store) / "admissions.jsonl")
    ex_char = {r["instance_id"]: r["char"] for r in _read(Path(store) / "exemplars.jsonl")}
    reattach, retire_ids, stale = [], [], []
    for a in adm:
        if not (_is_human(a.get("provenance")) or _ai_fixed(a)):   # 来路已改 auto 的 AI 批样本（evidence.prov_fix，GM2 12-24）撤事件时也要找出来退
            continue
        if _rehung_valid(a, data_dir, reasons):
            continue
        if _stale_marked(a):   # evidence.stale：已标「地址旧、保留刻例」，不再报也不退（GM2 12-23，与 CV0/CV3 定）
            continue
        e = _ev_of(a)
        if not e or (e not in voided and base_id(e) not in voided):
            continue
        iid = a["instance_id"]
        ch = ex_char.get(iid) or a.get("char") or ""
        other = supporters(data_dir, iid, ch, voided, _u_of(a)) if ch else None
        rs, by = reasons.get(e) or reasons.get(base_id(e)) or ("", "")
        if other:
            reattach.append({"instance_id": iid, "char": ch, "from": e, "to": other})
        elif classify_reason(rs, by) == "stale":       # 切分/页表变了：不是真撤，不退，换挂新格号
            stale.append({"instance_id": iid, "char": ch, "from": e, "reason": rs[:40]})
        else:
            retire_ids.append({"instance_id": iid, "char": ch, "from": e, "to": None})
    over = len(retire_ids) > LIMIT
    return {"reattach": reattach, "retire": retire_ids, "stale_cell": stale, "over_limit": over, "limit": LIMIT,
            "stale_hint": "stale_cell：旧事件因页表 rev／切分变了对不上现格，不是真撤；不退样本，按 u／框位换挂到现格新事件（ZM／I3 键过期流程）" if stale else "",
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

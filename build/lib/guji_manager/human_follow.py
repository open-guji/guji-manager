"""中心库定字人裁按 u 跟到 book-text 现格（land-web 与 collect 共用的取裁定函数；放底层模块、不引本包任何模块，免得 collect↔land_web 成环）。"""
from __future__ import annotations

import json
from pathlib import Path


def is_valid_human_row(r: dict, ballots: bool) -> bool:
    """这条决定行算不算「有效人裁」：普通册段文件里 level=human；三位册段（网站票）文件里被会员确认的读者票。
    land-web、collect、void_retire 共用这一条口径。"""
    if r.get("level") == "human":
        return True                    # 补记行（bf:…，level=human）也落在别的册名写法的文件里（001／03 类），不能只认读者票
    return bool(ballots and r.get("confirmed") and r.get("level") == "reader")


def spelling_files(data: Path, vol: str) -> list[tuple[Path, bool]]:
    """本册决定表文件：[(路径, 是不是别的册名写法)]。册名按数值认（03／003／3 同册），本册自己的写法排第一。
    别的写法里 level=human 的补记行和被会员确认的网站票都算（见 ``is_valid_human_row``）。"""
    d = Path(data) / "feedback" / "decisions"
    from .volkey import number_key
    want = number_key(vol) if str(vol).isdigit() else None
    out: list[tuple[Path, bool]] = []
    if (d / f"{vol}.jsonl").exists():
        out.append((d / f"{vol}.jsonl", False))
    if want is not None and d.is_dir():
        for f in sorted(d.glob("*.jsonl")):
            if f.stem != str(vol) and f.stem.isdigit() and number_key(f.stem) == want:
                out.append((f, True))
    return out


def iter_valid_human(data: Path, vol: str, exclude_ids=frozenset()):
    """逐条给出本册有效人裁行（confirm、值是单字、不在 exclude_ids）：先册段文件，再三位册段的已确认读者票。"""
    for f, ballots in spelling_files(data, vol):
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            v = r.get("value")
            if r.get("kind") == "confirm" and is_valid_human_row(r, ballots) and isinstance(v, str) and len(v) == 1 \
                    and r.get("id") not in exclude_ids:
                yield r


def human_u_follow(data: Path, vol: str, char_doc: dict, same=None, exclude_ids=frozenset()) -> dict:
    """中心库定字人裁按 u 跟到 book-text 现格（u 不随切分变；``load_human`` 按格号读，改过切分的旧格读不到）。
    每个 u 取最新一条人裁（level=human 的 confirm，或三位册段文件里被会员确认的网站票，值是单字）。
    ``exclude_ids``：不算数的行 id（u_void 作废的事件；增量 decision pull 取不到中心库已硬删的行，本机旧行会留着，要 --full 才剔）。
    返回 {follow: {现格: 人裁字}（现文本字与人裁一致）, diff: [(现格, 人裁字, 现文本字)], lost: [(u, 裁时格号, 字)]（u 已不在现文本）,
    no_u: [(裁时格号, 字)]（人裁没带 u，只能按格号读）}。"""
    eq = same or (lambda p, q: p == q)
    best: dict[int, tuple[str, str, str]] = {}
    no_u: dict[str, tuple[str, str]] = {}
    for f, ballots in spelling_files(data, vol):
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            v = r.get("value")
            ok = is_valid_human_row(r, ballots)
            if r.get("kind") != "confirm" or not ok or not isinstance(v, str) or len(v) != 1 or r.get("id") in exclude_ids:
                continue
            ck = f"{vol}:{str(r.get('cell_key') or '').split(':', 1)[-1]}"
            rd = (r.get("extra") or {}).get("reading")
            if v in "己已巳" and isinstance(rd, str) and len(rd) == 1 and rd in "己已巳":
                v = rd       # 老事件「看着像 X、读作 Y」两栏：Y 才是人按上下文定的字（同 cv human_chars 口径）
            u, ts = r.get("u"), str(r.get("ts") or "")
            if isinstance(u, int) and u > 0:
                if u not in best or ts >= best[u][0]:
                    best[u] = (ts, v, ck)
            elif r.get("cell_key"):
                if ck not in no_u or ts >= no_u[ck][0]:
                    no_u[ck] = (ts, v)
    cur = {x.get("u"): (a, x.get("c")) for p_ in char_doc.get("pages", []) for col in p_.get("columns", []) for a, x in
           ((c["a"], c) for c in col.get("cells", [])) if x.get("u") is not None}
    follow, diff, lost = {}, [], []
    for u, (_, ch, ck) in sorted(best.items()):
        if u not in cur:
            lost.append((u, ck, ch))
            continue
        a, t = cur[u]
        (follow.__setitem__(a, ch) if eq(t, ch) else diff.append((a, ch, t)))
    return {"follow": follow, "diff": diff, "lost": lost, "no_u": sorted((k, v[1]) for k, v in no_u.items())}


def rehung_ok(evidence, decision_valid: bool, cause: str) -> bool:
    """撤因是「页表 rev／换切分」（stale）时，刻例已改挂到迁移副本（evidence.rebind_from）、且所挂事件在决定表里现行有效
    （人裁行，id 等于 evidence.event）→ 不算「已撤事件上仍记 human」。真撤（real）一律不算 ok：原事件被判错撤，副本也不可信。
    每日计数（tools/gm4_monitor）与 ops/void_retire 共用这一个判断（GM2 12-23，协调者定）。"""
    import json as _j
    if cause != "stale":
        return False
    if isinstance(evidence, str):
        try:
            evidence = _j.loads(evidence)
        except Exception:  # noqa: BLE001
            return False
    return bool((evidence or {}).get("rebind_from")) and bool(decision_valid)

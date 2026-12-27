"""账校准登记表（GM4 12-27，性质驱动第一步）。

把原来各管各的停落名单并成一张表 ``tools/dianjiao/ai_hold/账校准登记表.tsv``：每行是「某册某页／某格的账校准状态」，
落字判断只问「这格（页）是什么状态」，不再问「在哪份名单里」。

列：书 ws 册 粒度 键 状态 原因 解除条件 来源
- 粒度：``页``（键＝页号）｜``u``（键＝u，行首列「书文格」放进原因前缀，不参与判断）
- 状态：``已知错位``（原停落名单-页/u）｜``换图待核``（原换图待核.tsv）；以后加 ``已核对``／``单格错位``／``整册停`` 不改代码，
  由 BLOCKING 集合决定哪些状态拦落字。
- 本模块现在只做：从旧名单生成登记表、读登记表得到与 land_stop.load() 同形的 (页集合, u集合)、新旧对账（parity）。
  land_stop 切到读登记表要等对账逐格一致、GM2 点头（旧名单切换后再删）。
"""
from __future__ import annotations

from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "ai_hold"
REGISTRY_F = _DIR / "账校准登记表.tsv"
HEADER = ["书", "ws", "册", "粒度", "键", "状态", "原因", "解除条件", "来源", "登记时间", "登记方"]
#: 状态值固定（GM2 12-27）：不认识的值读表时报错，不静默当成不拦。放行性质的表（已按页核过册、框几何不同页）不进本表。
STATES = ("已知错位", "换图待核", "单格错位", "整册停")
BLOCKING = frozenset(STATES)                      # 本表的状态都拦落字（任何来源任何级别）
MIGRATED_AT, MIGRATED_BY = "2026-12-27", "GM4(迁移自旧名单)"
RELEASE = {"已知错位": "该页账修好并经 GM2／CV4 核过后撤行", "换图待核": "CV0 核对记录到位后，用 account_release 撤行（自动登记删行已核）"}


def _vol(v) -> str:
    s = str(v).strip()
    return str(int(s)) if s.isdigit() else s


def _rows(path: Path, need: int):
    if not path.exists():
        return
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        c = ln.split("\t")
        if c[0] == "书":
            continue
        if len(c) < need:
            raise ValueError(f"{path.name} 有列数不够的行：{ln[:60]}")
        yield c


def build_from_legacy(d: Path = _DIR) -> list[list[str]]:
    """旧三份名单（停落名单-页、停落名单-u、换图待核）→ 登记表行（去重、排序稳定）。"""
    out = []
    for c in _rows(d / "停落名单-页.tsv", 4):
        out.append([c[0], c[1], _vol(c[2]), "页", str(int(c[3])), "已知错位", c[4] if len(c) > 4 else "", RELEASE["已知错位"], "停落名单-页.tsv", MIGRATED_AT, MIGRATED_BY])
    for c in _rows(d / "换图待核.tsv", 4):
        out.append([c[0], c[1], _vol(c[2]), "页", str(int(c[3])), "换图待核", c[4] if len(c) > 4 else "", RELEASE["换图待核"], "换图待核.tsv", MIGRATED_AT, MIGRATED_BY])
    for c in _rows(d / "停落名单-u.tsv", 5):
        why = f"书文格{c[3]} 书文字{c[5] if len(c) > 5 else ''} 账字{c[6] if len(c) > 6 else ''}"
        out.append([c[0], c[1], _vol(c[2]), "u", str(int(c[4])), "已知错位", why, RELEASE["已知错位"], "停落名单-u.tsv", MIGRATED_AT, MIGRATED_BY])
    return out        # 同一页允许多行（原因不同、解除条件不同，GM2 12-27）：主键＝书、册、粒度、键、原因；全部原因解除这页才放开，计数按键去重


def write(rows: list[list[str]], path: Path = REGISTRY_F) -> None:
    body = ["\t".join(HEADER)] + ["\t".join(r) for r in rows]
    path.write_text("\n".join(body) + "\n", encoding="utf-8")


def load(path: Path = REGISTRY_F) -> tuple[set, set]:
    """登记表 → (页集合 {(ws,册,页)}, u集合 {(ws,册,u)})，与 land_stop.load() 同形；只取 BLOCKING 状态的行。"""
    pages, us = set(), set()
    for c in _rows(path, len(HEADER)):
        if c[5] not in STATES:
            raise ValueError(f"账校准登记表有不认识的状态「{c[5]}」（键 {c[1]}/{c[2]}/{c[4]}）；认识：{'、'.join(STATES)}")
        (pages if c[3] == "页" else us).add((c[1], _vol(c[2]), int(c[4])))
    return pages, us


def parity(d: Path = _DIR, reg: Path = REGISTRY_F) -> dict:
    """新旧对账：旧名单算出的 (页集合, u集合) 与登记表读出的逐项比；返回两边各自多出的项。"""
    old_p, old_u = set(), set()
    for r in build_from_legacy(d):
        (old_p if r[3] == "页" else old_u).add((r[1], r[2], int(r[4])))
    new_p, new_u = load(reg)
    return {"页_只在旧": sorted(old_p - new_p), "页_只在新": sorted(new_p - old_p),
            "u_只在旧": sorted(old_u - new_u), "u_只在新": sorted(new_u - old_u), "旧页": len(old_p), "旧u": len(old_u)}


if __name__ == "__main__":      # 重生成登记表：python -m guji_manager.account_registry
    _r = build_from_legacy()
    write(_r)
    print(f"账校准登记表已重生成：{len(_r)} 行")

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
BASE = ["书", "ws", "册", "粒度", "键", "状态", "原因", "解除条件", "来源", "登记时间", "登记方"]
#: 12-27 扩列（GM3，GM2/GM4 定「例外登记只留这一张」）：类型（停落／豁免）、机制、覆盖对象、批准出处、负责人、到期、到期后（更严的方向）、核实。
#: 粒度除 页／u 外加「机制」＝书／册／通道级的例外（键＝编号 EX-nnn）；读取侧（load／land_stop）只认 页／u，机制行由 ``guji policy lint``（exceptions_reg）管。
EXT = ["类型", "机制", "覆盖对象", "批准出处", "负责人", "到期", "到期后", "核实"]
HEADER = BASE + EXT
TYPES = ("停落", "豁免")
#: 机制行的状态：停落类（到期＝续停并报警）与豁免类（到期＝关闭，回到更严）
EXC_STATES = ("暂停", "跳过", "不入字形库", "不落", "豁免")
#: 状态值固定（GM2 12-27）：不认识的值读表时报错，不静默当成不拦。放行性质的表（已按页核过册、框几何不同页）不进本表。
STATES = ("已知错位", "换图待核", "单格错位", "整册停")
BLOCKING = frozenset(STATES)                      # 本表的状态都拦落字（任何来源任何级别）
MIGRATED_AT, MIGRATED_BY = "2026-12-27", "GM4(迁移自旧名单)"
RELEASE = {"已知错位": "该页账修好并经 GM2／CV4 核过后撤行", "换图待核": "CV0 核对记录到位后，用 account_release 撤行（自动登记删行已核）"}


def _vol(v) -> str:
    s = str(v).strip()
    return str(int(s)) if s.isdigit() else s


class RegistryUnreadable(ValueError):
    """账校准登记表读不出（文件缺失、空、乱码、表头不对、行坏、状态不认识）。拦落字的表读不出＝一律按全停处理，
    调用方不许当成「没有登记」放过；继承 ValueError 是为了老调用方的 except (OSError, ValueError) 仍接得住（它们本来就按停处理）。"""


def read(path: Path = REGISTRY_F) -> list[dict]:
    """严格读登记表 → 每行一个字典（按表头列名）。缺失、空（没有任何数据行）、非 UTF-8、表头不对、行列数不够、
    粒度不是 页／u／机制、页／u 行状态不在 STATES、机制行状态不在 EXC_STATES，一律抛 RegistryUnreadable。"""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise RegistryUnreadable(f"账校准登记表不存在：{path}") from e
    except (OSError, UnicodeDecodeError) as e:
        raise RegistryUnreadable(f"账校准登记表读不了（{type(e).__name__}）：{path}") from e
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    if not lines:
        raise RegistryUnreadable(f"账校准登记表是空的：{path}")
    head = lines[0].split("\t")
    if head[:len(BASE)] != BASE:
        raise RegistryUnreadable(f"账校准登记表表头不对（前 {len(BASE)} 列应为 {'、'.join(BASE)}）：{path}")
    if len(lines) < 2:
        raise RegistryUnreadable(f"账校准登记表只有表头、没有任何数据行：{path}")
    out = []
    for i, ln in enumerate(lines[1:], 2):
        c = ln.split("\t")
        if len(c) < len(BASE):
            raise RegistryUnreadable(f"账校准登记表第 {i} 行列数不够：{ln[:60]}")
        d = {h: (c[j] if j < len(c) else "") for j, h in enumerate(head)}
        g, st = d["粒度"], d["状态"]
        if g not in ("页", "u", "机制"):
            raise RegistryUnreadable(f"账校准登记表第 {i} 行粒度「{g}」不认识")
        if g == "机制":
            if st not in EXC_STATES:
                raise RegistryUnreadable(f"账校准登记表第 {i} 行（机制 {d.get('键', '')}）状态「{st}」不认识；认识：{'、'.join(EXC_STATES)}")
        else:
            if st not in STATES:
                raise RegistryUnreadable(f"账校准登记表第 {i} 行有不认识的状态「{st}」（键 {d["ws"]}/{d["册"]}/{d["键"]}）；认识：{'、'.join(STATES)}")
            if not str(d["键"]).strip().isdigit():
                raise RegistryUnreadable(f"账校准登记表第 {i} 行键「{d['键']}」不是数字")
        out.append(d)
    return out


def _rows(path: Path, need: int):
    if not path.exists():
        return
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        c = ln.split("\t")
        if c[0] == "书":
            continue
        if len(c) < min(need, len(BASE)):
            raise ValueError(f"{path.name} 有列数不够的行：{ln[:60]}")
        yield c + [""] * (len(HEADER) - len(c))        # 老 11 列的行补空（旧版 land_stop 读新表也不炸）


_EXT_DEFAULT = {
    "已知错位": ["停落", "land_stop_list", "该页／格不落字（AI、机器、□补字都不开）", "CV0 令 12-24；GM2 12-24（停落名单-页／u）", "GM2＋CV0"],
    "换图待核": ["停落", "swap_pending_check", "换过页图的页 u 可能绑到邻格：核过前一律不落", "CV0 12-25 04:30Z（换图页清单）", "CV0"],
}
DEFAULT_TTL_DAYS = 30
STRICT = "续停并报警（不自动放开）"


def fill_ext(r: list[str]) -> list[str]:
    """给 11 列的页／u 行补扩列（类型、机制、覆盖对象、批准出处、负责人、到期、到期后、核实）；已有值不动。"""
    from datetime import date, timedelta
    r = list(r) + [""] * (len(HEADER) - len(r))
    d = _EXT_DEFAULT.get(r[5])
    if d:
        for i, v in enumerate(d):
            if not r[len(BASE) + i]:
                r[len(BASE) + i] = v
        if not r[len(BASE) + 5]:
            try:
                r[len(BASE) + 5] = (date.fromisoformat(r[9]) + timedelta(days=DEFAULT_TTL_DAYS)).isoformat()
            except ValueError:
                pass
        if not r[len(BASE) + 6]:
            r[len(BASE) + 6] = STRICT
    return r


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
    out = [fill_ext(r) for r in out]
    return out        # 同一页允许多行（原因不同、解除条件不同，GM2 12-27）：主键＝书、册、粒度、键、原因；全部原因解除这页才放开，计数按键去重


def write(rows: list[list[str]], path: Path = REGISTRY_F) -> None:
    body = ["\t".join(HEADER)] + ["\t".join(list(r) + [""] * (len(HEADER) - len(r))) for r in rows]
    path.write_text("\n".join(body) + "\n", encoding="utf-8")


def load(path: Path = REGISTRY_F) -> tuple[set, set]:
    """登记表 → (页集合 {(ws,册,页)}, u集合 {(ws,册,u)})，与 land_stop.load() 同形。读不出抛 RegistryUnreadable（调用方按全停）。"""
    pages, us = set(), set()
    for d in read(path):
        if d["粒度"] == "机制":
            continue
        (pages if d["粒度"] == "页" else us).add((d["ws"], _vol(d["册"]), int(d["键"])))
    return pages, us


def parity(d: Path = _DIR, reg: Path = REGISTRY_F) -> dict:
    """新旧对账：旧名单算出的 (页集合, u集合) 与登记表读出的逐项比；返回两边各自多出的项。"""
    old_p, old_u = set(), set()
    for r in build_from_legacy(d):
        (old_p if r[3] == "页" else old_u).add((r[1], r[2], int(r[4])))
    new_p, new_u = load(reg)
    return {"页_只在旧": sorted(old_p - new_p), "页_只在新": sorted(new_p - old_p),
            "u_只在旧": sorted(old_u - new_u), "u_只在新": sorted(new_u - old_u), "旧页": len(old_p), "旧u": len(old_u)}


def overwrite_exempt(ws: str, path: Path = REGISTRY_F, today: str | None = None) -> dict:
    """机制=ai_overwrite_exempt、状态=豁免、ws 对得上、未到期的行 → {(册, u, AI字, 现字): 行}。覆盖对象写 ``册:u:AI字:现字``（逐格，不认批名通配）。
    到期＝关闭（豁免类回到更严）；读不出表抛 RegistryUnreadable，由调用方按「没有例外」处理。"""
    from datetime import date
    today = today or date.today().isoformat()
    out: dict = {}
    for d in mechanisms(path):
        if d.get("机制") != "ai_overwrite_exempt" or d.get("状态") != "豁免" or ws not in {x for x in d.get("ws", "").split(",") if x}:
            continue
        if (d.get("到期") or "") < today:
            continue
        c = (d.get("覆盖对象") or "").strip().split(":")
        if len(c) == 4:
            out[(c[0], c[1], c[2], c[3])] = d
    return out


def mechanisms(path: Path = REGISTRY_F) -> list[dict]:
    """登记表里粒度=机制的行 → 字典列表。读不出抛 RegistryUnreadable。"""
    return [d for d in read(path) if d["粒度"] == "机制"]


def holds(mech: str, path: Path = REGISTRY_F) -> dict[str, str]:
    """机制=mech 且状态=暂停的行 → {ws: 原因}。覆盖的 ws 取「ws」列（逗号分隔）；原因里 {书} 换成该书名。过期不放开（停落类到期只续停）。"""
    out: dict[str, str] = {}
    for d in mechanisms(path):
        if d.get("机制") != mech or d.get("状态") != "暂停":
            continue
        names = [x for x in d.get("书", "").split(",") if x]
        for i, w in enumerate(x for x in d.get("ws", "").split(",") if x and x != "*"):
            out[w] = d.get("原因", "").replace("{书}", names[i] if i < len(names) else "")
    return out


def batch_holds(mech: str, ws: str, path: Path = REGISTRY_F) -> set[str]:
    """机制=mech、状态=暂停、ws 列含 ws（或 *）的行的「键」＝批名集合（如 human_batch_hold：读口不把这些批的 human 行当人裁，事件本身不动）。
    读不出登记表抛 RegistryUnreadable；到期不放开（续停并报警）。"""
    out: set[str] = set()
    for d in mechanisms(path):
        if d.get("机制") == mech and d.get("状态") == "暂停":
            ws_l = [x for x in d.get("ws", "").split(",") if x]
            if "*" in ws_l or ws in ws_l:
                out.add(d["键"])
    return out


def vol_holds(mech: str, ws: str, path: Path = REGISTRY_F) -> dict[str, str]:
    """机制=mech、状态=暂停、ws 列含 ws 的行的「覆盖对象」（册号，逗号分隔）→ {册: 原因}（如 skip_vol_hold＝暂缓册）。
    读不出登记表抛 RegistryUnreadable（不当成「没有暂缓册」放开，GM2 12-27 硬条件）；到期不放开（续停并报警）。"""
    out: dict[str, str] = {}
    for d in mechanisms(path):
        if d.get("机制") != mech or d.get("状态") != "暂停" or ws not in {x for x in d.get("ws", "").split(",") if x}:
            continue
        for v in (x.strip() for x in d.get("覆盖对象", "").split(",")):
            if v:
                out[v] = d.get("原因", "") or "暂缓"
    return out


def covered(mech: str, path: Path = REGISTRY_F) -> set[str]:
    """机制=mech 且状态=暂停的行的「覆盖对象」→ 集合（如 settle_skip：每行一张卡的 item_id）。"""
    return {d.get("覆盖对象", "").strip() for d in mechanisms(path) if d.get("机制") == mech and d.get("状态") == "暂停" and d.get("覆盖对象", "").strip()}


def regenerate(d: Path = _DIR, reg: Path = REGISTRY_F) -> tuple[list[list[str]], list[str]]:
    """由旧三份名单重生成登记表的页/u 行，同时**保留**已有的机制行和页/u 行里扩列的取值（类型、到期、批准出处等）。
    键相同（书、ws、册、粒度、键、原因）的行沿用原行；新行的扩列取同状态已有行的值作模板。"""
    old = []
    if reg.exists():
        ls = [ln.split("\t") for ln in reg.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
        head = ls[0]
        old = [{h: (c[i] if i < len(c) else "") for i, h in enumerate(head)} for c in ls[1:]]
    ext = list(EXT)
    byk = {(r["书"], r["ws"], r["册"], r["粒度"], r["键"], r["原因"]): r for r in old if r["粒度"] in ("页", "u")}
    tmpl = {}
    for r in old:
        if r["粒度"] in ("页", "u"):
            tmpl.setdefault(r["状态"], r)
    out = []
    for r in build_from_legacy(d):
        base = dict(zip(BASE, r))
        k = (base["书"], base["ws"], base["册"], base["粒度"], base["键"], base["原因"])
        if k in byk:
            out.append(byk[k])
            continue
        t = tmpl.get(base["状态"], {})
        out.append({**{h: t.get(h, "") for h in ext}, **base, "登记时间": MIGRATED_AT, "登记方": MIGRATED_BY})
    out += [r for r in old if r["粒度"] not in ("页", "u")]
    return [[r.get(h, "") for h in HEADER] for r in out], list(HEADER)


if __name__ == "__main__" and "--parity" in __import__("sys").argv:      # 只对账不写：python -m guji_manager.account_registry --parity（现行登记表与旧三份名单的差；有差退出码 1）
    _p = parity()
    print({k: (v if isinstance(v, int) else len(v)) for k, v in _p.items()})
    for _k in ("页_只在旧", "页_只在新", "u_只在旧", "u_只在新"):
        for _x in _p[_k]:
            print(_k, *_x, sep="\t")
    raise SystemExit(1 if any(_p[k] for k in ("页_只在旧", "页_只在新", "u_只在旧", "u_只在新")) else 0)
elif __name__ == "__main__":      # 重生成登记表：python -m guji_manager.account_registry（保留机制行与扩列）
    _r, _h = regenerate()
    REGISTRY_F.write_text("\n".join("\t".join(x) for x in [_h] + _r) + "\n", encoding="utf-8")
    print(f"账校准登记表已重生成：{len(_r)} 行")

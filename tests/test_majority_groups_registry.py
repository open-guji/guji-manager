"""多数票授权组（majority.GROUPS）与 cv 形近字组登记表对齐的守卫：组号在册、type=near、成员相同；例外逐条登记并写理由。

组号对不上时，登记表来的行会因「组不在授权内」被悄悄跳过；异体组有授权则违反「异体对文意只能拦不能放」。"""
import ast
from pathlib import Path

from guji_manager._cv import near_registry_mod
from guji_manager.feedback import majority as M
from guji_manager.near_pairs import FORM_FIRST_PAIRS

REG = near_registry_mod.load().groups


def test_group_ids_in_registry():
    """cv ≥0.12.55 的登记表全都有；更旧的 cv 只许缺 GROUPS_PENDING_CV 那一批（要缺就整批缺）。"""
    assert {g for g in M.GROUPS if g not in REG} in (set(), set(M.GROUPS_PENDING_CV))


def test_groups_are_near_not_variant():
    """登记成异体的组不授权；例外要写理由，且必须已在 FORM_FIRST_PAIRS 里（实际不放）。"""
    var = {g for g in M.GROUPS if g in REG and REG[g].type != "near"}
    assert var == set(M.GROUPS_VARIANT_OK)
    assert all(M.GROUPS_VARIANT_OK.values())
    assert all(frozenset(M.GROUPS[g]) in FORM_FIRST_PAIRS for g in var)


def test_group_chars_match_registry():
    diff = {g: frozenset(REG[g].chars) for g, cs in M.GROUPS.items() if g in REG and set(REG[g].chars) != set(cs)}
    assert diff == {g: frozenset(cs) for g, (cs, why) in M.GROUPS_CHARS_DIFF.items() if why}


def test_not_judged_pairs_listed():
    hit = {g for g, cs in M.GROUPS.items() if any(p <= set(cs) for p in M.NOT_JUDGED_PAIRS)}
    assert hit == set(M.GROUPS_NOT_JUDGED) and all(M.GROUPS_NOT_JUDGED.values())


def test_no_duplicate_keys_or_groups():
    """字面量里同一组号不写两遍（后写的会悄悄盖掉前面的）；两个组号也不授权同一批字。"""
    keys: list[str] = []
    for node in ast.parse(Path(M.__file__).read_text(encoding="utf-8")).body:
        val = None
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "GROUPS" for t in node.targets):
            val = node.value
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and ast.unparse(node.value.func) == "GROUPS.update":
            val = node.value.args[0]
            keys += sorted(M.GROUPS_PENDING_CV) if isinstance(val, ast.DictComp) else []
        if isinstance(val, ast.Dict):
            keys += [k.value for k in val.keys]
    assert set(keys) == set(M.GROUPS)
    assert sorted(k for k in set(keys) if keys.count(k) > 1) == []
    sets = [frozenset(cs) for cs in M.GROUPS.values()]
    assert len(sets) == len(set(sets))

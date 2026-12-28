import importlib.util
import pathlib

_p = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "ref_guard.py"
_s = importlib.util.spec_from_file_location("ref_guard", _p)
G = importlib.util.module_from_spec(_s)
_s.loader.exec_module(G)
REG = {"gm4-v204s"}


def test_tag_real_write_allowed():
    assert G.allow_real_write("v0.8.206", False, REG)[0]
    assert G.allow_real_write("refs/tags/v0.8.206", False, None)[0]       # tag 不依赖登记


def test_registered_branch_allowed():
    assert G.allow_real_write("gm4-v204s", False, REG)[0]


def test_dev_real_write_refused_dry_allowed():
    ok, why = G.allow_real_write("dev", False, REG)
    assert not ok and "只许干跑" in why
    assert G.allow_real_write("dev", True, REG)[0]
    assert not G.allow_real_write("refs/heads/gm4-v200", False, REG)[0]   # 没登记的分支


def test_registry_unreadable_refused(tmp_path):
    assert not G.allow_real_write("gm4-v204s", False, G.read_registry(str(tmp_path / "没有.txt")))[0]
    empty = tmp_path / "e.txt"
    empty.write_text("# 只有注释\n", encoding="utf-8")
    assert G.read_registry(str(empty)) is None and not G.allow_real_write("gm4-v204s", False, G.read_registry(str(empty)))[0]
    assert G.allow_real_write("dev", True, None)[0]                        # 干跑不要登记


def test_registry_file_in_repo_has_gm4_v204s():
    reg = G.read_registry(str(_p.parents[1] / "tools" / "dianjiao" / "ai_hold" / "真写登记分支.txt"), today="2026-12-28")
    assert reg and "gm4-v204s" in reg


def test_registry_rows_need_reason_owner_and_unexpired_date(tmp_path):
    f = tmp_path / "r.txt"
    f.write_text("a\t原因\t谁\t2027-01-01\n"            # 好行
                 "b\t原因\t谁\t2026-12-01\n"            # 过期
                 "c\t\t谁\t2027-01-01\n"                # 缺原因
                 "d\t原因\t\t2027-01-01\n"              # 缺登记人
                 "e\t原因\t谁\n"                         # 缺到期日
                 "f\t原因\t谁\t明年\n", encoding="utf-8")  # 日期写错
    assert G.read_registry(str(f), today="2026-12-28") == {"a"}
    assert G.read_registry(str(f), today="2027-02-01") is None                 # 全过期＝读不到＝不许真写
    assert not G.allow_real_write("gm4-v204s", False, G.read_registry(str(f), today="2026-12-28"))[0]


def test_both_workflows_run_guard_before_install():
    import yaml
    root = _p.parents[1] / ".github" / "workflows"
    for name, job in (("collect-all.yml", "collect"), ("land-web.yml", "round")):
        d = yaml.safe_load((root / name).read_text(encoding="utf-8"))
        steps = d["jobs"][job]["steps"]
        names = [s.get("name", "") for s in steps]
        gi = next(i for i, n in enumerate(names) if "真写防呆" in n)
        ii = next(i for i, s in enumerate(steps) if "pip install" in str(s.get("run", "")))
        assert gi < ii, name                                    # 装代码之前
        assert "ref_guard.py" in steps[gi]["run"] and "--verify-checkout" in steps[gi]["run"]
    land = yaml.safe_load((root / "land-web.yml").read_text(encoding="utf-8"))["jobs"]["round"]["steps"]
    assert any(s.get("env", {}).get("GUARD_REF") == "${{ env.MANAGER_TAG }}" for s in land)       # land-web 核的是 MANAGER_TAG，不是工作流 ref
    col = yaml.safe_load((root / "collect-all.yml").read_text(encoding="utf-8"))["jobs"]["collect"]["steps"]
    assert any(s.get("env", {}).get("GUARD_REF") == "${{ github.ref_name }}" for s in col)


def test_tag_shaped_branch_does_not_pass_head_check():
    h = "a" * 40
    branch_only = f"{h}\trefs/heads/v9.9.9\n"
    assert not G.head_matches("v9.9.9", h, branch_only)[0]            # 分支叫 v9.9.9：不认
    real_tag = f"{'b' * 40}\trefs/tags/v9.9.9\n{h}\trefs/tags/v9.9.9^{{}}\n"
    assert G.head_matches("v9.9.9", h, real_tag)[0]                    # 真 tag（剥壳后的提交）才放行
    assert not G.head_matches("v9.9.9", "c" * 40, real_tag)[0]         # HEAD 不是 tag 指的提交
    assert G.head_matches("gm4-v204s", h, f"{h}\trefs/heads/gm4-v204s\n")[0]
    assert not G.head_matches("gm4-v204s", h, f"{h}\trefs/tags/gm4-v204s\n")[0]      # 登记分支只认 heads


def test_registry_five_columns_30_days_and_legacy_transition(tmp_path):
    f = tmp_path / "r.txt"
    f.write_text("new\t原因\t谁\t2027-01-10\t2026-12-28\n"          # 五列好行（≤30 天）
                 "far\t原因\t谁\t2027-03-01\t2026-12-28\n"          # 到期日超 30 天
                 "noref\t原因\t谁\t2027-01-10\t\n"                   # 五列但出处空：按旧四列算
                 "old\t原因\t谁\t2027-01-10\n", encoding="utf-8")    # 旧四列
    assert G.read_registry(str(f), today="2026-12-28") == {"new", "noref", "old"}     # 过渡期内旧行仍认
    assert G.read_registry(str(f), today="2027-01-12") is None or "old" not in G.read_registry(str(f), today="2027-01-12")
    # 过渡期后旧四列行不认
    g = G.read_registry(str(f), today="2027-01-05")
    assert "far" not in (g or set()) and "new" in g

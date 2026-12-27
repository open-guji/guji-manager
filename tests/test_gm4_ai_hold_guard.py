"""取表删行闸（scripts/ai_hold_guard.py）：取不到基线停落、掉半整轮拦、掉一成补回被删行（挡类）、已核提交放行、放类表不补回。"""
import importlib.util, json, pathlib
spec = importlib.util.spec_from_file_location("g", pathlib.Path(__file__).resolve().parent.parent / "scripts" / "ai_hold_guard.py")
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)


def fake(history, versions):
    """history: [sha 新→旧]；versions: {sha: 文本}。"""
    def gh(*a):
        u = a[0]
        if "/commits?" in u:
            return json.dumps([{"sha": s, "commit": {"committer": {"date": "2099-01-01T00:00:00Z" if s != "old" else "2000-01-01T00:00:00Z"}}} for s in history])
        ref = u.split("ref=")[1]
        return versions.get(ref)
    return gh


ROWS = [f"书\tws\t{i}" for i in range(20)]


def run(tmp_path, name, hist, vers, newrows, ver_text=None):
    p = tmp_path / "new.tsv"; p.write_text("\n".join(newrows) + "\n", encoding="utf-8")
    vp = None
    if ver_text is not None:
        vp = tmp_path / "ver.txt"; vp.write_text(ver_text, encoding="utf-8")
    msgs = []
    rc, back = g.guard("r/r", name, str(p), str(vp) if vp else None, gh=fake(hist, vers), out=msgs.append)
    return rc, back, p.read_text(encoding="utf-8").splitlines(), msgs


def test_no_history_fails(tmp_path):
    p = tmp_path / "n.tsv"; p.write_text("a\n", encoding="utf-8")
    assert g.guard("r/r", "不落人裁格.tsv", str(p), None, gh=lambda *a: None, out=lambda m: None)[0] == 1


def test_missing_commit_content_fails(tmp_path):
    rc, *_ = run(tmp_path, "不落人裁格.tsv", ["c2", "c1"], {"c2": "\n".join(ROWS[:18])}, ROWS[:18])
    assert rc == 1                                  # 上一版 c1 取不到：不放过去


def test_half_drop_fails(tmp_path):
    rc, *_ = run(tmp_path, "不落人裁格.tsv", ["c2", "c1"], {"c2": "\n".join(ROWS[:5]), "c1": "\n".join(ROWS)}, ROWS[:5])
    assert rc == 1


def test_ten_percent_drop_adds_back_block_table(tmp_path):
    rc, back, lines, _ = run(tmp_path, "停落名单-页.tsv", ["c2", "c1"], {"c2": "\n".join(ROWS[:17]), "c1": "\n".join(ROWS)}, ROWS[:17])
    assert rc == 0 and set(back) == set(ROWS[17:]) and set(ROWS[17:]) <= set(lines)


def test_verified_commit_not_added_back(tmp_path):
    rc, back, lines, _ = run(tmp_path, "不落人裁格.tsv", ["abcdef123456", "c1"], {"abcdef123456": "\n".join(ROWS[:17]), "c1": "\n".join(ROWS)}, ROWS[:17], ver_text="abcdef1\tok\n")
    assert rc == 0 and back == []


def test_allow_table_half_drop_not_fatal(tmp_path):
    rc, back, *_ = run(tmp_path, "框几何不同页.tsv", ["c2", "c1"], {"c2": "\n".join(ROWS[:5]), "c1": "\n".join(ROWS)}, ROWS[:5])
    assert rc == 0 and back == []


def test_allow_table_not_added_back(tmp_path):
    rc, back, lines, _ = run(tmp_path, "已复核批.tsv", ["c2", "c1"], {"c2": "\n".join(ROWS[:17]), "c1": "\n".join(ROWS)}, ROWS[:17])
    assert rc == 0 and back == []


def test_small_table_single_row_removal_blocked(tmp_path):
    rc, back, *_ = run(tmp_path, "夹注格AI暂停.txt", ["c2", "c1"], {"c2": "# h", "c1": "# h\non"}, ["# h"])
    assert rc == 0 and back == ["on"]


def test_small_normal_drop_ok(tmp_path):
    rc, back, *_ = run(tmp_path, "不落人裁格.tsv", ["c2", "c1"], {"c2": "\n".join(ROWS[:19]), "c1": "\n".join(ROWS)}, ROWS[:19])
    assert rc == 0 and back == []                   # 20→19 不到一成


def test_blocks_same_as_manager():
    """scripts/ai_hold_guard.py 的挡类表清单必须和 guji_manager.ai_hold_guard.BLOCKS 一致（只许多一个过渡项 暂缓册.tsv）。"""
    import importlib.util
    import pathlib
    from guji_manager import ai_hold_guard as M
    spec = importlib.util.spec_from_file_location("gm4_scripts_ai_hold_guard", pathlib.Path(__file__).resolve().parent.parent / "scripts" / "ai_hold_guard.py")
    S = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(S)
    assert set(S.BLOCKS) - set(M.BLOCKS) <= {"暂缓册.tsv"}, set(S.BLOCKS) ^ set(M.BLOCKS)
    assert set(M.BLOCKS) <= set(S.BLOCKS), set(M.BLOCKS) - set(S.BLOCKS)
    assert "账校准登记表.tsv" in S.BLOCKS

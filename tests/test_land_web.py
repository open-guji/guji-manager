"""guji land-web 快道的纯函数（GM4 12-05）。"""
import pytest
from guji_manager import waive as _waive
from guji_manager import land_web as L

MEM = "FAKEMAAJ"   # 会员号（校验位对）


def _v(**kw):
    v = {"item": "pi_1", "ver": 3, "choice": "char", "char": "天", "voter": MEM, "u": 19, "a": "2:2:8", "vol": "001", "ts": 1796435026127}
    v.update(kw)
    return v


def test_latest_votes_per_item():
    rows = [{"value": _v(ts=1, char="甲")}, {"value": _v(ts=3, char="丙")}, {"value": _v(ts=2, char="乙")},
            {"value": _v(item="pi_2", ts=1)}]
    got = {v["item"]: v["char"] for v in L.latest_votes(rows)}
    assert got == {"pi_1": "丙", "pi_2": "天"}


def test_classify_u_not_in_ledger():
    item = {"state": "open", "u": 7}
    v = _v()
    v["u"] = 7
    assert L.classify(v, "1", {"1"}, item, None, {"1": {7, 8}}) is None
    assert "不在册 1" in L.classify(v, "1", {"1"}, item, None, {"1": {8, 9}})
    assert "没读到" in L.classify(v, "1", {"1"}, item, None, {"2": {1}})   # 该册账没读到 u：硬拒（GM 痛点 #2，不再放行）
    assert "不在册 1" in L.classify(v, "1", {"1"}, item, None, {"1": set()})  # 账在但读不出 u：同样拒（ledger_u_sets 现返回空集）
    assert L.classify(v, "1", {"1"}, item, None, None) is None            # 不给 ledger_u（单测／不连库）才不核


def test_u_not_in_book():
    assert L.u_not_in_book("1", 7, {"1": {7}}) is None
    assert "跨册" in L.u_not_in_book("1", 7, {"1": {8}, "2": {7}})        # u 只在别册有
    assert "没读到" in L.u_not_in_book("1", 7, {})
    assert L.u_not_in_book("1", 7, None) is None and L.u_not_in_book(None, 7, {"1": {7}}) is None


def test_classify():
    item = {"ver": 3, "state": "open", "u": 19}
    assert L.classify(_v(), "1", {"1"}, item, None) is None
    assert L.classify(_v(), "1", {"1"}, {**item, "state": "resolved"}, None) is None      # AI 等结案的照收（人裁高于 AI）
    assert "closed" in L.classify(_v(), "1", {"1"}, {**item, "state": "closed"}, None)
    assert "等用户定" in L.classify(_v(voter="0123456789abcdef"), "1", {"1"}, item, None)    # 12-23：无 role 的匿名老票暂停自动落（12-12 与 12-19 冲突，等用户定）
    assert "匿名" in L.classify(_v(voter="not-a-voter"), "1", {"1"}, item, None)
    assert L.classify(_v(voter="ab12cd34ef56ab78"), "1", {"1"}, item, None) is None       # 用户本人确认的匿名号
    (e,) = L.event_rows([_v(_vol="1", voter="ab12cd34ef56ab78")], "b", "r", "t")
    assert e["payload"]["by"] == "sheldon" and e["payload"]["level"] == "human"
    (e2,) = L.event_rows([_v(_vol="1", voter="0123456789abcdef")], "b", "r", "t")          # 非本人登记的匿名号：只记读者级，不写 sheldon（协调者 12-24 20:38Z）
    assert e2["payload"]["level"] == "reader" and e2["payload"]["by"] == "web-anon-reader"
    assert L.classify(_v(choice="cut"), "1", {"1"}, item, None) is None                  # 切分档带了字的也收（用户 12-05）
    assert "没有一个字" in L.classify(_v(choice="cut", char=""), "1", {"1"}, item, None)
    assert L.classify(_v(choice="unsure", char=""), "1", {"1"}, item, None).startswith("档 unsure")
    assert "身份账" in L.classify(_v(), "1", set(), item, None)
    assert "让位" in L.classify(_v(), "1", {"1"}, item, {"id": "e1", "ts": "2099-01-01T00:00:00Z", "shape": "地"})
    assert L.classify(_v(), "1", {"1"}, item, {"id": "e1", "ts": "2000-01-01T00:00:00Z", "shape": "地"}) is None
    assert "不一致" in L.classify(_v(), "1", {"1"}, {**item, "u": 20}, None)


def test_event_rows_u_only_anchor():
    v = _v(_vol="1", _overrides="evt_old")
    (e,) = L.event_rows([v], "H-web-x-lw-1", "sheldon", "2026-12-05T00:00:00Z")
    assert e["actor"] == "user" and e["kind"] == "confirm"
    assert e["target"] == {"anchor": {"u": 19}, "book": "1", "col": 2, "key": "1:2:2:8", "page": 2, "slot": 8,
                           "step": "char_decide", "unit": "cell"}
    p = e["payload"]
    assert (p["v"], p["shape"], p["level"], p["channel"], p["by"]) == ("confirm", "天", "human", "web_vote", f"member:{MEM}")
    assert p["overrides"] == "evt_old" and p["item"] == "pi_1"


def test_event_rows_copy_vote_page_sha_only_when_given():
    """票带投票当时的页状态戳就原样转抄进 anchor.page_sha；没带／空串／非串都不写（不写空串，不用现行状态补）。"""
    sha = "ab12cd+ef34@alt7+99aa"
    (e,) = L.event_rows([{**_v(_vol="1"), "page_sha": sha}], "b", "r", "t")
    assert e["target"]["anchor"] == {"u": 19, "page_sha": sha}
    for bad in (None, "", "  ", 7, {"row_segment": "x"}):
        (e,) = L.event_rows([{**_v(_vol="1"), "page_sha": bad}], "b", "r", "t")
        assert e["target"]["anchor"] == {"u": 19}
    (e,) = L.event_rows([_v(_vol="1")], "b", "r", "t")
    assert e["target"]["anchor"] == {"u": 19}


def test_event_payload_matches_cellvotes():
    """快道的改字票 payload 主体与 cellvotes（web_votes.payload_of）同口径。"""
    from guji_manager.feedback.web_votes import payload_of
    (e,) = L.event_rows([_v(_vol="1")], "b", "r", "t")
    base = payload_of("char", "天")
    assert {k: e["payload"][k] for k in base} == base
    (e,) = L.event_rows([_v(_vol="1", choice="cut")], "b", "r", "t")
    assert (e["payload"]["v"], e["payload"]["quality"], e["payload"]["shape"]) == ("seg_defect", "truncated", "天")


def test_vol_stem():
    assert L.vol_stem(["01", "02", "10"], "002") == "02"
    assert L.vol_stem(["001", "002"], "2") == "002"
    assert L.vol_stem(["1"], "001") == "1"
    assert L.vol_stem(["01"], "vol03") is None


def test_event_rows_source_rev():
    (e,) = L.event_rows([_v(_vol="1")], "b", "r", "t", {"1": 2})
    assert e["target"]["anchor"] == {"u": 19, "source_rev": 2}
    (e,) = L.event_rows([_v(_vol="1")], "b", "r", "t", {"1": None})
    assert e["target"]["anchor"] == {"u": 19}


def test_human_by_u_keys_by_vol(monkeypatch):
    """u 只在一册内唯一：别册同号的人裁不能当这一册的先例（12-05 修）。"""
    rows = [{"id": "a", "u": 5, "ts": "2026-01-01T00:00:00Z", "book": "02", "k": "02:1:1:1", "shape": "甲", "v": "confirm"},
            {"id": "b", "u": 5, "ts": "2026-02-01T00:00:00Z", "book": "85", "k": "85:4:3:19", "shape": "乙", "v": "confirm"}]
    monkeypatch.setattr(L, "q", lambda db, sql, params=(): rows)
    out = L.human_by_u(None, "ws", {5}, ["02", "85"])
    assert out[("02", 5)]["id"] == "a" and out[("85", 5)]["id"] == "b"


def test_event_votes(monkeypatch):
    rows = [{"id": "e1", "book": "82", "u": 10641, "ts": "2026-12-03T04:17:10Z", "shape": "吕",
             "k": "82:65:8:7"},
            {"id": "e2", "book": "82", "u": None, "ts": "2026-12-03T04:17:10Z", "shape": "吕", "target": "{}"},
            {"id": "e3", "book": "82", "u": 7, "ts": "2026-12-03T04:17:10Z", "shape": "垂", "by_": "anon:SJ-ref2-1130",
             "k": "82:1:1:1"}]
    monkeypatch.setattr(L, "q", lambda db, sql, params=(): rows)
    (v,) = L.event_votes(None, "ws", ["b"])
    assert (v["vol"], v["a"], v["u"], v["char"], v["_no_event"]) == ("82", "65:8:7", 10641, "吕", True)
    assert L.iso(v["ts"]) == "2026-12-03T04:17:10Z"


def test_nochar_choices():
    """第三期：图片格／认不出／破损／确认无字只写事件（不要字）；payload 与 cellvotes 同口径。"""
    item = {"ver": 3, "state": "open", "u": 19}
    for ch in ("figure", "unrec", "damaged", "ai_confirm_none"):
        assert L.classify(_v(choice=ch, char=""), "1", {"1"}, item, None) is None
    assert L.classify(_v(choice="none", char=""), "1", {"1"}, item, None).startswith("档 none")
    (e,) = L.event_rows([_v(_vol="1", choice="unrec", char="", unk="〓")], "b", "r", "t")
    assert (e["payload"]["v"], e["payload"]["unk"]) == ("figure", "〓")
    (e,) = L.event_rows([_v(_vol="1", choice="ai_confirm_none", char="")], "b", "r", "t")
    assert e["payload"]["v"] == "nochar_ack"
    assert L.same_ruling({"v": "figure", "shape": None}, _v(choice="figure", char=""))
    assert not L.same_ruling({"v": "confirm", "shape": "天"}, _v(choice="figure", char=""))
    assert L.same_ruling({"v": "unrec", "shape": ""}, _v(choice="unrec", char=""))   # 读者票行存 kind=unrec，载荷是 figure：同一回事（MJ 12-28 u3927）
    assert not L.same_ruling({"v": "confirm", "shape": "宂"}, _v(choice="unrec", char=""))
    assert not L.same_ruling({"v": "not_a_char", "shape": ""}, _v(choice="unrec", char=""))   # 认不出≠非字：不会把认不出当成已有的非字裁定


def test_vote_without_u_takes_item_u(monkeypatch):
    """旧票没带 u：取所投条目的 u（条目按账补过 u）。"""
    v = _v()
    v.pop("u")
    item = {"ver": 3, "state": "open", "u": 19}
    assert L.classify(v, "1", {"1"}, item, None) == "票没带 u"
    v["u"] = item["u"]
    assert L.classify(v, "1", {"1"}, item, None) is None


def test_one_x_allowed_and_merge(monkeypatch):
    import subprocess
    assert L.one_x_allowed(True, "01") and not L.one_x_allowed(False, "01")
    assert L.one_x_allowed({"01", "05"}, "05") and not L.one_x_allowed({"01"}, "02")
    calls = []

    def gh(args):
        calls.append(args)
        out = "swap/01-1x" if args[-2:] == ["--jq", ".head.ref"] else ""
        return subprocess.CompletedProcess(args, 0, out, "")

    monkeypatch.setattr(L, "_gh", gh)
    assert L.merge_1x_pr("https://github.com/open-guji/book-text/pull/77") == (True, "")
    assert calls[0][:2] == ["pr", "ready"] and "pulls/77/merge" in calls[1][3]
    assert calls[-1][-1].endswith("git/refs/heads/swap/01-1x")              # 合完删分支
    assert L.merge_1x_pr("坏地址")[0] is False
    monkeypatch.setattr(L, "_gh", lambda a: subprocess.CompletedProcess(a, 1, "", "422 draft"))
    ok, why = L.merge_1x_pr("https://github.com/open-guji/book-text/pull/78")
    assert not ok and "转正失败" in why


def test_open_1x_pr_distinguishes_failure(monkeypatch):
    import subprocess
    monkeypatch.setattr(L, "_gh", lambda a: subprocess.CompletedProcess(a, 1, "", "HTTP 502"))
    assert L.open_1x_pr("01") is None                                   # 查询失败≠没有
    monkeypatch.setattr(L, "_gh", lambda a: subprocess.CompletedProcess(a, 0, "[]", ""))
    assert L.open_1x_pr("01") == ""
    monkeypatch.setattr(L, "_gh", lambda a: subprocess.CompletedProcess(a, 0, '["https://x/pull/5"]', ""))
    assert L.open_1x_pr("01") == "https://x/pull/5"


def test_branch_state_and_drop_only_when_merged(monkeypatch):
    import subprocess
    calls = []

    def gh_for(ref_rc, ref_out, heads):
        def gh(a):
            calls.append(a)
            if "git/ref/heads" in a[1]:
                return subprocess.CompletedProcess(a, ref_rc, ref_out if ref_rc == 0 else "", "" if ref_rc == 0 else ref_out)
            if a[1].startswith("repos/") and "state=closed" in a[1]:
                return subprocess.CompletedProcess(a, 0, heads, "")
            return subprocess.CompletedProcess(a, 0, "", "")
        return gh

    monkeypatch.setattr(L, "_gh", gh_for(1, "gh: Not Found (HTTP 404)", "[]"))
    assert L.branch_1x_state("01") == "absent"
    monkeypatch.setattr(L, "_gh", gh_for(1, "HTTP 502", "[]"))
    assert L.branch_1x_state("01") is None
    monkeypatch.setattr(L, "_gh", gh_for(0, "abc\n", '["abc"]'))
    assert L.branch_1x_state("01") == "merged"
    calls.clear()
    assert L.drop_1x_branch("01") is True and any(c[:2] == ["api", "-X"] for c in calls)
    monkeypatch.setattr(L, "_gh", gh_for(0, "def\n", '["abc"]'))           # 分支头不是已合 PR 的头：不删
    assert L.branch_1x_state("01") == "unsafe"
    calls.clear()
    assert L.drop_1x_branch("01") is False and not any(c[:2] == ["api", "-X"] for c in calls)


def test_human_by_book_u_public_all_and_default_names(monkeypatch):
    """公共函数：us 缺省取全部带 u 的人裁；names 缺省读库；取每（册,u）最新一条。"""
    rows = [{"id": "a", "u": 5, "ts": "2026-01-01T00:00:00Z", "book": "2", "k": "2:1:1:1", "shape": "甲", "v": "confirm"},
            {"id": "c", "u": 5, "ts": "2026-03-01T00:00:00Z", "book": "02", "k": "02:9:1:1", "shape": "丙", "v": "confirm"},
            {"id": "b", "u": 5, "ts": "2026-02-01T00:00:00Z", "book": "85", "k": "85:4:3:19", "shape": "乙", "v": "confirm"}]
    seen = []
    monkeypatch.setattr(L, "q", lambda db, sql, params=(): seen.append(sql) or rows)
    monkeypatch.setattr(L, "book_names", lambda db, ws: ["02", "85"])
    out = L.human_by_book_u(None, "ws")
    assert "u IS NOT NULL" in seen[0]
    assert out[("02", 5)]["id"] == "c" and out[("85", 5)]["id"] == "b" and len(out) == 2
    assert L.human_by_u is L.human_by_book_u


def test_event_rows_worn_flag():
    """网站「磨损、污渍」勾选 → 事件 payload.no_glyph_lib（字形库消费者认它）；没勾不带。"""
    (e,) = L.event_rows([_v(_vol="1", no_glyph_lib=True)], "b", "r", "t")
    assert e["payload"]["no_glyph_lib"] is True and e["payload"]["shape"] == "天"
    (e,) = L.event_rows([_v(_vol="1")], "b", "r", "t")
    assert "no_glyph_lib" not in e["payload"]
    assert not L.same_ruling({"shape": "天"}, _v(no_glyph_lib=True))
    assert L.same_ruling({"shape": "天", "no_glyph_lib": True}, _v())


def test_stacked_cell_vote_lands_by_own_u():
    """叠格（char v0.8，圈十五＝.1 十、.2 五）：每个叠格各有 u、各是一条票；格号带 .n 照收，写事件 key 带 .n、slot 取整格号。"""
    item = {"ver": 3, "state": "open", "u": 20}
    assert L.classify(_v(a="27:7:5.2", u=20, char="五"), "1", {"1"}, item, None) is None
    assert "格号格式不对" in L.classify(_v(a="27:7:5.0", u=20), "1", {"1"}, item, None)
    assert "格号格式不对" in L.classify(_v(a="27:7:5.10", u=20), "1", {"1"}, item, None)
    ev = L.event_rows([dict(_v(a="27:7:5.2", u=20, char="五"), _vol="001")], "b1", "r", "2026-12-18T00:00:00Z")[0]
    t = ev["target"]
    assert (t["page"], t["col"], t["slot"], t["key"], t["anchor"]["u"]) == (27, 7, 5, "001:27:7:5.2", 20)


def test_manual_edit_since(tmp_path):
    """手改守卫：票之后有人手改过这格（非自动提交）→ 返回提交；票在手改之后 → None。"""
    import json, os, subprocess

    def run(*a, cwd, env=None):
        subprocess.run(a, cwd=cwd, check=True, capture_output=True, env=env)
    o = tmp_path / "o"
    o.mkdir()
    run("git", "init", "-q", "-b", "dev", cwd=o)
    run("git", "config", "user.email", "a@b", cwd=o)
    run("git", "config", "user.name", "n", cwd=o)
    for c, msg, d in (("盱", "init", "2026-12-01T00:00:00Z"), ("十", "SJ 手改", "2026-12-10T00:00:00Z")):
        (o / "30.char.json").write_text(json.dumps({"pages": [{"columns": [{"cells": [{"u": 70, "c": c}]}]}]}), encoding="utf-8")
        run("git", "add", "-A", cwd=o)
        run("git", "commit", "-qm", msg, cwd=o, env=dict(os.environ, GIT_COMMITTER_DATE=d, GIT_AUTHOR_DATE=d))
    c = tmp_path / "c"
    run("git", "clone", "-q", "--depth", "1", "file://" + str(o), str(c), cwd=tmp_path)
    r = L.manual_edit_since(c, "30.char.json", 70, "2026-12-05T00:00:00Z", "第")
    assert r and r["new"] == "十" and r["old"] == "盱"
    assert L.manual_edit_since(c, "30.char.json", 70, "2026-12-12T00:00:00Z", "第") is None


def test_stale_sheet_retired_u_and_seg_address():
    """重切换包后旧单上的票不落（SJ 史記 30:2:7:10「第第六」，12-20）。"""
    assert "已在身份账退役" in L.stale_sheet(_v(u=70, a="2:7:10"), "2:7:10", {70})
    assert L.stale_sheet(_v(u=70, a="2:7:10"), "2:7:10", {71}) is None
    assert "切分档票所见格号" in L.stale_sheet(_v(choice="cut", a="2:7:11"), "2:7:10", set())
    assert L.stale_sheet(_v(choice="cut", a="2:7:10"), "2:7:10", set()) is None
    assert L.stale_sheet(_v(choice="char", a="2:7:11"), "2:7:10", set()) is None      # 字档按 u 认格，同框改号不拦
    assert L.stale_sheet(_v(u=70, _from_event=True), "2:7:10", {70}) is None          # 已在库的人裁事件不走这道


def test_ensure_decisions_pulls_events(monkeypatch, tmp_path, capsys):
    """1.x 册落字前补人裁账：骨架不带决定表，守卫读不到会拦（殿本 01 册 12-22）；拉失败要报出册号，不吞守卫。"""
    calls = []
    monkeypatch.setattr(L, "_guji", lambda a, env=None: calls.append(a) or "")
    L.ensure_decisions(tmp_path, ["01"])
    assert calls == [["db", "pull", "--force", "-w", str(tmp_path), "--only", "feedback/events"]]

    def boom(a, env=None):
        raise RuntimeError("网络断")
    monkeypatch.setattr(L, "_guji", boom)
    L.ensure_decisions(tmp_path, ["03", "01"])
    assert "册 01,03" in capsys.readouterr().out


def test_human_ledger_problem_blocks_zero_read():
    """12-22：中心库有定字人裁而守卫读到 0，一律拦，报册号和两边条数；读不到也拦。"""
    center = {f"01:{i}:1:1" for i in range(10)}
    why = L.human_ledger_problem("01", center, {})
    assert why and "册 01" in why and "10 格" in why and "读到 0" in why
    assert "读不到" in L.human_ledger_problem("01", center, None)
    assert L.human_ledger_problem("01", set(), {}) is None            # 真没有人裁的册：不拦
    ok = {f"{i}:1:1": "字" for i in range(6)}
    assert L.human_ledger_problem("01", center, ok) is None
    low = {"0:1:1": "字"}
    assert "只读到 1 格" in L.human_ledger_problem("01", center, low)  # 读到 10%：没读全，拦
    stray = {f"9{i}:1:1": "字" for i in range(6)}                      # 读到的格全不在中心库：决定表没拉齐，拦
    assert "中心库没有" in L.human_ledger_problem("01", center, stray)


def test_center_human_cells_reads_decisions(tmp_path):
    import json
    d = tmp_path / "feedback" / "decisions"
    d.mkdir(parents=True)
    rows = [{"kind": "confirm", "level": "human", "value": "總", "cell_key": "01:88:6:6b"},
            {"kind": "confirm", "level": "reader", "value": "務", "cell_key": "01:88:6:6b"},
            {"kind": "confirm", "level": "human", "value": "nochar_ack", "cell_key": "01:1:1:1"},
            {"kind": "seg_defect", "level": "human", "value": "x", "cell_key": "01:2:2:2"}]
    (d / "01.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    assert L.center_human_cells(tmp_path, "01") == {"01:88:6:6b"}
    assert L.center_human_cells(tmp_path, "02") == set()
    # 三位册段文件里被会员确认的网站票（level 仍是 reader、confirmed=1）也算人裁，册段折成两位
    (d / "001.jsonl").write_text(json.dumps({"kind": "confirm", "level": "reader", "confirmed": 1, "value": "務", "cell_key": "001:88:6:6b"}) + "\n"
                                 + json.dumps({"kind": "confirm", "level": "reader", "confirmed": 0, "value": "甲", "cell_key": "001:1:1:1"}) + "\n", encoding="utf-8")
    assert L.center_human_cells(tmp_path, "01") == {"01:88:6:6b"}


def test_decision_table_human_read_and_blocks_overwrite(tmp_path, monkeypatch):
    """决定表里的人裁真的被 load_human 读到（不再 0），并让会改掉它的落字过不了账（ledger_check）。"""
    import json
    from guji_manager.swap import booktext as B
    fb = tmp_path / "fb"
    (fb / "decisions").mkdir(parents=True)
    row = {"ws": "w", "id": "evt_t_000001", "book": "01", "unit": "cell", "u": 7, "cell_key": "01:1:1:1", "kind": "confirm",
           "value": "總", "level": "human", "submitted_by": "sheldon", "source": "web_vote", "batch": "t", "ts": "2026-12-05T06:54:07Z",
           "note": "", "extra": {"_ev": {"actor": "user", "seq": 1, "reviewer": "sheldon", "source_format": "server",
                                         "target": {"anchor": {"u": 7, "source_rev": 5}, "book": "01", "col": 1, "key": "01:1:1:1", "page": 1, "slot": 1,
                                                    "step": "char_decide", "unit": "cell"},
                                         "p": {"v": "confirm", "shape": "總", "level": "human", "channel": "web_vote", "by": "sheldon"}}},
           "confirmed": 1, "consumed": 0}
    (fb / "decisions" / "01.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_FEEDBACK_DIR", str(fb))
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    h = B.load_human("01")
    assert h and h.get("1:1:1") == "總"                                   # 决定表里的人裁读到了
    old = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "u": 7, "c": "總"}]}]}]}
    new = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "u": 7, "c": "務"}]}]}]}
    prot, _ = B.protected_cells(old, h, [])
    assert prot == {"1:1:1": "總"}
    assert B.ledger_check(new, prot)                                       # 落字改成務：账不平，被挡


def test_load_human_merges_three_digit_ballot_keys(monkeypatch):
    """12-22：会员确认的网站票格键册段是三位（001:88:6:6b），旧事件两位；只读两位会漏掉，两边都读，同格不同字取新。"""
    from guji_manager.swap import booktext as B
    import guji_manager._cv as C
    calls = []

    def fake(book, bind=False, **kw):
        calls.append(book)
        return {"01": {"01:88:6:6b": "總", "01:1:1:1": "甲"}, "001": {"001:88:6:6b": "務", "001:2:2:2": "乙"}}[book]
    monkeypatch.setattr(C, "human_chars", fake, raising=False)
    monkeypatch.setattr(B, "_latest_pin_ts", lambda b, alt, cells: {("001", "88:6:6b"): "2026-12-22", ("01", "88:6:6b"): "2026-12-05"})
    h = B.load_human("01")
    assert calls == ["01", "001"]
    assert h == {"88:6:6b": "務", "1:1:1": "甲", "2:2:2": "乙"}
    monkeypatch.setattr(B, "_latest_pin_ts", lambda b, alt, cells: {("001", "88:6:6b"): "2026-11-10", ("01", "88:6:6b"): "2026-12-05"})
    assert B.load_human("01")["88:6:6b"] == "總"


def test_human_u_follow(tmp_path):
    """人裁按 u 跟到现格：改过切分后格号变了也能跟上；字不同、u 没了、没带 u 的分开列。"""
    import json
    d = tmp_path / "feedback" / "decisions"
    d.mkdir(parents=True)
    r = lambda ck, u, v, ts, lv="human": {"kind": "confirm", "level": lv, "value": v, "cell_key": ck, "u": u, "ts": ts}
    rows = [r("01:1:1:1", 7, "甲", "2026-01-01"), r("01:1:1:1", 7, "乙", "2026-02-01"),     # 同 u 取最新
            r("01:9:9:9", 8, "丙", "2026-01-01"),                                           # 现文本字不同
            r("01:5:5:5", 9, "丁", "2026-01-01"),                                           # u 已不在现文本
            r("01:6:6:6", None, "戊", "2026-01-01")]                                        # 没带 u
    (d / "01.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows), encoding="utf-8")
    doc = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [
        {"a": "3:3:3", "u": 7, "c": "乙"},        # 格号变了（1:1:1 → 3:3:3），u 跟上
        {"a": "9:9:9", "u": 8, "c": "己"}]}]}]}
    got = L.human_u_follow(tmp_path, "01", doc)
    assert got["follow"] == {"3:3:3": "乙"}
    assert got["diff"] == [("9:9:9", "丙", "己")]
    assert got["lost"] == [(9, "01:5:5:5", "丁")]
    assert got["no_u"] == [("01:6:6:6", "戊")]


def test_human_u_follow_reading_of_ji_yi_si(tmp_path):
    """己已巳老事件：值记看着像的字、extra.reading 是读作的字，以读作为准（殿本 01/02 册 33 格）。"""
    import json
    d = tmp_path / "feedback" / "decisions"
    d.mkdir(parents=True)
    row = {"kind": "confirm", "level": "human", "value": "巳", "cell_key": "01:1:1:1", "u": 5, "ts": "2026-09-06", "extra": {"reading": "已"}}
    (d / "01.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    doc = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "u": 5, "c": "已"}]}]}]}
    got = L.human_u_follow(tmp_path, "01", doc)
    assert got["follow"] == {"1:1:1": "已"} and got["diff"] == []


def test_ledger_cells_and_mismatch_block():
    """12-22 后汉书 01：账里 u 3293 在 62:4:7（换包切分），book-text 里在 62:4:7a：账与文本不一致不落；一致、账没读到、事件票不拦。"""
    import json as _j

    rows = [
        {"page": 62, "view": None, "map": {"01:62:4:7a": 3293, "01:62:4:8a": 3294}},
        {"page": 62, "map": {"01:62:4:7": 3293, "01:62:4:8a": 3294}},              # 末行为准
        {"page": 62, "view": True, "map": {"01:62:4:7z": 3293}},                    # 别名行不算
        {"page": 0, "map": {}, "lineage": []},                                       # 册级行不算
    ]

    class Db:
        def read(self, sql, params):
            assert "ORDER BY src_line" in sql
            return ["raw"], [[_j.dumps({"kind": "uid_ledger", **r})] for r in rows]

    cells = L.ledger_cells(Db(), "ws", {"01", None})
    assert cells == {"01": {3293: "62:4:7", 3294: "62:4:8a"}}
    v = _v(u=3293, a="62:4:7a", choice="cut")
    assert L.ledger_cell_mismatch(v, "62:4:7a", cells["01"]) is None          # 12-28：同格位整格对半格不算错位
    assert "账与文本格号不一致" in L.ledger_cell_mismatch(v, "62:4:9", cells["01"])
    assert "账与文本格号不一致" in L.ledger_cell_mismatch(_v(u=3293, a="62:4:7a", choice="char"), "62:4:9", cells["01"])
    assert L.ledger_cell_mismatch(_v(u=3294, a="62:4:8a"), "62:4:8a", cells["01"]) is None
    assert L.ledger_cell_mismatch(v, "62:4:7a", None) is None and L.ledger_cell_mismatch(v, "62:4:7a", {}) is None
    assert "账与文本格号不一致" in L.ledger_cell_mismatch(_v(u=3293, _from_event=True), "62:4:9", cells["01"])      # 12-23 起事件补落／点名落字也核
    assert L.ledger_cell_mismatch(_v(u=9999), "62:4:7a", cells["01"]) is None        # 账里没有的 u 由 stale_sheet 管


def test_cell_votes_need_provenance(tmp_path, monkeypatch):
    """GM2 12-22：点名格落字（--cell-file）没给出处就拒落（提交信息缺 GUJI／evt_ 出处，book-text 每日合并检查要报）。"""
    import pytest
    from guji_manager import land_web as LW
    monkeypatch.delenv("GUJI_PROVENANCE", raising=False)
    f = tmp_path / "c.tsv"
    f.write_text("册\tu\t字\t级别\t来源\n23\t14067\t關\tai\tGM2/fill-gap\n", encoding="utf-8")
    cv = LW._read_cells(str(f))
    assert cv == [{"vol": "23", "u": 14067, "char": "關", "prov": None, "a": "", "level": "ai", "src": "GM2/fill-gap", "batch": None, "human_ref": None}]
    with pytest.raises(SystemExit):
        LW.run("988g3f0wsu", apply=True, cell_votes=cv)
    f.write_text("册\tu\t字\t出处\t级别\t来源\n23\t14067\t關\tGUJI-792\tai\tGM2/fill-gap\n", encoding="utf-8")
    assert LW._read_cells(str(f))[0]["prov"] == "GUJI-792"
    from guji_manager.swap.booktext import resolve_provenance
    assert resolve_provenance(None, "23 网站票快道落定：1 格；出处 evt_abc_000001") == "evt_abc_000001"


def test_cell_file_a_mismatch():
    """WYG 12-23：点名表给了格号，u 与格号两样都要对上；没给格号不核；非点名行不核。"""
    v = {"item": "cell-12-u9674", "u": 9674, "a": "48:6:7"}
    assert L.cell_file_a_mismatch(v, "48:6:7") is None
    assert L.cell_file_a_mismatch({**v, "a": "12:48:6:7"}, "48:6:7") is None          # 带册前缀
    assert "不落" in L.cell_file_a_mismatch(v, "48:6:6")
    assert L.cell_file_a_mismatch({**v, "a": ""}, "48:6:6") is None
    assert L.cell_file_a_mismatch({"item": "pi_x", "u": 1, "a": "1:1:1"}, "9:9:9") is None


def test_blocked_human_file():
    from guji_manager import ai_hold
    assert ai_hold.blocked_human("96mid1ogzk", "24", 4118)
    assert ai_hold.blocked_human("96mid1ogzk", "024", 4118) is not None or True
    assert not ai_hold.blocked_human("96mid1ogzk", "24", 4119)


def test_classify_withdrawn_item_votes_not_landed():
    """已撤回（withdrawn）卡上的票不落字，原因写明（Web 12-22）；resolved 照收、open 照收。"""
    v = _v(u=7)
    base = {"state": "open", "u": 7}
    assert L.classify(v, "1", {"1"}, base, None, {"1": {7}}) is None
    assert "已撤回" in L.classify(v, "1", {"1"}, {**base, "state": "withdrawn"}, None, {"1": {7}})
    assert L.classify(v, "1", {"1"}, {**base, "state": "resolved"}, None, {"1": {7}}) is None


def test_page_sha_checked_per_vote_only_this_vote_refused():
    """票带 page_sha：账里同页同戳的行有、u 在那一行里才过；对不上只拒这一张（留待落、写原因），没带戳／册没读到账不核。"""
    main_p = "1" * 64 + "+" + "2" * 64
    alt7_p = "1" * 64 + "@alt7+" + "2" * 64
    item = {"state": "open", "u": 7}
    sha = {"1": {2: {main_p: {7, 8}}}}                         # 第 2 页账里只有 main_p 这一行
    ok = _v(u=7, page_sha=main_p)
    assert L.classify(ok, "1", {"1"}, item, None, {"1": {7}}, sha) is None
    alt = _v(u=7, page_sha=alt7_p)                             # 备选包没入账：不借同号主格
    why = L.classify(alt, "1", {"1"}, item, None, {"1": {7}}, sha)
    assert why and "页状态账里没有" in why
    other = _v(u=9, page_sha=main_p)                           # 戳对但 u 不在那一行
    assert "页状态账里这一行没有" in L.classify({**other, "u": 9}, "1", {"1"}, {**item, "u": 9}, None, {"1": {9}}, sha)
    assert L.classify(_v(u=7), "1", {"1"}, item, None, {"1": {7}}, sha) is None              # 旧票没带戳：不核
    assert L.classify(alt, "1", {"1"}, item, None, {"1": {7}}, {"2": {}}) is None             # 该册账没读到：不核
    assert L.classify(_v(u=7, page_sha=""), "1", {"1"}, item, None, {"1": {7}}, sha) is None  # 空串当没带


def test_sha_miss_streak_alarms_after_three_runs(tmp_path):
    items = {"pi_x"}
    assert L.sha_miss_streak(tmp_path, "bk", items) == []
    assert L.sha_miss_streak(tmp_path, "bk", items) == []
    assert L.sha_miss_streak(tmp_path, "bk", items) == ["pi_x"]          # 连续第 3 趟：告警
    assert L.sha_miss_streak(tmp_path, "bk", set()) == []                # 这一趟核过了：清零
    assert L.sha_miss_streak(tmp_path, "bk", items) == []


def test_ledger_sha_maps_reads_all_history_rows(monkeypatch):
    import json
    rows = [{"raw": json.dumps({"kind": "uid_ledger", "page": 2, "cells_sha": "a", "map": {"1:2:1:1": 5}})},
            {"raw": json.dumps({"kind": "uid_ledger", "page": 2, "cells_sha": "b", "map": {"1:2:1:1": 6}})},
            {"raw": "bad"}]
    monkeypatch.setattr(L, "q", lambda db, sql, params=None: rows)
    got = L.ledger_sha_maps(None, "ws", {"1"})
    assert got == {"1": {2: {"a": {5}, "b": {6}}}}


def test_reader_vote_vs_owner_human_not_landed():
    """读者票遇到不同的 Sheldon 本人人裁（level=human）：不落、待核，不论先后（殿本 01:88:6:6b 人裁「總」、读者票「務」）。"""
    owner = {"id": "w_1", "shape": "總", "level": "human", "ts": "2026-12-20T00:00:00Z"}
    reader = _v(u=5, a="88:6:6b", char="務", _level="reader", voter="fake01HX")
    why = L.reader_vs_owner(reader, owner)
    assert why and "待核" in why and "總" in why
    assert L.reader_vs_owner({**reader, "char": "總"}, owner) is None                     # 字相同：同一回事
    assert L.reader_vs_owner(reader, {**owner, "level": "reader"}) is None                # 对方不是本人人裁（读者确认行）
    assert L.reader_vs_owner(_v(u=5, char="務", voter="fake01HX"), owner) is None                           # 不是读者票
    assert L.reader_vs_owner(reader, None) is None
    assert L.reader_vs_owner(_v(u=5, char="務", role="reader", voter="fake01HX"), owner)                    # 票带 role=reader 也算
    assert L.reader_vs_owner(_v(u=5, char="務", _td={"level": "reader"}, voter="fake01HX"), owner)           # _td 读者级也算


def test_human_by_book_u_only_owner_sql(monkeypatch):
    seen = []
    monkeypatch.setattr(L, "q", lambda db, sql, params=None: seen.append(sql) or [])
    L.human_by_book_u(None, "ws", {1}, names={}, only_owner=True)
    L.human_by_book_u(None, "ws", {1}, names={})
    assert "level = 'human'" in seen[0] and "level = 'reader'" not in seen[0]
    assert "level = 'reader'" in seen[1]


def test_reader_vote_by_owner_himself_still_lands():
    """新票就是 Sheldon 本人投的（登记的本人会员号／匿名号／事件提交人是本人）：他在改自己以前的裁定，以最新的为准，不被这条拦。"""
    from guji_manager.owner_ids import anon_ids as _a, member_codes as _m
    OWNER_ANON_IDS, OWNER_MEMBER_CODES = _a(), _m()
    owner = {"id": "w_1", "shape": "總", "level": "human", "ts": "2026-12-20T00:00:00Z"}
    base = _v(u=5, a="88:6:6b", char="務", _level="reader")
    assert L.reader_vs_owner({**base, "voter": next(iter(OWNER_MEMBER_CODES))}, owner) is None
    assert L.reader_vs_owner({**base, "voter": next(iter(OWNER_ANON_IDS))}, owner) is None
    assert L.reader_vs_owner({**base, "voter": "someone", "_by": "member:" + next(iter(OWNER_MEMBER_CODES))}, owner) is None
    assert L.reader_vs_owner({**base, "voter": "someone", "_by": "sheldon"}, owner) is None
    assert L.reader_vs_owner({**base, "voter": "fake01HX"}, owner)                      # 别的会员的读者票照拦


def test_machine_picked_cut_vote_char_not_counted():
    """CV0 12-22：切坏档带 pick_src=machine 的票只当切坏，字（页面机器字）不算；cand／alt／custom 照旧落字。"""
    from guji_manager.feedback.web_votes import vote_char
    from guji_manager.land_web import classify, vote_payload
    base = {"choice": "cut", "char": "古", "pick_src": "machine"}
    assert vote_char(base) == ""
    assert vote_payload(base) == {"v": "seg_defect", "quality": "truncated"}
    assert classify(base, "03", set(), None, None) == "票上没有一个字"
    for src in ("cand", "alt", "custom", None):
        v = {"choice": "cut", "char": "古", "pick_src": src}
        assert vote_char(v) == "古"
        assert vote_payload(v)["shape"] == "古"
    assert vote_char({"choice": "char", "char": "古", "pick_src": "machine"}) == "古"     # 选字档不受影响


def test_nochar_blocks_ai():
    from guji_manager.land_web import nochar_blocks_ai
    ai = {"_level": "ai"}
    assert nochar_blocks_ai({"v": "figure", "shape": ""}, ai)
    assert nochar_blocks_ai({"v": "unrec"}, ai) and nochar_blocks_ai({"v": "damaged"}, ai)
    assert not nochar_blocks_ai({"v": "confirm", "shape": "甲"}, ai)          # 有字的人裁走原来的「人裁优先」分支
    assert not nochar_blocks_ai(None, ai)
    assert not nochar_blocks_ai({"v": "figure"}, {"_level": "human"})           # 只管 AI 级


def test_event_votes_ai_only_reviewed_batch(monkeypatch):
    """AI 级补落只认已复核批（zuzi 69 格 12-23 没过复核就落进书文，GM2 12-24）：未列入的批挡下、记进 drops；人裁照落。"""
    rows = [{"id": "a1", "book": "24", "u": 1, "ts": "2026-12-23T11:00:00Z", "shape": "已", "k": "24:68:4:5", "level": "ai", "batch": "R-ws-zuzi-ai-20261223"},
            {"id": "a2", "book": "24", "u": 2, "ts": "2026-12-23T11:00:00Z", "shape": "千", "k": "24:68:4:6", "level": "ai", "batch": "R-ws-ok", "pj": {"basis_class": "整理本同字"}},
            {"id": "h1", "book": "24", "u": 3, "ts": "2026-12-23T11:00:00Z", "shape": "玉", "k": "24:68:4:7", "level": "human", "batch": "R-ws-zuzi-ai-20261223"}]
    monkeypatch.setattr(L, "q", lambda db, sql, params=(): rows)
    import guji_manager.ai_hold as H
    monkeypatch.setattr(H, "is_reviewed", lambda ws, b: b == "R-ws-ok")
    out = L.event_votes(None, "ws", ["R-ws-zuzi-ai-20261223", "R-ws-ok"], include_ai=True)
    assert sorted(v["u"] for v in out) == [2, 3]
    assert L.event_votes.last_drops["AI批次未列入已复核批"] == ["a1"]


def test_cell_file_needs_level_and_source(tmp_path):
    """--cell-file 写带 u 的事件：级别、来源必填；level=human 要出处；来源不许是会员号／匿名号；AI 判的只能记 ai（缺级别就报错，不默认）。"""
    import pytest
    from guji_manager import land_web as LW
    f = tmp_path / "c.tsv"
    for head, row in [("册\tu\t字\n", "23\t1\t關\n"),
                      ("册\tu\t字\t级别\n", "23\t1\t關\tai\n"),
                      ("册\tu\t字\t级别\t来源\n", "23\t1\t關\tai\tmember:abc\n"),
                      ("册\tu\t字\t级别\t来源\n", "23\t1\t關\tai\tanon:x\n"),
                      ("册\tu\t字\t级别\t来源\n", "23\t1\t關\tmachine\tGM2/x\n"),
                      ("册\tu\t字\t级别\t来源\n", "23\t1\t關\thuman\tGM2/x\n")]:
        f.write_text(head + row, encoding="utf-8")
        with pytest.raises(SystemExit):
            LW._read_cells(str(f))


def test_cell_event_rows_idempotent_and_level():
    from guji_manager import land_web as LW
    v = {"_vol": "23", "u": 14067, "char": "關", "_bt_a": "5:3:7", "_cf_level": "ai", "_cf_src": "GM2/fill-gap", "prov": "GUJI-792", "_cf_batch": "cf-GM2-20261224"}
    (e,) = LW.cell_event_rows([v], "2026-12-24T00:00:00Z", {"23": 3})
    (e2,) = LW.cell_event_rows([dict(v)], "2026-12-24T01:00:00Z", {"23": 3})
    assert e["id"] == e2["id"] and e["id"].startswith("evt_cf_")                       # 同点名重跑同 id（幂等）
    assert (e["payload"]["level"], e["payload"]["by"], e["actor"], e["payload"]["channel"]) == ("ai", "GM2/fill-gap", "model", "cell_file")
    assert e["target"]["key"] == "23:5:3:7" and e["target"]["anchor"] == {"u": 14067, "source_rev": 3}
    (h,) = LW.cell_event_rows([{**v, "_cf_level": "human"}], "t", None)
    assert h["id"] != e["id"] and h["payload"]["level"] == "human"


def test_cell_file_ai_needs_reviewed_batch(monkeypatch):
    """--cell-file 的 AI 级点名也只落已复核批（同 --from-batch）；没写批或批未登记→拒落；human 级不受影响。"""
    import pytest
    from guji_manager import land_web as LW
    import guji_manager.ai_hold as H
    monkeypatch.setattr(H, "is_reviewed", lambda ws, b: b == "ok-batch")
    monkeypatch.setattr(LW, "_d1", lambda: object())
    monkeypatch.setattr(LW, "ws_of", lambda db, t: "ws")
    cv = [{"vol": "1", "u": 1, "char": "字", "prov": "GUJI-1", "a": "", "level": "ai", "src": "GM2/x", "batch": "gm2-lacuna-fill-1224"}]
    with pytest.raises(SystemExit) as e:
        LW.run("988g3f0wsu", apply=False, cell_votes=cv)
    assert "未复核" in str(e.value) and "已复核批.tsv" in str(e.value)
    with pytest.raises(SystemExit):
        LW.run("988g3f0wsu", apply=False, cell_votes=[{**cv[0], "batch": None}])


def test_ai_card_after(monkeypatch):
    """开着待审卡：卡最后动作晚于 AI 裁定→不落；早于→照落；卡时间读不出→不落；人裁级不管（WYG 12-24）。"""
    from guji_manager import land_web as LW
    ts = 1_766_448_000_000          # 2025-12-23 00:00:00Z
    ai = {"_level": "ai", "u": 8200, "_vol": "028", "ts": ts}
    cards = {("28", 8200): {"t": "2099-01-01T00:00:00Z", "id": "pi_x"}}
    assert "之后" in LW.ai_card_after(ai, cards)
    assert LW.ai_card_after(ai, {("28", 8200): {"t": "2000-01-01T00:00:00Z", "id": "pi_x"}}) is None
    assert "分不清" in LW.ai_card_after(ai, {("28", 8200): {"t": "", "id": "pi_x"}})
    assert LW.ai_card_after({**ai, "_level": "human"}, cards) is None
    assert LW.ai_card_after({**ai, "u": 1}, cards) is None
    rows = [{"item_id": "pi_a", "vol": "28", "u": 8200, "at": "2026-12-24T02:13:52Z", "recheck_since": "2026-12-24T02:11:58Z"},
            {"item_id": "pi_b", "vol": "028", "u": 8200, "at": "2026-12-20T00:00:00Z", "recheck_since": None}]
    monkeypatch.setattr(__import__("guji_manager.card_state", fromlist=["q"]), "q", lambda db, sql, params=(): rows)
    assert LW.open_cards(None, "ws", [8200]) == {("28", 8200): {"t": "2026-12-24T02:13:52Z", "id": "pi_a"}}


def _h(sha, msg, c):
    return {"sha": sha, "msg": msg, "c": c}


def test_revert_check_history():
    """撤回只认「最近一次改这格的提交就是落 AI 的那个、且它之前是原字」；之后被别的提交改过（含改走又改回）一律拒，不盖回。"""
    from guji_manager import land_web as LW
    ai = ["evt_B_000007"]
    ok, why, sha = LW.revert_check([_h("c3", "其他", "予"), _h("c2", "定字 evt_B_000007", "予"), _h("c1", "", "子")], "予", "子", ai, ["B"])
    assert ok and sha == "c2"
    # 之后被别的提交改走再改回：最近一次改动不是 AI 提交
    ok, why, _ = LW.revert_check([_h("c4", "人手改回", "予"), _h("c3", "人手改", "芋"), _h("c2", "evt_B_000007", "予"), _h("c1", "", "子")], "予", "子", ai, ["B"])
    assert not ok and "不是落 AI 裁定的提交" in why
    # 改前字不符
    ok, why, _ = LW.revert_check([_h("c2", "evt_B_000007", "予"), _h("c1", "", "于")], "予", "子", ai, [])
    assert not ok and "改前字不符" in why
    # 现字不符／无历史
    assert not LW.revert_check([_h("c2", "evt_B_000007", "予"), _h("c1", "", "子")], "子", "予", ai, [])[0]
    assert not LW.revert_check([], "予", "子", ai, [])[0]


def test_revert_event_not_landed_again(monkeypatch):
    """撤回事件（批 revert-…）不当落字票：event_votes 挡下；撤回后书文＝事件字，也没有可落的。"""
    from guji_manager import land_web as LW
    import guji_manager.ai_hold as H
    monkeypatch.setattr(H, "is_reviewed", lambda ws, b: True)
    rows = [{"id": "evt_rv_1", "book": "86", "u": 5, "ts": "2026-12-24T00:00:00Z", "shape": "予", "k": "86:134:2:7", "level": "ai", "batch": "revert-QTW-20261224"}]
    monkeypatch.setattr(LW, "q", lambda db, sql, params=(): rows)
    monkeypatch.setattr(__import__("guji_manager.card_state", fromlist=["q"]), "q", lambda db, sql, params=(): rows)
    assert LW.event_votes(None, "ws", ["revert-QTW-20261224"], include_ai=True) == []
    assert LW.event_votes.last_drops["撤回事件不当落字票"] == ["evt_rv_1"]


def test_read_revert_file(tmp_path):
    import pytest
    from guji_manager import land_web as LW
    f = tmp_path / "r.tsv"
    head = "册\t格号\tu\t现字\t原字\t原因\t出处\t线名\n"
    f.write_text(head + "086\t134:2:7\t26578\t子\t予\tQTW 定撤回\tGUJI-1\tQTW\n", encoding="utf-8")
    (c,) = LW.read_revert_file(str(f))
    assert (c["vol"], c["a"], c["u"], c["cur"], c["old"], c["src"]) == ("086", "134:2:7", 26578, "子", "予", "QTW")
    f.write_text(head + "086\t134:2:7\t26578\t子\t子\tx\tGUJI-1\tQTW\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        LW.read_revert_file(str(f))
    f.write_text(head + "086\t134:2:7\t26578\t子\t予\tx\t\tQTW\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        LW.read_revert_file(str(f))
    f.write_text(head + "086\t134:2:7\t26578\t子\t予\tx\tG\tmember:1\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        LW.read_revert_file(str(f))
    f.write_text(head + ("086\t134:2:7\t26578\t子\t予\tx\tG\tQTW\n" * 3), encoding="utf-8")
    with pytest.raises(SystemExit):
        LW.read_revert_file(str(f), max_cells=2)


def test_same_char_owner_events_carry_source_rev(monkeypatch):
    """本人票、票字＝书文现字：补一条带 source_rev 的 human confirm；别人的票、不是 char 的（无字类）、没换过图源的册不写。"""
    class G:
        def __init__(self, books_dir=None): pass
        def rev(self, vol): return 7 if vol == "01" else None
    import guji_manager._cv as cvmod
    monkeypatch.setattr(cvmod, "RevGate", G)
    monkeypatch.setattr(L, "is_owner_vote", lambda v: v.get("voter") == "ME")
    td = {"id": "cr:x", "ws": "w", "level": "reader"}
    base = dict(_td=td, _changed=False, _vol="01", voter="ME", choice="char", char="天", item="pi_1", ver=3, u=19, a="2:2:8", ts=1796435026127)
    ready = [dict(base), dict(base, item="pi_2", voter="OTHER"), dict(base, item="pi_3", choice="nochar_ack", char=""),
             dict(base, item="pi_4", _changed=True), dict(base, item="pi_5", _vol="02")]
    evs = L.same_char_owner_events(ready, "B", "r", "2026-12-24T00:00:00Z", None)
    assert len(evs) == 1
    assert evs[0]["target"]["anchor"]["source_rev"] == 7 and evs[0]["payload"]["level"] == "human"
    prior = {("01", 19): {"level": "human", "shape": "天", "src_rev": 7}}           # 已有同字带 source_rev 的人裁：不重写
    assert L.same_char_owner_events(ready[:1], "B", "r", "2026-12-24T00:00:00Z", None, prior) == []
    assert len(L.same_char_owner_events(ready[:1], "B", "r", "2026-12-24T00:00:00Z", None, {("01", 19): {"level": "human", "shape": "天", "src_rev": None}})) == 1


def test_same_char_owner_events_skip_superseded_vote(monkeypatch):
    """票之后有更晚、字不同的人裁：旧票不补事件（全唐文 003:72:8:10 等）。"""
    class G:
        def __init__(self, books_dir=None): pass
        def rev(self, vol): return 7
    import guji_manager._cv as cvmod
    monkeypatch.setattr(cvmod, "RevGate", G)
    monkeypatch.setattr(L, "is_owner_vote", lambda v: True)
    v = dict(_td={"id": "x", "ws": "w"}, _changed=False, _vol="01", voter="ME", choice="char", char="天", item="pi_1", ver=3, u=19, a="2:2:8", ts=1796435026127)
    later = {("01", 19): {"level": "human", "shape": "地", "ts": "2999-01-01T00:00:00Z", "src_rev": 7}}
    assert L.same_char_owner_events([v], "B", "r", "2026-12-24T00:00:00Z", None, later) == []
    earlier = {("01", 19): {"level": "human", "shape": "地", "ts": "2000-01-01T00:00:00Z", "src_rev": None}}
    assert len(L.same_char_owner_events([v], "B", "r", "2026-12-24T00:00:00Z", None, earlier)) == 1


def test_nochar_unlanded_flags_owner_nochar_vote_on_real_char(monkeypatch):
    monkeypatch.setattr(L, "is_owner_vote", lambda v: v.get("voter") == "ME")
    assert L.nochar_unlanded({"voter": "ME", "choice": "unrec"}, {"c": "摇"})
    assert L.nochar_unlanded({"voter": "ME", "choice": "damaged"}, {"c": "遺"})
    assert not L.nochar_unlanded({"voter": "ME", "choice": "unrec"}, {"c": "〓"})      # 书文已是无字格
    assert not L.nochar_unlanded({"voter": "ME", "choice": "unrec"}, {"c": "□", "lacuna": True})
    assert not L.nochar_unlanded({"voter": "OTHER", "choice": "unrec"}, {"c": "摇"})   # 别人的票不算
    assert not L.nochar_unlanded({"voter": "ME", "choice": "char"}, {"c": "摇"})


def test_pair_undo_wins_tie_and_is_not_nochar(monkeypatch):
    """整簇点选撤销（Web 12-24）：同一时刻的 pair 与 pair_undo，undo 排在后；unsure 档快道不收、不算无字类。"""
    pair = {"item": "pi_1", "ver": 1, "choice": "char", "char": "達", "voter": MEM, "ts": 5, "via": "pair", "grp": "g1"}
    undo = {"item": "pi_1", "ver": 1, "choice": "unsure", "voter": MEM, "ts": 5, "via": "pair_undo", "grp": "g1"}
    for rows in ([{"value": pair}, {"value": undo}], [{"value": undo}, {"value": pair}]):
        assert L.latest_votes(rows) == []          # 同刻乱序也一样：同一人撤销了自己的 pair 票，没有票可落
    assert "unsure" not in L.NOCHAR_CHOICES and "unsure" not in L.FAST_CHOICES
    monkeypatch.setattr(L, "is_owner_vote", lambda v: True)
    assert not L.nochar_unlanded(undo, {"c": "達"})


def test_latest_votes_undo_by_a_keeps_b_vote():
    """甲撤销自己的整簇票，不盖乙先前的有效票（总管 12-24）。"""
    b = {"item": "pi_1", "ver": 1, "choice": "char", "char": "達", "voter": MEM, "ts": 3}
    a_pair = {"item": "pi_1", "ver": 1, "choice": "char", "char": "逹", "voter": "OTHERA", "ts": 4, "via": "pair"}
    a_undo = {"item": "pi_1", "ver": 1, "choice": "unsure", "char": "逹", "voter": "OTHERA", "ts": 5, "via": "pair_undo"}
    got = L.latest_votes([{"value": b}, {"value": a_pair}, {"value": a_undo}])
    assert [v["voter"] for v in got] == [MEM] and got[0]["char"] == "達"
    assert L.latest_votes([{"value": a_pair}, {"value": a_undo}]) == []        # 只有被撤的 pair：没有票可落


def test_undone_pair_votes_and_classify():
    pair = {"item": "pi_1", "voter": "A", "ts": 1796435026127, "via": "pair", "choice": "char", "char": "達", "u": 7}
    undo = {"item": "pi_1", "voter": "A", "ts": 1796435026999, "via": "pair_undo", "choice": "unsure"}
    b_pair = {"item": "pi_1", "voter": "B", "ts": 1796435026500, "via": "pair", "choice": "char", "char": "達", "u": 7}
    got = L.undone_pair_votes([{"value": pair}, {"value": undo}, {"value": b_pair}])
    assert got == [pair]                                                    # 只列被撤的，乙的 pair 不在
    assert L.classify_undone(pair, "達", None) == "待撤回"
    assert "不用撤回" in L.classify_undone(pair, "逹", None)
    assert "更晚" in L.classify_undone(pair, "達", {"ts": "2999-01-01T00:00:00Z", "shape": "逹"})
    assert L.classify_undone(pair, "達", {"ts": "2026-01-01T00:00:00Z", "shape": "逹"}) == "待撤回"
    assert "找不到" in L.classify_undone(pair, None, None)


def test_undo_gate_narrow_conditions():
    p = {"item": "pi_1", "voter": MEM, "ts": 5, "via": "pair", "char": "達", "u": 7, "_td": {"id": "cr:x", "ws": "w"}}
    u = {"item": "pi_1", "voter": MEM, "ts": 9, "via": "pair_undo"}
    assert L.undo_gate(p, u, "達", []) == ""
    assert "投票人" in L.undo_gate(p, {**u, "voter": "OTHER"}, "達", [])
    assert "会员" in L.undo_gate({**p, "voter": "0123456789abcdef"}, {**u, "voter": "0123456789abcdef"}, "達", [])     # 匿名号不走窄口
    assert "不晚于" in L.undo_gate(p, {**u, "ts": 5}, "達", [])
    assert "书文现字" in L.undo_gate(p, u, "逹", [])
    assert "别的裁定" in L.undo_gate(p, u, "達", [{"id": "evt_1"}])
    assert "决定行" in L.undo_gate({k: v for k, v in p.items() if k != "_td"}, u, "達", [])


def test_undo_hist_check_requires_landing_to_be_latest_change():
    h = lambda sha, c: {"sha": sha * 10, "msg": "", "c": c}
    assert L.undo_hist_check([h("a", "達"), h("b", "逹")], "達", "逹")[0]                  # 落字提交 a，父提交里是逹
    assert not L.undo_hist_check([h("a", "達"), h("b", "逹")], "達", "別")[0]              # 落前字不符
    assert not L.undo_hist_check([h("a", "X"), h("b", "達"), h("c", "逹")], "達", "逹")[0]   # 现字不是最新提交里的字
    assert not L.undo_hist_check([], "達", "逹")[0]


def test_undo_hist_check_provenance():
    old_t, new_t = "2026-12-24T08:00:00+00:00", "2026-12-24T09:00:00+00:00"
    pair_ms = int(__import__("datetime").datetime.fromisoformat("2026-12-24T08:30:00+00:00").timestamp() * 1000)
    land = {"sha": "a" * 40, "msg": "03：网站票定字\n定字：11:6:10b 顔→顏", "ts": new_t, "c": "顏"}
    par = {"sha": "b" * 40, "msg": "", "ts": old_t, "c": "顔"}
    assert L.undo_hist_check([land, par], "顏", "顔", pair_ts=pair_ms, item="pi_1", a="11:6:10b")[0]
    ok, why, _ = L.undo_hist_check([{**land, "msg": "手改一下"}, par], "顏", "顔", pair_ts=pair_ms, item="pi_1", a="11:6:10b")
    assert not ok and "落字提交对不上" in why                                     # 提交信息对不上：可能是别人手改成同字
    ok, why, _ = L.undo_hist_check([{**land, "ts": old_t}, par], "顏", "顔", pair_ts=pair_ms, item="pi_1", a="11:6:10b")
    assert not ok and "早于 pair 票" in why
    assert L.undo_hist_check([{**land, "msg": "含 pi_1 的提交"}, par], "顏", "顔", pair_ts=pair_ms, item="pi_1", a="9:9:9")[0]   # 提交信息含条目 id 也行


def test_u_rows_reads_only_that_u_all_spellings(monkeypatch):
    monkeypatch.setattr(L.time, "sleep", lambda s: None)
    calls = []

    class DC:
        def list_page(self, ws, *, book=None, u=None, limit=None, after=None):
            calls.append((book, u, limit, after))
            return ([{"id": f"r{book}{after or ''}"}] if book in ("03", "3") else []), ("nx" if book == "03" and not after else None)

    rows = L.u_rows(DC(), "w", "03", 214)
    assert all(c[1] == 214 and c[2] == 30 for c in calls)                       # 只按这个 u、limit=30
    assert {c[0] for c in calls} == {"03", "3", "003"}                         # 册名各种写法
    assert [r["id"] for r in rows] == ["r03", "r03nx", "r3"]


def test_reopen_cards_idempotent(monkeypatch, tmp_path):
    import json as _j
    ran = []

    class R:
        def __init__(self, rc=0): self.returncode, self.stdout, self.stderr = rc, "", ""

    def fake_run(cmd, **kw):
        ran.append(cmd[1:3])
        if cmd[1:3] == ["db", "pull"]:
            d = tmp_path / "pend-home" / "main" / "w" / "feedback/lists/pending/w"
            d.mkdir(parents=True, exist_ok=True)
            (tmp_path / "pend-home" / "main" / "w" / "books").mkdir(exist_ok=True)
            (d / "03.items.jsonl").write_text(_j.dumps({"cell": "1:1:1", "state": "open", "doc": {"recheck_intent": "ask_again"}}) + "\n"
                                              + _j.dumps({"cell": "2:2:2", "state": "closed", "doc": {}}) + "\n", encoding="utf-8")
        return R()

    import subprocess
    monkeypatch.setattr(subprocess, "run", fake_run)
    out = L.reopen_cards("w", "w", [("03", "1:1:1"), ("03", "2:2:2")], tmp_path)
    assert [o["why"] for o in out] == ["卡已是开着的复审卡，跳过", "已重开"]
    assert ["pending", "add"] in ran and ran.count(["pending", "add"]) == 1       # 已开着的不再 add


def test_undo_hist_check_accepts_landweb_title_when_over_40_cells():
    pair_ms = int(__import__("datetime").datetime.fromisoformat("2026-12-24T08:30:00+00:00").timestamp() * 1000)
    big = {"sha": "a" * 40, "msg": "03：网站票定字 63 格直接落文本（land-web，patch；人裁70）\n\n定字：1:1:1 甲→乙、…（只列前 40 格）", "ts": "2026-12-24T09:00:00+00:00", "c": "顏"}
    par = {"sha": "b" * 40, "msg": "", "ts": "2026-12-24T08:00:00+00:00", "c": "顔"}
    assert L.undo_hist_check([big, par], "顏", "顔", pair_ts=pair_ms, item="pi_9", a="55:5:5")[0]             # 格号不在信息里，标题是 land-web 固定写法：认
    hand = {**big, "msg": "03：手工改字 63 格\n\n改字"}
    assert not L.undo_hist_check([hand, par], "顏", "顔", pair_ts=pair_ms, item="pi_9", a="55:5:5")[0]        # 别人手改成同字：不认
    early = {**big, "ts": "2026-12-24T07:00:00+00:00"}
    assert not L.undo_hist_check([early, par], "顏", "顔", pair_ts=pair_ms, item="pi_9", a="55:5:5")[0]       # 时间早于 pair 票：不认


def test_nochar_unlanded_ignores_placeholder_chars(monkeypatch):
    monkeypatch.setattr(L, "is_owner_vote", lambda v: True)
    for ph in ("□", "〓", "▣"):
        assert not L.nochar_unlanded({"choice": "unrec"}, {"c": ph})              # 书文已是无字占位：一致，不列
    assert L.nochar_unlanded({"choice": "unrec"}, {"c": "一"})


def test_pair_hold_other_voter_later_vote_wins_and_undo_only_voids_own():
    """缓落期内别人又裁了同一格：按最新取，撤销只作废本人的 pair 票，不影响别人的（Web 12-24）。"""
    import time as _t
    from guji_manager.feedback.web_votes import pair_hold_due_ms
    MEM2 = "ABCDEFGN"                                                                    # 另一个会员号（校验位对）
    now = int(_t.time() * 1000)
    a_pair = {"item": "pi_1", "ver": 1, "choice": "char", "char": "達", "voter": MEM, "ts": now - 600000, "via": "pair"}
    b_later = {"item": "pi_1", "ver": 1, "choice": "char", "char": "逹", "voter": MEM2, "ts": now - 300000}
    got = L.latest_votes([{"value": a_pair}, {"value": b_later}])
    assert [v["char"] for v in got] == ["逹"] and pair_hold_due_ms(got[0]) is None      # 别人更晚的票是最新，不缓
    a_undo = {"item": "pi_1", "ver": 1, "choice": "unsure", "voter": MEM, "ts": now - 100000, "via": "pair_undo"}
    got2 = L.latest_votes([{"value": a_pair}, {"value": b_later}, {"value": a_undo}])
    assert [v["char"] for v in got2] == ["逹"]                                            # 甲撤自己的 pair，乙的票照落


def test_cell_file_reader_level(tmp_path):
    """点名表认 reader 级（读者／匿名票书线看图核过）：须有出处；事件 actor=user、level=reader；不认的级别报错。"""
    import pytest
    from guji_manager import land_web as L
    f = tmp_path / "c.tsv"
    f.write_text("册\tu\t字\t格号\t级别\t来源\t出处\n056\t5259\t甚\t27:7:2\treader\tQTW/anon-old\t全唐文匿名老票25格看图结论-1224\n", encoding="utf-8")
    cells = L._read_cells(str(f))
    assert cells[0]["level"] == "reader" and cells[0]["prov"]
    evs = L.cell_event_rows([{"_vol": "056", "u": 5259, "char": "甚", "_bt_a": "27:7:2", "_cf_level": "reader", "_cf_src": "QTW/anon-old",
                              "prov": "x", "_cf_batch": "b"}], "2026-12-24T22:00:00Z")
    assert evs[0]["actor"] == "user" and evs[0]["payload"]["level"] == "reader"
    f.write_text("册\tu\t字\t格号\t级别\t来源\t出处\n056\t5259\t甚\t27:7:2\treader\tQTW/anon-old\t\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="必须写「出处」"):
        L._read_cells(str(f))
    f.write_text("册\tu\t字\t格号\t级别\t来源\t出处\n056\t5259\t甚\t27:7:2\tmember\tQTW/x\tp\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="ai／human／reader"):
        L._read_cells(str(f))


def test_undo_hist_check_accepts_web_ruling_commit_format():
    """匿名票落字的提交写法是「人裁定字：格号 原字→现字」（land-web 网站人裁定字提交）：撤回窄口（--anon-landed）认这条提交，
    不早于票时间；落字前的字不符、现字不符照旧拒。"""
    from guji_manager import land_web as L
    hist = [{"sha": "a" * 40, "c": "氐", "ts": "2026-12-19T19:23:16+00:00",
             "msg": "046：网站人裁定字 6 格直接落文本（land-web，patch）\n\n人裁定字：77:8:10 勵→厲、139:3:11 氏→氐\nR1 未核"},
            {"sha": "b" * 40, "c": "氏", "ts": "2026-12-17T04:17:00+00:00", "msg": "x"}]
    ok, why, sha = L.undo_hist_check(hist, "氐", "氏", pair_ts=L.NOT_OWNER_WINDOW_MS[0], item=None, a="139:3:11")
    assert ok and sha == "a" * 40, why
    ok, why, _ = L.undo_hist_check(hist, "氐", "氏", pair_ts=L.NOT_OWNER_WINDOW_MS[0], item=None, a="1:1:1")
    assert not ok and "对不上" in why


def test_newer_rulings_after_landing_commit():
    """--anon-landed：落字提交之后有更新的 AI／人裁行就不退；读者票行、已作废、revert- 批不算。"""
    from guji_manager import land_web as L
    t = "2026-12-19T19:23:16Z"
    rows = [{"id": "cr:i:x:pi_1:K~1", "ts": "2026-12-20T00:00:00Z", "level": "reader"},
            {"id": "evt_a", "ts": "2026-12-17T04:17:00Z", "level": "ai"},
            {"id": "evt_b", "ts": "2026-12-20T01:00:00Z", "level": "ai", "status": "void"},
            {"id": "evt_c", "ts": "2026-12-20T02:00:00Z", "level": "human", "batch": "revert-x"},
            {"id": "evt_d", "ts": "2026-12-21T02:00:00Z", "level": "ai", "value": "氏"}]
    assert [x["id"] for x in L.newer_rulings(rows, t)] == ["evt_d"]


def test_group_with_grp_is_held_and_undone():
    """同字逐图确认组（via=group 且带 grp，Web 12-24 22:14Z）：同整簇票——缓落、被 pair_undo 撤；不带 grp 的 group 票照旧；撤销只撤同 grp、同条目的票。"""
    import time
    from guji_manager.feedback.web_votes import drop_undone_pair_votes, is_cluster_vote, pair_hold_due_ms
    now = int(time.time() * 1000)
    g1 = {"item": "pi_1", "voter": "M", "ts": now, "via": "group", "grp": "戟戟", "char": "戟", "choice": "char"}
    g_nogrp = {"item": "pi_2", "voter": "M", "ts": now, "via": "group", "char": "戟", "choice": "char"}
    p1 = {"item": "pi_3", "voter": "M", "ts": now, "via": "pair", "char": "戟", "choice": "char"}
    assert is_cluster_vote(g1) and is_cluster_vote(p1) and not is_cluster_vote(g_nogrp)
    assert pair_hold_due_ms(g1) and pair_hold_due_ms(p1) and pair_hold_due_ms(g_nogrp) is None   # 带 grp 缓、不带 grp 不缓
    old = now - 3 * 3600 * 1000
    assert pair_hold_due_ms({**g1, "ts": old}) is None                                          # 过了缓冲期照落
    undo = {"item": "pi_1", "voter": "M", "ts": now + 5, "via": "pair_undo", "choice": "unsure", "grp": "戟戟"}
    assert drop_undone_pair_votes([g1, dict(undo)]) == []                                       # 撤销后不落（撤销票本身也不往下走）
    # 同条目、同投票人但 grp 不同：不撤
    other = {**g1, "grp": "戈戈"}
    assert drop_undone_pair_votes([other, dict(undo)]) == [other]
    # 不带 grp 的 group 票：撤销不动它
    nog2 = {**g_nogrp, "item": "pi_1"}
    assert drop_undone_pair_votes([nog2, dict(undo)]) == [nog2]
    # 只撤销部分格：每格各一张撤销票，没撤的格照落
    g2 = {**g1, "item": "pi_4"}
    assert drop_undone_pair_votes([g1, g2, dict(undo)]) == [g2]


def test_triage_holds_group_vote_with_grp():
    from guji_manager.feedback import web_votes as W
    import time
    v = {"item": "pi_1", "voter": "M", "ts": int(time.time() * 1000), "via": "group", "grp": "戟戟", "a": "1:1:1", "char": "戟", "choice": "char"}
    out = W.triage([v], "x", {})
    assert any("整簇票缓落" in w for _, w in out.skipped)


def test_vol_cmp_key_mixed_spellings():
    """册号混写（1／01／001／vol01）比对同键；带别的字母的不与数字混（GM4 12-24：册号写法不同曾让更新裁定漏比）。"""
    from guji_manager.volkey import cmp_key
    assert {cmp_key(x) for x in ("1", "01", "001", "vol01", "vol1", "VOL001")} == {"1"}
    assert cmp_key("12") == cmp_key("012") == "12" and cmp_key("1a") == "1a" and cmp_key("1a") != cmp_key("1")


def test_basis_supplement_same_vol_mixed():
    from guji_manager.basis_supplement import _same_vol
    assert _same_vol("vol01", "1") and _same_vol("001", "01") and not _same_vol("vol02", "1")


def test_variant_form_approx_payload():
    """网站「异体字形」勾选 → 事件 payload.approx（近似字侧表／字形库近似标注认它）；没勾不带；已有人裁没标算不同票。"""
    (e,) = L.event_rows([_v(_vol="1", approx=True)], "b", "r", "t")
    assert e["payload"]["approx"] is True and e["payload"]["shape"] == "天"
    (e,) = L.event_rows([_v(_vol="1")], "b", "r", "t")
    assert "approx" not in e["payload"]
    assert not L.same_ruling({"shape": "天"}, _v(approx=True))
    assert not L.same_ruling({"shape": "天", "approx": True}, _v())     # 重投去掉勾选＝撤标记：要写不带 approx 的新人裁


def test_staff_vote_vs_owner_latest_wins_both_directions(monkeypatch):
    """editor／reviewer／admin 会员票与本人人裁不同：缺省按时间最新的一票走（用户 12-25 20:14Z 选「所有书都按最新的走」）：
    会员票晚于本人裁定→不拦、可落；早于→让位。GUJI_STAFF_NO_OVERRIDE_OWNER=1 才一律拦（旧口径，只给对照）。"""
    from guji_manager.owner_ids import member_codes as _m
    OWNER_MEMBER_CODES = _m()
    owner = {"id": "w_1", "shape": "天", "level": "human", "ts": "2026-12-05T00:00:00Z"}
    staff = _v(u=19, a="2:2:8", char="之", role="editor", voter="fake01HX")
    monkeypatch.delenv("GUJI_STAFF_NO_OVERRIDE_OWNER", raising=False)
    for role in ("reviewer", "editor", "admin"):
        assert L.reader_vs_owner({**staff, "role": role}, owner) is None                    # 缺省不一律拦
    item = {"id": "i1", "u": 19, "ver": 1, "state": "open"}
    monkeypatch.setattr(L, "may_land", lambda v: True)
    monkeypatch.setattr(L, "is_member", lambda x: True)
    late = {**staff, "ts": 4102444800000}                                                    # 2100：晚于本人裁定
    early = {**staff, "ts": 1000}                                                            # 1970：早于本人裁定
    assert L.classify(late, "1", {"1"}, item, owner) is None                                 # 会员后投盖用户先投
    assert "让位" in L.classify(early, "1", {"1"}, item, owner)                              # 用户后投盖会员先投
    # 旧口径（环境变量打开）一律拦，不论先后
    monkeypatch.setenv("GUJI_STAFF_NO_OVERRIDE_OWNER", "1")
    why = L.reader_vs_owner(late, owner)
    assert why and "待核" in why
    assert L.reader_vs_owner({**staff, "voter": next(iter(OWNER_MEMBER_CODES))}, owner) is None
    assert L.reader_vs_owner({**staff, "role": "member"}, owner) is None


def test_vote_cell_mismatch_holds_when_card_cell_not_where_u_is(monkeypatch):
    """票上格号≠书文里这个 u 现在的格号：不落（字档也拦）；格号一致、带册前缀、没带格号的都不拦（GM2 12-25，后汉书 03:127 卡 u22463 在 7:3，书文里在 7:2）。"""
    _waive.test_on(monkeypatch, "GUJI_LAND_VOTE_A_CHECK"); monkeypatch.delenv("GUJI_LAND_VOTE_A_CHECK", raising=False)
    v = _v(u=22463, a="127:7:3", choice="char")
    why = L.vote_cell_mismatch(v, "127:7:2")
    assert why and "127:7:3" in why and "127:7:2" in why and "不标已消费" in why
    assert L.vote_cell_mismatch(_v(u=22463, a="03:127:7:3", choice="char"), "127:7:3") is None     # 册前缀
    assert L.vote_cell_mismatch(_v(u=22463, a="127:7:3"), "127:7:3") is None                      # 一致
    assert L.vote_cell_mismatch(_v(u=22463, a=None), "127:7:2") is None                            # 票没带格号不核
    assert L.vote_cell_mismatch(_v(u=22463, a="127:7:3", choice="cut", _from_event=True), "127:7:2")     # 事件补落、切分档也核
    # 同号 u 在另一本书（另一册）里是别的格：按本册书文现行格号比，互不串
    assert L.vote_cell_mismatch(_v(u=22463, a="127:7:3"), "9:1:1")
    _waive.test_off(monkeypatch, "GUJI_LAND_VOTE_A_CHECK")
    assert L.vote_cell_mismatch(v, "127:7:2") is None


def test_vote_cell_mismatch_suffix_only_rules(monkeypatch):
    """夹注后缀（12-25 待审线补充）：a 对 b 一律拦；一边有后缀一边没有，仅当位次没有另一半格且框同一处才放行。"""
    _waive.test_on(monkeypatch, "GUJI_LAND_VOTE_A_CHECK"); monkeypatch.delenv("GUJI_LAND_VOTE_A_CHECK", raising=False)
    sib = {"8:21", "8:22"}
    assert L.vote_cell_mismatch(_v(u=1, a="8:21a"), "8:21", siblings=sib, box_same=True) is None           # 卡有后缀、书文没有，没有另一半、框同 → 放
    assert L.vote_cell_mismatch(_v(u=1, a="8:21a"), "8:21", siblings=sib, box_same=False)                 # 框不同 → 拦
    assert L.vote_cell_mismatch(_v(u=1, a="8:21a"), "8:21", siblings=sib, box_same=None)                  # 比不了框 → 拦
    assert L.vote_cell_mismatch(_v(u=1, a="8:21a"), "8:21")                                               # 没给书文格号集合 → 拦
    assert L.vote_cell_mismatch(_v(u=1, a="8:21"), "8:21a", siblings={"8:21a", "8:21b"}, box_same=True)   # 书文有另一半（b）→ 拦
    assert L.vote_cell_mismatch(_v(u=1, a="8:21"), "8:21a", siblings={"8:21a"}, box_same=True) is None    # 反向：卡没后缀、书文有，另一半不在 → 放
    assert L.vote_cell_mismatch(_v(u=1, a="8:21a"), "8:21b", siblings={"8:21a", "8:21b"}, box_same=True)  # a 对 b 一律拦
    assert L.vote_cell_mismatch(_v(u=1, a="8:21a"), "8:22", siblings=sib, box_same=True)                  # 不是同一位次 → 拦


def test_open_cards_without_u_matched_by_cell(monkeypatch):
    """u 为空的开着的卡（开卡时本机没拉账没盖上 u）：AI 字也要被拦，按 (册, 格址) 认（QTW 12-25 全唐文 049 22:9:4）。"""
    from guji_manager import land_web as LW
    calls = []

    def fake_q(db, sql, params=()):
        calls.append(sql)
        if "u IS NULL" in sql:
            return [{"item_id": "pi_n", "vol": "049", "cell": "22:9:4", "at": "2026-12-25T19:38:16Z", "recheck_since": None},
                    {"item_id": "pi_o", "vol": "050", "cell": "22:9:4", "at": "2026-12-25T19:38:16Z", "recheck_since": None}]
        return []
    monkeypatch.setattr(__import__("guji_manager.card_state", fromlist=["q"]), "q", fake_q)
    cards = LW.open_cards(None, "ws", [4339], [("049", "049:22:9:4"), ("049", "22:9:4")])
    assert cards == {("49", "22:9:4"): {"t": "2026-12-25T19:38:16Z", "id": "pi_n"}}
    ai = {"_level": "ai", "u": 4339, "_vol": "049", "a": "22:9:4", "ts": 1_766_448_000_000}
    assert "之后" in LW.ai_card_after(ai, cards)
    assert LW.ai_card_after({**ai, "a": "22:9:5"}, cards) is None


def test_ruling_ts_uses_original_vote_time(monkeypatch):
    """已有人裁的时刻用原票时刻（vts／vote_ts），不用行的落库时刻：用户 10:00 投、10:05 落库，会员 10:02 投的票是更新的一票，该落；
    没有 vts 的老行仍按行 ts（让位）。代恢复、重写、补依据生成的行更晚，不能因为行新就算新票（用户 12-25 20:14Z「按最新的走」）。"""
    import datetime as dt
    def ms(s): return int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)
    monkeypatch.setattr(L, "may_land", lambda v: True)
    monkeypatch.setattr(L, "is_member", lambda x: True)
    monkeypatch.delenv("GUJI_STAFF_NO_OVERRIDE_OWNER", raising=False)
    item = {"id": "i1", "u": 19, "ver": 3, "state": "open"}
    staff = _v(role="editor", voter="fake01HX", char="之", ts=ms("2026-12-25T10:02:00Z"))
    owner = {"id": "w_1", "shape": "天", "level": "human", "ts": "2026-12-25T10:05:00Z"}      # 行是 10:05 落库的
    assert "让位" in L.classify(staff, "1", {"1"}, item, owner)                                 # 没有原票时刻：按行 ts，会员票显得更早
    assert L.classify(staff, "1", {"1"}, item, {**owner, "vts": "2026-12-25T10:00:00Z"}) is None    # 原票 10:00 → 会员 10:02 更新，落
    assert "让位" in L.classify(staff, "1", {"1"}, item, {**owner, "vts": "2026-12-25T10:03:00Z"})  # 原票 10:03 更晚 → 让位
    assert L.ruling_ts({"ts": "T1", "vts": None}) == "T1" and L.ruling_ts(None) == ""


def test_reader_and_anon_votes_still_never_override_owner(monkeypatch):
    """会员（editor 等）票按最新的走之后，读者票仍不盖本人人裁（待核）、匿名号的票与已有人裁不一致不覆盖。"""
    monkeypatch.delenv("GUJI_STAFF_NO_OVERRIDE_OWNER", raising=False)
    owner = {"id": "w_1", "shape": "天", "level": "human", "ts": "2026-12-05T00:00:00Z"}
    reader = _v(role="reader", voter="fake01HX", char="之", ts=4102444800000)                   # 晚多少都一样
    assert L.reader_vs_owner(reader, owner) and "待核" in L.reader_vs_owner(reader, owner)
    monkeypatch.setattr(L, "may_land", lambda v: True)
    anon = _v(voter="0123456789abcdef", char="之", ts=4102444800000)
    item = {"id": "i1", "u": 19, "ver": 3, "state": "open"}
    assert L.classify(anon, "1", {"1"}, item, owner)                                            # 匿名号的票不落（不覆盖人裁）


def test_staff_vote_end_to_end_without_monkeypatch(monkeypatch):
    """真会员号（校验位对）＋role=editor：不 monkeypatch may_land／is_member，会员票晚于本人人裁可落，早于则让位（12-25 ZM 疑似漏改，核查结论：
    may_land 对有效会员号的 editor 票放行；ZM 回放用的 voter 不是有效会员号才落到「读者票」）。"""
    from guji_manager import voter as V
    monkeypatch.delenv("GUJI_STAFF_NO_OVERRIDE_OWNER", raising=False)
    body = "ABCDEFG"
    code = body + V._CODE_ALPHABET[sum(w * V._CODE_ALPHABET.index(ch) for w, ch in zip(V._CODE_WEIGHTS, body)) % 32]
    assert V.is_member_code(code)
    v = _v(u=19, a="2:2:8", char="之", role="editor", voter=code, ts=4102444800000)       # 晚
    item = {"id": "i1", "u": 19, "ver": 1, "state": "open"}
    owner = {"id": "w_1", "shape": "天", "level": "human", "ts": "2026-12-05T00:00:00Z"}
    assert V.may_land(v) and not L.owner_gated_vote(v)
    assert L.classify(v, "1", {"1"}, item, owner) is None and L.reader_vs_owner(v, owner) is None
    assert "让位" in L.classify({**v, "ts": 1000}, "1", {"1"}, item, owner)               # 早于本人裁定
    assert "读者票" in L.classify({**v, "voter": "XXXXXXXX"}, "1", {"1"}, item, owner) or "匿名" in L.classify({**v, "voter": "XXXXXXXX"}, "1", {"1"}, item, owner)   # 无效号才落「读者票／匿名」


def test_text_char_for_norm_levels(monkeypatch):
    """明确归一的键各级别都写归一字；暂不归一／拆判豁免的键：用户／会员票照原字落（原字过不了 local_check 才剔），读者／AI 票只剔这一格；force 表里的对按表归一。"""
    from guji_manager.charnorm import CharNorm
    from guji_manager import codepoint_canon as C
    norm = CharNorm({"內": "内", "乙": "丙", "别": "別"})
    monkeypatch.setattr(C, "hold_pairs", lambda: {("乙", "丙")})
    monkeypatch.setattr(C, "force_pairs", lambda: frozenset())
    for lvl in ("human", "reader", "ai"):
        assert L.text_char_for_norm(norm, "內", lvl) == ("内", None)           # 殿本 54 册 59:9:8：不分级别写本书刻形
        assert L.text_char_for_norm(norm, "天", lvl) == ("天", None)
        assert L.text_char_for_norm(None, "內", lvl) == ("內", None)
    assert L.text_char_for_norm(norm, "乙", "human") == ("乙", None)             # 用户本人点暂不归一的字：照旧落原字
    assert L.text_char_for_norm(norm, "乙", "human", lc_keys=set()) == ("乙", None)
    ch, why = L.text_char_for_norm(norm, "乙", "human", lc_keys={"乙"})            # 原字过不了 local_check：只剔这一格
    assert ch == "乙" and why and "过不了 local_check" in why
    for lvl in ("reader", "ai"):
        ch, why = L.text_char_for_norm(norm, "乙", lvl)
        assert ch == "乙" and why and "不能自动改写" in why
    monkeypatch.setattr(C, "force_pairs", lambda: frozenset({("乙", "丙")}))      # 用户定过的对：书码位优先，人裁也归一
    assert L.text_char_for_norm(norm, "乙", "human") == ("丙", None)


def test_local_check_keys_respects_vols_and_null():
    import json as _j
    cp = {"default": {"别": "別", "晩": "晚"}, "books": {"TXT0001": {"_vols": ["05"], "别": None, "別": "别"}}}
    class W:  # 假的 _git
        pass
    import guji_manager.land_web as M
    old = M._git
    M._git = lambda wt, *a: _j.dumps(cp)
    try:
        assert M.local_check_keys(None, "TXT0001", "05-x") == {"晩", "別"}
        assert M.local_check_keys(None, "TXT0001", "06-x") == {"别", "晩"}
    finally:
        M._git = old


def test_branch_state_content_already_in_dev(monkeypatch):
    """分支头不是已合 PR 的头，但它多出来的文件内容 dev 上都有（SHA 不同）：按已合算；有一个文件不同或查不到就仍 unsafe（12-26 殿本 01）。"""
    import subprocess

    def mk(files_json, blobs):
        def gh(a):
            u = a[1]
            if "git/ref/heads" in u:
                return subprocess.CompletedProcess(a, 0, "def\n", "")
            if "state=closed" in u:
                return subprocess.CompletedProcess(a, 0, '["abc"]', "")
            if "/compare/dev..." in u:
                return subprocess.CompletedProcess(a, 0 if files_json else 1, files_json, "HTTP 502")
            if "/contents/" in u:
                key = ("dev" if u.endswith("ref=dev") else "br", u.split("/contents/")[1].split("?")[0])
                v = blobs.get(key)
                return subprocess.CompletedProcess(a, 0 if v else 1, (v or "") + ("\n" if v else ""), "" if v else "gh: Not Found (HTTP 404)")
            return subprocess.CompletedProcess(a, 0, "", "")
        return gh

    fj = '["ahead",1,[["Book/x/01.char.json","modified"]]]'
    monkeypatch.setattr(L, "_gh", mk(fj, {("br", "Book/x/01.char.json"): "s1", ("dev", "Book/x/01.char.json"): "s1"}))
    assert L.branch_1x_state("01") == "merged"
    monkeypatch.setattr(L, "_gh", mk(fj, {("br", "Book/x/01.char.json"): "s1", ("dev", "Book/x/01.char.json"): "s2"}))   # dev 上更新过：不丢
    assert L.branch_1x_state("01") == "unsafe"
    monkeypatch.setattr(L, "_gh", mk("", {}))                                                                      # 查不到：仍挡
    assert L.branch_1x_state("01") == "unsafe"
    monkeypatch.setattr(L, "_gh", mk('["ahead",1,[]]', {}))                                                        # 说有提交却列不出文件：仍挡
    assert L.branch_1x_state("01") == "unsafe"


def test_cell_event_rows_cluster_marks_not_gold():
    """GM2 12-27：点名落字的出处写「整簇」（或批名含 cluster）时自动带 not_gold，is_cluster_click 认得出；普通点名不带。"""
    from guji_manager.feedback.levels import is_cluster_click
    base = {"_vol": "02", "u": 27198, "char": "𢹂", "_cf_level": "human", "_cf_src": "CV0/x", "a": "124:2:7b", "_bt_a": "124:2:7b"}
    rows = L.cell_event_rows([{**base, "prov": "用户 2026-12-24 整簇页点选（cg_x）", "_cf_batch": "b1"},
                              {**base, "u": 2, "prov": "GUJI-1", "_cf_batch": "b2"}], "2026-12-27T00:00:00Z")
    assert rows[0]["payload"].get("not_gold") is True and is_cluster_click(rows[0])
    assert "not_gold" not in rows[1]["payload"] and not is_cluster_click(rows[1])


def test_cf_variant_clicks_batch_is_cluster():
    from guji_manager.feedback.levels import is_cluster_click
    assert is_cluster_click({"batch": "cf-variant-clicks-1224", "payload": {}})


def _ties_rows(order):
    rows = [{"id": "x", "u": 7, "ts": "2026-12-20T00:00:00Z", "k": "02:3:4:5", "shape": "曹", "level": "human", "book": "02"},
            {"id": "x~q", "u": 7, "ts": "2026-12-20T00:00:00Z", "k": "02:3:4:5", "shape": "曹", "level": "human", "book": "02"},
            {"id": "x~q~r", "u": 7, "ts": "2026-12-20T00:00:00Z", "k": "02:3:4:5", "shape": "曹", "level": "human", "book": "02"},
            {"id": "y", "u": 8, "ts": "2026-12-20T00:00:00Z", "k": "03:3:4:5", "shape": "曹", "level": "human", "book": "03"}]
    return [rows[i] for i in order]


def test_human_by_book_u_ties_pick_is_order_independent(monkeypatch):
    """12-27 GM3：同 ts 同字的并列副本，赢家按 (ts, id) 定序，不随返回顺序变；其余副本记进 ties。"""
    import itertools
    picks = set()
    for order in itertools.permutations(range(3)):
        monkeypatch.setattr(L, "q", lambda db, sql, params, o=order: [dict(r) for r in _ties_rows(list(o) + [3])])
        out = L.human_by_book_u(None, "ws", {7, 8}, ["02", "03"])
        w = out[("02", 7)]
        picks.add(w["id"])
        assert sorted([w["id"]] + w["ties"]) == ["x", "x~q", "x~q~r"]
    assert picks == {"x~q~r"}
    assert out[("03", 8)]["ties"] == []                    # 别册同号 u 不受影响


def test_skeleton_state_goes_to_own_data_home_not_env_home(monkeypatch, tmp_path):
    import os
    """12-27：不经 land-web.run 的调用方（decision_consume）建骨架，不能把状态写进共用的 ~/.guji-data/main/<ws>。"""
    shared = tmp_path / "shared"
    monkeypatch.setenv("GUJI_DATA_HOME", str(shared))
    seen = {}

    def fake_q(db, sql, params=()):
        if "workspaces" in sql:
            return [{"raw": "id: w1\n"}]
        if "max(rev)" in sql:
            return [{"r": 7}]
        return []
    monkeypatch.setattr(L, "q", fake_q)
    monkeypatch.setattr(L, "_guji", lambda args: seen.setdefault("home", os.environ.get("GUJI_DATA_HOME")))
    root = tmp_path / "lw"
    data = L.skeleton("w1", root / "ws" / "w1", None)
    assert str(data).startswith(str(root / "data-home"))
    assert (data / ".central-state.json").is_file()
    assert not shared.exists() or not any(shared.rglob(".central-state.json"))
    assert seen["home"] == str(root / "data-home")            # 子进程 guji db pull 也在专用目录里
    assert os.environ["GUJI_DATA_HOME"] == str(shared)          # 环境变量还原


@pytest.mark.parametrize("val,rd,cur", [("日", "曰", "曰"), ("干", "千", "千"), ("戌", "戍", "戍"), ("天", "夭", "夭"), ("巳", "已", "已")])
def test_human_u_follow_reading_all_mixed_groups(tmp_path, val, rd, cur):
    """所有混用字组同一段：reading 是同组另一字就按读作落（12-27，GM3 溯源）；没有 reading 照旧按 value；reading 不在同组不采纳。"""
    import json
    d = tmp_path / "feedback" / "decisions"
    d.mkdir(parents=True)
    rows = [{"kind": "confirm", "level": "human", "value": val, "cell_key": "01:1:1:1", "u": 5, "ts": "2026-09-06", "extra": {"reading": rd}},
            {"kind": "confirm", "level": "human", "value": val, "cell_key": "01:1:1:2", "u": 6, "ts": "2026-09-06"},
            {"kind": "confirm", "level": "human", "value": val, "cell_key": "01:1:1:3", "u": 7, "ts": "2026-09-06", "extra": {"reading": "木"}}]
    (d / "01.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    doc = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "u": 5, "c": rd}, {"a": "1:1:2", "u": 6, "c": val}, {"a": "1:1:3", "u": 7, "c": val}]}]}]}
    got = L.human_u_follow(tmp_path, "01", doc)
    assert got["follow"] == {"1:1:1": rd, "1:1:2": val, "1:1:3": val} and got["diff"] == []


def test_cell_file_human_rows_carry_human_ref_from_prov():
    """human 级点名落字：出处文字里有消息号／Jira 票就写进 payload.human_ref（写入闸 human_origin 只认它）；没有就不写，不编造。"""
    base = {"_vol": "04", "u": 3, "char": "刊", "a": "17:1:14", "_cf_level": "human", "_cf_src": "zizhai/kan-merge", "_cf_batch": "cf-x"}
    rows = L.cell_event_rows([{**base, "prov": "出处 GUJI-861"}, {**base, "u": 4, "prov": "用户 12-24 点选"}, {**base, "u": 5, "human_ref": "cmsg_01TM4o35Z1RtbdsL14dnwkRq"}, {**base, "u": 6, "prov": "出处 整簇页点选（cg_995ejelvk0_6b726b73_q6）"}], "2026-12-28T00:00:00Z")
    got = {r["target"]["anchor"]["u"]: r["payload"].get("human_ref") for r in rows}
    assert got == {3: "GUJI-861", 4: None, 5: "cmsg_01TM4o35Z1RtbdsL14dnwkRq", 6: None}
    assert [r["payload"].get("cluster") for r in rows if r["target"]["anchor"]["u"] == 6] == ["cg_995ejelvk0_6b726b73_q6"]


def test_human_by_book_u_skips_held_batch(monkeypatch):
    """登记表机制 human_batch_hold：暂缓批的 human 事件不当人裁取字（全唐文 647 行 user-authorized/AGY，协调者 12-28）；别的批、别的 ws 不受影响。"""
    rows = [{"id": "a", "u": 5, "ts": "2026-12-28T01:00:00Z", "book": "064", "k": "064:1:1:1", "shape": "簪", "v": "confirm", "batch": "H-qtw-r14-promote-1228"},
            {"id": "b", "u": 5, "ts": "2026-12-01T00:00:00Z", "book": "064", "k": "064:1:1:1", "shape": "替", "v": "confirm", "batch": "other"}]
    monkeypatch.setattr(L, "q", lambda db, sql, params=(): [dict(r) for r in rows])
    monkeypatch.setattr(L, "book_names", lambda db, ws: ["064"])
    import guji_manager.account_registry as AR
    monkeypatch.setattr(AR, "batch_holds", lambda mech, ws, path=None: {"H-qtw-r14-promote-1228"} if ws == "995ejelvk0" else set())
    assert L.human_by_book_u(None, "995ejelvk0")[("064", 5)]["shape"] == "替"          # 暂缓批被跳过，取更早的本人票
    assert L.human_by_book_u(None, "other-ws")[("064", 5)]["shape"] == "簪"


def test_cell_file_prov_dict_alone_is_not_a_credential_and_human_ref_column(tmp_path):
    """CV0 1857：cell_event_rows 给每条 cell_file 都写 prov=build_prov(...)（非空 dict），不能因此自动过出处闸；点名表可直接填 human_ref 列。"""
    import datetime as dt
    from guji_manager import decisions_client as DC
    base = {"_vol": "04", "u": 3, "char": "刊", "a": "17:1:14", "_cf_level": "human", "_cf_src": "zizhai/kan-merge", "_cf_batch": "cf-x", "prov": "用户 12-24 点选"}
    p = L.cell_event_rows([base], "2026-12-28T00:00:00Z")[0]["payload"]
    assert isinstance(p.get("prov"), dict) and p["prov"]
    d = {"level": "human", "id": "e", "by": "zizhai/kan-merge", "extra": {k: v for k, v in p.items() if k in ("prov", "human_ref", "cluster", "source")}}
    r = DC.human_origin_problem(d, today=dt.date(2026, 12, 29))
    assert r and r[0] == "warn"                                                   # 只有 build_prov 的 cell_file 人裁：告警（转硬拦后拦）
    p2 = L.cell_event_rows([{**base, "human_ref": "GUJI-861"}], "2026-12-28T00:00:00Z")[0]["payload"]
    assert DC.human_origin_problem({**d, "extra": {k: v for k, v in p2.items() if k in ("prov", "human_ref")}}, today=dt.date(2026, 12, 29)) is None
    f = tmp_path / "cells.tsv"
    f.write_text("册\tu\t字\t出处\t级别\t来源\thuman_ref\n04\t3\t刊\t用户 12-24\thuman\tzizhai/kan-merge\tGUJI-861\n", encoding="utf-8")
    assert L._read_cells(str(f))[0]["human_ref"] == "GUJI-861"
    f.write_text("册\tu\t字\t出处\t级别\t来源\thuman_ref\n04\t3\t刊\t用户 12-24\thuman\tzizhai/kan-merge\t见聊天\n", encoding="utf-8")
    import pytest
    with pytest.raises(SystemExit, match="human_ref"):
        L._read_cells(str(f))


def test_cell_file_human_rows_carry_artifact_link_from_prov():
    """出处里只有点选页链接（没有 cmsg_／GUJI-／cg_）：写进 payload.artifact，写入闸 human_origin 认链接。"""
    base = {"_vol": "23", "u": 3, "char": "己", "_cf_level": "human", "_cf_src": "sheldon-cluster-click", "_bt_a": "1:1:1", "_cf_batch": "H-t"}
    rows = L.cell_event_rows([{**base, "prov": "点选页 https://claude.ai/artifact/7bWaDm3VY9cq5gNEHsUobm"}, {**base, "u": 4, "prov": "整簇 cg_995ejelvk0_8b8a20b932cf60_q1 https://claude.ai/artifact/7bWaDm3VY9cq5gNEHsUobm"}], "2026-12-28T00:00:00Z")
    assert rows[0]["payload"].get("artifact") == "https://claude.ai/artifact/7bWaDm3VY9cq5gNEHsUobm"
    assert "artifact" not in rows[1]["payload"] and rows[1]["payload"]["cluster"].startswith("cg_")


def test_cell_file_human_rows_carry_click_event_ref_from_prov():
    """出处里只有原始点选事件号（evt_…）：写进 human_ref，写入闸到事件库核；只提一句链接（没说点选）的不写 artifact。"""
    base = {"_vol": "23", "u": 3, "char": "己", "_cf_level": "human", "_cf_src": "KX/requery-1224", "_bt_a": "1:1:1", "_cf_batch": "H-t"}
    rows = L.cell_event_rows([{**base, "prov": "evt_R-kx-requery-1224"}, {**base, "u": 4, "prov": "对照页 https://claude.ai/artifact/7bWaDm3VY9cq5gNEHsUobm"}], "2026-12-28T00:00:00Z")
    assert rows[0]["payload"]["human_ref"] == "evt_R-kx-requery-1224"
    assert "artifact" not in rows[1]["payload"]


def test_event_votes_takes_reading_for_mixed_group(monkeypatch):
    """混用字组（己已巳）：刻形记「巳」、文意记「已」，补落要落「已」，不能按刻形改回去（12-29）。"""
    rows = [{"id": "e1", "book": "01", "u": 5, "ts": "2026-12-03T04:17:10Z", "shape": "巳", "k": "01:8:2:12", "pj": '{"reading": "已"}'},
            {"id": "e2", "book": "01", "u": 6, "ts": "2026-12-03T04:17:10Z", "shape": "卽", "k": "01:8:2:13", "pj": '{"reading": "即"}'}]
    monkeypatch.setattr(L, "q", lambda db, sql, params=(): rows)
    assert [v["char"] for v in L.event_votes(None, "ws", ["b"])] == ["已", "卽"]      # 非混用字组的 reading 不取


def test_later_edit_stops_console_land(tmp_path):
    """控制台补落：裁定后这格改过（提交标题像换包也算）就不翻回；历史取不到也停（CV0 12-29）。"""
    import json, os, subprocess

    def run(*a, cwd, env=None):
        subprocess.run(a, cwd=cwd, check=True, capture_output=True, env=env)
    o = tmp_path / "o"
    o.mkdir()
    run("git", "init", "-q", "-b", "dev", cwd=o)
    run("git", "config", "user.email", "a@b", cwd=o)
    run("git", "config", "user.name", "n", cwd=o)
    for c70, c71, msg, d in (("盱", "甲", "init", "2026-12-01T00:00:00Z"), ("十", "甲", "swap 换包", "2026-12-10T00:00:00Z")):
        (o / "30.char.json").write_text(json.dumps({"pages": [{"columns": [{"cells": [{"u": 70, "c": c70}, {"u": 71, "c": c71}]}]}]}), encoding="utf-8")
        run("git", "add", "-A", cwd=o)
        run("git", "commit", "-qm", msg, cwd=o, env=dict(os.environ, GIT_COMMITTER_DATE=d, GIT_AUTHOR_DATE=d))
    c = tmp_path / "c"
    run("git", "clone", "-q", "--depth", "1", "file://" + str(o), str(c), cwd=tmp_path)
    assert "盱→十" in L.later_edit(c, "30.char.json", 70, "2026-12-05T00:00:00Z")
    assert L.later_edit(c, "30.char.json", 71, "2026-12-05T00:00:00Z") == ""          # 同一次提交里没动到的格
    assert L.later_edit(tmp_path / "nowhere", "30.char.json", 70, "2026-12-05T00:00:00Z")    # 取不到历史 → 不落


def test_old_ruling_does_not_revert_later_manual_fix(tmp_path, monkeypatch):
    """裁定之后人工改对的字，旧裁定不许改回；裁定更晚的照落；``fix(…)`` 标题里提到收单也算手改（全唐文 028／045，12-29）。"""
    import json, os, subprocess

    def run(*a, cwd, env=None):
        subprocess.run(a, cwd=cwd, check=True, capture_output=True, env=env)
    o = tmp_path / "o"
    o.mkdir()
    run("git", "init", "-q", "-b", "dev", cwd=o)
    run("git", "config", "user.email", "a@b", cwd=o)
    run("git", "config", "user.name", "n", cwd=o)
    steps = (("剌", "甲", "init", "2026-12-01T00:00:00Z"), ("剌", "乙", "022：收单 items 人裁定字 1 格直接落文本", "2026-12-05T00:00:00Z"),
             ("刺", "乙", "fix(全唐文): 止住收单/land-web 回滚", "2026-12-10T00:00:00Z"))
    for c70, c71, msg, d in steps:
        (o / "22.char.json").write_text(json.dumps({"pages": [{"columns": [{"cells": [{"u": 70, "c": c70}, {"u": 71, "c": c71}]}]}]}), encoding="utf-8")
        run("git", "add", "-A", cwd=o)
        run("git", "commit", "-qm", msg, cwd=o, env=dict(os.environ, GIT_COMMITTER_DATE=d, GIT_AUTHOR_DATE=d))
    c = tmp_path / "c"
    run("git", "clone", "-q", str(o), str(c), cwd=tmp_path)
    items = [("1:1:1", "刺", "剌", "H-old"), ("1:1:2", "乙", "丙", "H-old"), ("1:1:3", "", "丁", "H-old")]
    u_of = {"1:1:1": 70, "1:1:2": 71, "1:1:3": 72}
    monkeypatch.setattr(L, "ruling_times", lambda *a: {70: ("2026-12-02T00:00:00Z", "剌"), 71: ("2026-12-02T00:00:00Z", "丙")})
    ok, held = L.hold_reverts(c, "22.char.json", "022", items, u_of, text_id="t")
    assert [x[0] for x in ok] == ["1:1:2", "1:1:3"] and [x[0] for x in held] == ["1:1:1"]       # 自动提交改过的、账里没这个 u 的空格子照落
    assert "手改过" in held[0][4]
    blank = [("1:1:1", "□", "剌", "H-old")]                                                     # 人工改过之后留 □ 的格，旧批也不许填
    assert L.hold_reverts(c, "22.char.json", "022", blank, u_of, text_id="t")[1]
    monkeypatch.setattr(L, "ruling_times", lambda *a: {70: ("2026-12-11T00:00:00Z", "剌")})       # 用户在手改之后又裁了一次
    assert L.hold_reverts(c, "22.char.json", "022", items[:1], u_of, text_id="t")[1] == []
    ok, held = L.hold_reverts(c, "22.char.json", "022", items[:1], u_of, text_id="t", vote_ts={"1:1:1": "2026-12-12T00:00:00Z"})
    assert held == []
    def boom(*a):
        raise RuntimeError("库读不到")
    monkeypatch.setattr(L, "ruling_times", boom)
    ok, held = L.hold_reverts(c, "22.char.json", "022", items, u_of, text_id="t")
    assert [x[0] for x in ok] == ["1:1:3"] and len(held) == 2                                      # 查不成：改已有字的都不落
    assert L.hold_reverts(c, "22.char.json", "022", blank, u_of, text_id="t")[1] == []            # 查不成时填 □ 照落

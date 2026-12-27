"""推库两道闸（2026-12-01 CV0 要、GM2 做）：

①人裁作废硬闸：推库让 `feedback/lists/stale_verdicts.tsv` 多出行（= 作废人裁）时缺省拒推；演练报清单与指纹，
  带对的指纹（`GUJI_APPROVE_VOIDS`）才实推，指纹不对、清单变了都不认。
②悬空范本闸 a：删了实例、同 id 范本还在、又没有撤例记录 → 拒推；正常撤例（删范本＋记撤例）照推。
"""
from __future__ import annotations

import json

import pytest
from _helpers.git import commit as _commit, git as _git


def _line(**kw) -> str:
    return json.dumps(kw, ensure_ascii=False, sort_keys=True)




@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "ws-repo"
    r.mkdir()
    _git(r, "init", "-q")
    return r


@pytest.fixture
def conn():
    from guji_manager.datastore.d1conn import Conn, SqliteBackend
    c = Conn(SqliteBackend())
    try:
        yield c
    finally:
        c.close()


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("GUJI_APPROVE_VOIDS", raising=False)
    monkeypatch.delenv("GUJI_ALLOW_DANGLING_EXEMPLARS", raising=False)


IDS = ("v2:vol03:1:1:1", "v2:vol03:1:1:2")


def _seed(conn, repo, files, monkeypatch):
    """首推（库里还没有作废标记文件、本地有一行旧标记）也算新增作废：演练拿指纹、带上推。"""
    from guji_manager.datastore.importer import import_commit
    c = _commit(repo, files, "c1")
    fp = import_commit(conn, repo, c, dry_run=True).voids["fingerprint"]
    monkeypatch.setenv("GUJI_APPROVE_VOIDS", fp)
    import_commit(conn, repo, c)
    monkeypatch.delenv("GUJI_APPROVE_VOIDS")


def _inst(iid):
    p = iid.split(":")
    return _line(instance_id=iid, source_id="v2", page=p[2], col=int(p[3]), idx=int(p[4]),
                 label="曰", semantic="曰", updated_at="t")


def _base(ids=IDS, ex=IDS, ev=(), stale: bytes = b"vol03:9:9:9\t20261101T0000\told\n") -> dict[str, bytes | None]:
    return {
        "W/workspace.yaml": b"id: tws\n",
        "W/books/vol03.yaml": "id: vol03\ntitle: 卷三\n".encode(),
        "W/feedback/lists/stale_verdicts.tsv": stale,
        "W/output/glyph_store/instances/v2.jsonl": "".join(_inst(i) + "\n" for i in ids).encode(),
        "W/output/glyph_store/exemplars.jsonl": "".join(
            _line(edition_tag="e", char="曰", instance_id=i, role="seed", added_at="t") + "\n" for i in ex).encode(),
        "W/output/glyph_store/evictions.jsonl": "".join(
            _line(instance_id=i, char="曰", reason="glyph_audit", at="u") + "\n" for i in ev).encode(),
    }


def test_new_void_lines_refused_until_fingerprint_approved(repo, conn, monkeypatch):
    from guji_manager.datastore.importer import HumanVoidRefused, import_commit

    _seed(conn, repo, _base(), monkeypatch)
    stale = b"vol03:9:9:9\t20261101T0000\told\n" + b"03:1:1:1\t20261201T0600\tglyph_audit relabel evt_x\n"
    c2 = _commit(repo, _base(stale=stale), "c2")
    # 演练：不拦，报清单和指纹
    dry = import_commit(conn, repo, c2, dry_run=True)
    assert dry.voids["n"] == 1 and dry.voids["cells"][0]["cell"] == "03:1:1:1"
    assert dry.voids["approved"] is False
    fp = dry.voids["fingerprint"]
    # 实推没凭据：拒，库不动
    with pytest.raises(HumanVoidRefused) as ei:
        import_commit(conn, repo, c2)
    assert fp in str(ei.value) and "keep-human" in str(ei.value)
    raw = "".join(r[0] for r in conn.execute("SELECT raw FROM file_chunks ORDER BY src_line"))
    assert "03:1:1:1" not in raw
    # 指纹不对：仍拒
    monkeypatch.setenv("GUJI_APPROVE_VOIDS", "0" * 16)
    with pytest.raises(HumanVoidRefused):
        import_commit(conn, repo, c2)
    # 清单变了（又多一格）：旧指纹不认
    c3 = _commit(repo, _base(stale=stale + b"03:1:1:2\t20261201T0601\tglyph_audit evict evt_y\n"), "c3")
    monkeypatch.setenv("GUJI_APPROVE_VOIDS", fp)
    with pytest.raises(HumanVoidRefused):
        import_commit(conn, repo, c3)
    # 回到 c2、带对的指纹：推
    rep = import_commit(conn, repo, c2)
    assert rep.voids["approved"] is True
    raw = "".join(r[0] for r in conn.execute("SELECT raw FROM file_chunks ORDER BY src_line"))
    assert "03:1:1:1" in raw
    # 再推同一提交：没有新增作废行，不再要凭据
    monkeypatch.delenv("GUJI_APPROVE_VOIDS")
    assert import_commit(conn, repo, c2).voids is None


def test_removing_void_lines_or_other_lists_not_gated(repo, conn, monkeypatch):
    from guji_manager.datastore.importer import import_commit

    _seed(conn, repo, _base(), monkeypatch)
    rep = import_commit(conn, repo, _commit(repo, _base(stale=b""), "c2"), allow_delete=True)
    assert rep.voids is None


def test_first_push_of_existing_void_file_is_gated(repo, conn):
    """库里还没有这个文件、本地已有作废行：同样算新增作废（v0.7.58 起新名作废标记直接生效）。"""
    from guji_manager.datastore.importer import HumanVoidRefused, import_commit

    with pytest.raises(HumanVoidRefused):
        import_commit(conn, repo, _commit(repo, _base(), "c1"))


def test_dangling_exemplar_refused(repo, conn, monkeypatch):
    from guji_manager.datastore.importer import DanglingExemplarRefused, import_commit

    import_commit(conn, repo, _commit(repo, _base(stale=b""), "c1"))
    # 删了实例 1:1:2，范本还在、没撤例 → 拒，dry-run 也拒
    c2 = _commit(repo, _base(ids=IDS[:1], stale=b""), "c2")
    with pytest.raises(DanglingExemplarRefused) as ei:
        import_commit(conn, repo, c2, dry_run=True)
    assert IDS[1] in str(ei.value)
    with pytest.raises(DanglingExemplarRefused):
        import_commit(conn, repo, c2, allow_delete=True)      # --allow-delete 不放行
    assert conn.execute("SELECT count(*) FROM glyph_instances").fetchone()[0] == 2
    # 应急放行
    monkeypatch.setenv("GUJI_ALLOW_DANGLING_EXEMPLARS", "1")
    import_commit(conn, repo, c2, dry_run=True)


def test_normal_evict_passes(repo, conn):
    """正常撤例：实例、范本一起删，记撤例 → 照推。"""
    from guji_manager.datastore.importer import import_commit

    import_commit(conn, repo, _commit(repo, _base(stale=b""), "c1"))
    rep = import_commit(conn, repo, _commit(repo, _base(ids=IDS[:1], ex=IDS[:1], ev=IDS[1:], stale=b""), "c2"))
    assert rep.per_table["glyph_instances"]["delete"] == 1
    assert rep.per_table["glyph_exemplars"]["delete"] == 1


def test_evicted_but_exemplar_left_with_record_passes(repo, conn):
    """范本还在、但有撤例记录（库里已有的也算）：不归闸 a 管。"""
    from guji_manager.datastore.importer import import_commit

    import_commit(conn, repo, _commit(repo, _base(ev=IDS[1:], stale=b""), "c1"))
    rep = import_commit(conn, repo, _commit(repo, _base(ids=IDS[:1], ev=IDS[1:], stale=b""), "c2"))
    assert rep.per_table["glyph_instances"]["delete"] == 1


def _adm(iid, at):
    return _line(instance_id=iid, char="曰", provenance="auto", evidence="{}", admitted_at=at)


def _with_adm(files, at):
    files["W/output/glyph_store/admissions.jsonl"] = "".join(_adm(i, at) + "\n" for i in IDS).encode()
    return files


def test_evicted_repush_refused(repo, conn, monkeypatch):
    """撤过例的实例又被本机库推进来（入库早于撤例）→ 拒；殿本 913 个事故（GM2-1223）。"""
    from guji_manager.datastore.importer import EvictedRepushRefused, import_commit

    # 本机：实例、范本都在，撤例记录也有（at=u，入库 t 早于 u），中心库里什么都没有
    f = _with_adm(_base(ev=IDS[1:], stale=b""), "2026-12-01T00:00:00Z")
    f["W/output/glyph_store/evictions.jsonl"] = _line(instance_id=IDS[1], char="曰", reason="rekey",
                                                      at="2026-12-02T00:00:00Z").encode() + b"\n"
    c1 = _commit(repo, f, "c1")
    with pytest.raises(EvictedRepushRefused) as ei:
        import_commit(conn, repo, c1, dry_run=True)
    assert IDS[1] in str(ei.value) and IDS[0] not in str(ei.value)
    monkeypatch.setenv("GUJI_ALLOW_EVICTED_REPUSH", "1")        # 旧开关：设了就报错并指新用法，不悄悄放行
    with pytest.raises(SystemExit):
        import_commit(conn, repo, c1, dry_run=True)


def test_evicted_repush_different_char_passes(repo, conn):
    """撤的是「曰」、现在入库的是「無」（改键把新样本放到被撤过的旧号上，ZM 12-23 的 v2:vol01:10:9:12）→ 不拦。"""
    from guji_manager.datastore.importer import import_commit

    f = _with_adm(_base(ev=IDS[1:], stale=b""), "2026-12-01T00:00:00Z")
    f["W/output/glyph_store/instances/v2.jsonl"] = f["W/output/glyph_store/instances/v2.jsonl"].decode().replace(
        '"label": "曰"', '"label": "無"').replace('"semantic": "曰"', '"semantic": "無"').encode()
    f["W/output/glyph_store/exemplars.jsonl"] = f["W/output/glyph_store/exemplars.jsonl"].decode().replace(
        '"char": "曰"', '"char": "無"').encode()
    f["W/output/glyph_store/evictions.jsonl"] = _line(instance_id=IDS[1], char="曰", reason="rekey",
                                                      at="2026-12-02T00:00:00Z").encode() + b"\n"
    import_commit(conn, repo, _commit(repo, f, "c1"), dry_run=True)


def test_evicted_repush_message_lists_chars(repo, conn):
    """拒推的说明里列出是哪几条、撤的字和现入的字。"""
    from guji_manager.datastore.importer import EvictedRepushRefused, import_commit

    f = _with_adm(_base(ev=IDS[1:], stale=b""), "2026-12-01T00:00:00Z")
    f["W/output/glyph_store/evictions.jsonl"] = _line(instance_id=IDS[1], char="曰", reason="rekey",
                                                      at="2026-12-02T00:00:00Z").encode() + b"\n"
    with pytest.raises(EvictedRepushRefused) as ei:
        import_commit(conn, repo, _commit(repo, f, "c1"), dry_run=True)
    assert "撤「曰」，现入「曰」，同字" in str(ei.value)


def test_evicted_then_readmitted_passes(repo, conn):
    """撤例之后又正常入库（入库时间晚于撤例）不拦。"""
    from guji_manager.datastore.importer import import_commit

    f = _with_adm(_base(ev=IDS[1:], stale=b""), "2026-12-05T00:00:00Z")
    f["W/output/glyph_store/evictions.jsonl"] = _line(instance_id=IDS[1], char="曰", reason="rekey",
                                                      at="2026-12-02T00:00:00Z").encode() + b"\n"
    import_commit(conn, repo, _commit(repo, f, "c1"))


def test_evicted_stock_in_central_does_not_block_other_pushes(repo, conn, monkeypatch):
    """库里已有的撤过例存量不拦别的推库（只看这次新增的行）。"""
    from guji_manager.datastore.importer import import_commit

    f = _with_adm(_base(ev=IDS[1:], stale=b""), "2026-12-01T00:00:00Z")
    f["W/output/glyph_store/evictions.jsonl"] = _line(instance_id=IDS[1], char="曰", reason="rekey",
                                                      at="2026-12-02T00:00:00Z").encode() + b"\n"
    from guji_manager.datastore import importer as _imp
    monkeypatch.setattr(_imp, "_evicted_repush", lambda *a, **k: [])      # 造「库里已有撤过例存量」：只这一次不判
    import_commit(conn, repo, _commit(repo, f, "c1"))
    monkeypatch.undo()
    f2 = dict(f)
    f2["W/books/vol03.yaml"] = "id: vol03\ntitle: 卷三改\n".encode()
    import_commit(conn, repo, _commit(repo, f2, "c2"))


def test_only_paths_instances_checks_central_exemplars(repo, conn):
    """只推实例文件（only_paths 不含范本）：拿库里的范本比。"""
    from guji_manager.datastore.importer import (
        DanglingExemplarRefused,
        import_commit,
        import_scans,
    )
    from guji_manager.datastore.scope import scan_files

    import_commit(conn, repo, _commit(repo, _base(stale=b""), "c1"))
    p = "output/glyph_store/instances/v2.jsonl"
    sc = scan_files([("workspace.yaml", lambda: b"id: tws\n"), (p, lambda: (_inst(IDS[0]) + "\n").encode())], "W")
    with pytest.raises(DanglingExemplarRefused):
        import_scans(conn, [sc], label="t", allow_delete=True, only_paths={p})


def test_human_ctx_backfill_lines():
    from guji_manager.datastore.human_ctx_backfill import fix_line, plan_files

    ev = lambda m, **kw: json.dumps({"id": "e1", "actor": "model", "kind": "ctx_ruling", "reviewer": None,  # noqa: E731
                                     "payload": {"char": "宫", "model": m, **kw}, "target": {"key": "21:1:1:1"}},
                                    ensure_ascii=False)
    new = json.loads(fix_line(ev("user-quick-page"), "sheldon"))
    assert new["actor"] == "user" and new["reviewer"] == "sheldon"
    assert new["payload"]["level"] == "human" and new["payload"]["by"] == "sheldon" and new["payload"]["char"] == "宫"
    assert list(new) == ["id", "actor", "kind", "reviewer", "payload", "target"]       # 键序不变
    assert fix_line(ev("claude-session"), "sheldon") is None
    assert fix_line(ev("user-quick-page", level="human"), "sheldon") is None          # 已回填：重跑空操作
    files = {"feedback/rulings/b.jsonl": (ev("人看图核(形近字线)") + "\n" + ev("m") + "\n").encode()}
    p = plan_files(files, "sheldon")
    assert len(p["rows"]) == 1 and p["changed"]["feedback/rulings/b.jsonl"].endswith(b"\n")
    assert p["changed"]["feedback/rulings/b.jsonl"].split(b"\n")[1] == ev("m").encode()


def test_human_ctx_backfill_by_batch():
    from guji_manager.datastore.human_ctx_backfill import fix_line

    ev = lambda b: json.dumps({"id": "e1", "actor": "model", "batch": b, "kind": "ctx_ruling",  # noqa: E731
                               "payload": {"char": "望", "model": "claude-session"}}, ensure_ascii=False)
    for b in ("wang-sheldon-20261127", "wang-sheldon-20261127~u"):
        new = json.loads(fix_line(ev(b), "sheldon"))
        assert new["actor"] == "user" and new["payload"]["level"] == "human"
    assert fix_line(ev("llm-session-qtw-20261121-l3t"), "sheldon") is None


def test_label_without_ruling_warns(repo, conn, capsys):
    """新入库的行没带裁定事件号、或带的事件不在裁定表 → 只告警不拦（CV3 12-23 殿本 6 格）。"""
    from guji_manager.datastore.importer import import_commit

    f = _with_adm(_base(ev=IDS[1:], stale=b""), "2026-12-01T00:00:00Z")
    f["W/output/glyph_store/admissions.jsonl"] = (
        _line(instance_id=IDS[0], char="曰", provenance="auto", evidence="{}", admitted_at="2026-12-01T00:00:00Z") + "\n"
        + _line(instance_id=IDS[1], char="曰", provenance="auto", evidence='{"event": "evt_x_1"}',
                admitted_at="2026-12-01T00:00:00Z") + "\n").encode()
    rep = import_commit(conn, repo, _commit(repo, f, "c1"), dry_run=True)
    assert any(IDS[0] in x and "没带事件号" in x for x in rep.label_no_ruling)
    # 殿本 freemdict 那类：evidence 带了事件号，裁定表里却没有这个事件 → 也要报（CV3 12-23 的 6 格）
    assert any(IDS[1] in x and "事件不在裁定表" in x for x in rep.label_no_ruling)
    assert "没带裁定事件号" in capsys.readouterr().err


def test_admit_skips_not_consumed_and_not_retried_until_ledger_changes(tmp_path):
    """没绑上的事件不记已消费；跳过账记原因＋账版本，账没变不再重试，账变了再试（GM2 12-23）。"""
    import json
    from types import SimpleNamespace as NS
    from guji_manager.feedback import auto_admit as aa

    root = tmp_path
    (root / "uid").mkdir()
    (root / "uid" / "9.jsonl").write_text(json.dumps({"page": 3, "ts": "t1", "map": {"9:3:1:1": 5}}) + "\n")
    log = NS(root=root)
    e = NS(id="evt_a", target=NS(key="9:3:1:1", book="9"))
    aa.record_skips(log, {"evt_a": e}, {"evt_a": "x"})
    sk = aa.read_skips(log)
    assert sk["evt_a"]["sig"] == "t1" and sk["evt_a"]["reason"] == "x"
    assert aa._ledger_sig(log, "9", "3") == "t1"
    (root / "uid" / "9.jsonl").write_text((root / "uid" / "9.jsonl").read_text()
                                          + json.dumps({"page": 3, "ts": "t2", "map": {"9:3:1:1": 5}}) + "\n")
    assert aa._ledger_sig(log, "9", "3") != sk["evt_a"]["sig"]          # 账变了：值得再试


def test_admit_gap_report(tmp_path, monkeypatch):
    """缺口日报：human confirm 超过 N 小时没消费 → 扣掉图片字／无 u／键过期，只剩真缺口；用户本人键过期单列；跳过账按原因报。"""
    from types import SimpleNamespace as NS
    from datetime import datetime, timezone
    from guji_manager.feedback import auto_admit as aa
    from guji_manager.feedback import consumers as cons
    from guji_manager.ops import admit_gap

    def ev(i, key, shape, u, batch="B", ts="2026-12-22T00:00:00Z", actor="user"):
        return NS(id=i, kind="confirm", payload={"level": "human", "shape": shape}, ts=ts, batch=batch, actor=actor,
                  target=NS(key=key, book=key.split(":")[0], anchor={"u": u} if u else {}))
    evs = [ev("e1", "9:3:1:1", "甲", 5, "B1"), ev("e2", "9:3:1:2", "甲", 6, ts="2026-12-23T09:59:00Z"),
           ev("e3", "9:3:1:3", "〓", 7), ev("e4", "9:3:1:4", "乙", None), ev("e5", "9:3:1:5", "乙", 8)]
    monkeypatch.setattr(aa, "pending_pairs", lambda log, table: {"glyphdb_admit": [(e, 0) for e in evs]})
    monkeypatch.setattr(aa, "read_skips", lambda log: {"x": {"reason": "没绑上"}})
    monkeypatch.setattr(cons, "_ledger_cell_of_u", lambda bk, pg, u, memo: {5: "9:3:1:1", 8: "9:3:2:9"}.get(u))
    r = admit_gap.gap(NS(root=tmp_path), None, 6, now=datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc),
                      db_path=str(tmp_path / "none.db"))
    assert r["真缺口_按批"] == {"B1": 1} and r["跳过_按原因"] == {"没绑上": 1}
    assert r["待入库_按类"] == {"真缺口": 1, "图片字": 1, "无u(旧格号)": 1, "键过期·用户本人": 1}
    assert r["用户本人键过期（不扣，单列）"] == ["9:3:1:5（B）"]


def _td(conn, eid, ts, level="human", confirmed=1):
    conn.add_group([("INSERT INTO text_decision (ws, id, book, unit, kind, value, level, submitted_by, ts, confirmed) "
                     "VALUES (?, ?, 'b', 'cell', 'confirm', '曰', ?, 'u', ?, ?)", ["tws", eid, level, ts, confirmed])])


def _repush_files(why, evidence):
    f = _with_adm(_base(ev=IDS[1:], stale=b""), "2026-12-01T00:00:00Z")
    f["W/output/glyph_store/admissions.jsonl"] = (
        _line(instance_id=IDS[1], char="曰", provenance="auto", evidence=evidence,
              admitted_at="2026-12-01T00:00:00Z") + "\n").encode()
    f["W/output/glyph_store/evictions.jsonl"] = _line(instance_id=IDS[1], char="曰", reason=why,
                                                      at="2026-12-02T00:00:00Z").encode() + b"\n"
    return f


def test_evicted_repush_released_by_later_human_ruling(repo, conn):
    """撤例只对当时那条入库事件有效：带着晚于撤例的人裁事件来的是新入库，放行并留记录（康熙 04 閒簇 12 格，GM2 12-23）。"""
    from guji_manager.datastore import importer
    from guji_manager.datastore.importer import import_commit

    _td(conn, "evt_new", "2026-12-03T00:00:00Z")
    importer.RELEASED_REPUSH.clear()
    rep = import_commit(conn, repo, _commit(repo, _repush_files("只退样本 来路作废", '{"event": "evt_new"}'), "c1"), dry_run=True)
    assert any(IDS[1] in x and "evt_new" in x for x in rep.repush_released)


def test_evicted_repush_image_reason_still_refused(repo, conn):
    """撤例说明是图的问题（切坏、不净）：人裁也不能让坏图进库，照拦。"""
    from guji_manager.datastore.importer import EvictedRepushRefused, import_commit

    _td(conn, "evt_new", "2026-12-03T00:00:00Z")
    with pytest.raises(EvictedRepushRefused):
        import_commit(conn, repo, _commit(repo, _repush_files("图不净", '{"event": "evt_new"}'), "c1"), dry_run=True)


def test_evicted_repush_older_or_nonhuman_ruling_refused(repo, conn):
    """事件早于撤例、或不是人裁，不放行。"""
    from guji_manager.datastore.importer import EvictedRepushRefused, import_commit

    _td(conn, "evt_old", "2026-12-01T12:00:00Z")
    _td(conn, "evt_ai", "2026-12-03T00:00:00Z", level="ai")
    for ev in ("evt_old", "evt_ai"):
        with pytest.raises(EvictedRepushRefused):
            import_commit(conn, repo, _commit(repo, _repush_files("来路作废", '{"event": "%s"}' % ev), ev), dry_run=True)


def test_evicted_repush_new_event_older_than_eviction_released(repo, conn):
    """按事件比不按时间比：撤例晚于点选时间，只要依据的人裁事件不是当初被撤样本的那条，就是新入库（KX 閒簇）；同一条照拦。"""
    from guji_manager.datastore import importer
    from guji_manager.datastore.importer import EvictedRepushRefused, import_commit

    _td(conn, "evt_new", "2026-12-01T12:00:00Z")                 # 早于撤例 12-02
    _td(conn, "evt_old", "2026-12-01T10:00:00Z")
    base = _base(ids=IDS[:1], ex=IDS[:1], stale=b"")
    base["W/output/glyph_store/admissions.jsonl"] = (
        _line(instance_id=IDS[1], char="曰", provenance="auto", evidence='{"event": "evt_old"}',
              admitted_at="2026-12-01T00:00:00Z") + "\n").encode()
    import_commit(conn, repo, _commit(repo, base, "c0"))             # 中心库里先有「依据 evt_old」的入库行
    importer.RELEASED_REPUSH.clear()
    rep = import_commit(conn, repo, _commit(repo, _repush_files("来路作废", '{"event": "evt_new"}'), "c1"), dry_run=True)
    assert any("evt_new" in x for x in rep.repush_released)
    with pytest.raises(EvictedRepushRefused):
        import_commit(conn, repo, _commit(repo, _repush_files("来路作废", '{"event": "evt_old"}'), "c2"), dry_run=True)


def test_evicted_repush_backfill_of_same_ruling_refused(repo, conn):
    """当初依据 evt_old 的样本撤了，拿 bf:evt_old（同一张票的补记行）再推，不算新人裁，照拦。"""
    from guji_manager.datastore.importer import EvictedRepushRefused, import_commit

    _td(conn, "bf:evt_old", "2026-12-01T10:00:00Z")
    base = _base(ids=IDS[:1], ex=IDS[:1], stale=b"")
    base["W/output/glyph_store/admissions.jsonl"] = (
        _line(instance_id=IDS[1], char="曰", provenance="auto", evidence='{"event": "evt_old"}',
              admitted_at="2026-12-01T00:00:00Z") + "\n").encode()
    import_commit(conn, repo, _commit(repo, base, "c0"))
    with pytest.raises(EvictedRepushRefused):
        import_commit(conn, repo, _commit(repo, _repush_files("来路作废", '{"event": "bf:evt_old"}'), "c1"), dry_run=True)


def test_evicted_repush_backfilled_ballot_after_retire_released(repo, conn):
    """脉经 2:64:3:18a「千」实情：被撤样本依据的是 AI 批事件，撤后本人点票经补记行 bf:<票号> 入库 → 依据不同，放行。"""
    from guji_manager.datastore import importer
    from guji_manager.datastore.importer import import_commit

    _td(conn, "bf:cr:i:pi_x:V~1", "2026-12-03T00:00:00Z")            # 晚于撤例 12-02
    base = _base(ids=IDS[:1], ex=IDS[:1], stale=b"")
    base["W/output/glyph_store/admissions.jsonl"] = (
        _line(instance_id=IDS[1], char="曰", provenance="auto", evidence='{"event": "evt_ai_batch"}',
              admitted_at="2026-12-01T00:00:00Z") + "\n").encode()
    import_commit(conn, repo, _commit(repo, base, "c0"))
    importer.RELEASED_REPUSH.clear()
    rep = import_commit(conn, repo, _commit(repo, _repush_files("只退样本 t", '{"event": "bf:cr:i:pi_x:V~1"}'), "c1"), dry_run=True)
    assert any(IDS[1] in x for x in rep.repush_released)


def test_bound_key_unanchored_accepted_when_u_matches_ledger(tmp_path, monkeypatch):
    """绑定「未锚定」（点选没带框）但事件 u 在现行账里正是事件键那一格 → 采信；u 对不上或没有 u 不采信（康熙 03:68:4:16a「歲」）。"""
    from types import SimpleNamespace as NS
    from guji_manager.feedback import consumers as cons

    monkeypatch.setattr(cons, "_ledger_cell_of_u", lambda bk, pg, u, memo: {5: "9:3:1:1"}.get(u))
    row = {"status": "unanchored", "bound": None, "key": "9:3:1:1"}
    mk = lambda a: NS(id="e1", ts="t", target=NS(key="9:3:1:1", anchor=a))
    bo = lambda book, page: {"e1": row}
    assert cons._bound_key(mk({"u": 5}), "9", bo, {}) == "9:3:1:1"
    assert cons._bound_key(mk({"u": 6}), "9", bo, {}) is None
    assert cons._bound_key(mk({}), "9", bo, {}) is None


def test_cluster_evidence_tags_cluster_events():
    """整簇点选事件入库自带 selection／cluster／not_gold；普通事件不带。"""
    from types import SimpleNamespace as NS
    from guji_manager.feedback.consumers import _cluster_evidence

    assert _cluster_evidence(NS(payload={"source": "cluster_judge", "doc_id": "b3_x"})) == \
        {"selection": "整簇点选", "cluster": "b3_x", "not_gold": True}
    assert _cluster_evidence(NS(payload={"evidence": {"gid": "g1", "selection": "整簇点选"}}))["cluster"] == "g1"
    assert _cluster_evidence(NS(payload={"level": "human"})) == {}


def test_admit_cells_pick_events():
    """按格补库选事件：按事件号；或按（册，u）取每个 u 上最晚的 confirm。"""
    from types import SimpleNamespace as NS
    from guji_manager.ops.admit_cells import pick_events

    mk = lambda i, ts, u, book="2", kind="confirm", lv="human": NS(id=i, ts=ts, kind=kind, payload={"level": lv}, batch="", target=NS(book=book, anchor={"u": u}))
    evs = [mk("a", "t1", 5), mk("b", "t2", 5), mk("c", "t1", 6), mk("d", "t3", 5, kind="note"), mk("e", "t1", 5, book="3")]
    assert [e.id for e in pick_events(evs, ids=["c"])] == ["c"]
    got = {e.id for e in pick_events(evs, book="02", us={5, 6})}
    assert got == {"b", "c"}
    evs.append(mk("f", "t9", 5, lv="ai"))                       # 更晚的 AI 票不能顶掉人裁（--u 只认 level=human）
    assert {e.id for e in pick_events(evs, book="02", us={5, 6})} == {"b", "c"}


def test_evicted_repush_void_record_exempts_only_listed(repo, conn):
    """撤例作废记录（ops.evict_void）：单上那条放行，单外撤过例的照旧拦（GM2 12-25）。"""
    from guji_manager.datastore.importer import EvictedRepushRefused, import_commit
    from guji_manager.ops.evict_void import make_reason

    f = _with_adm(_base(ev=IDS[1:], stale=b""), "2026-12-01T00:00:00Z")
    orig = "2026-12-02T00:00:00Z"
    f["W/output/glyph_store/evictions.jsonl"] = (
        _line(instance_id=IDS[0], char="曰", reason="误停", at=orig) + "\n"
        + _line(instance_id=IDS[1], char="曰", reason="误停", at=orig) + "\n"
        + _line(instance_id=IDS[0], char="曰", reason=make_reason(orig, "KX", "误停"), at="2026-12-25T13:00:00Z") + "\n").encode()
    with pytest.raises(EvictedRepushRefused) as ei:
        import_commit(conn, repo, _commit(repo, f, "c1"), dry_run=True)
    assert IDS[1] in str(ei.value) and IDS[0] not in str(ei.value)

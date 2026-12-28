"""收单补 route 遇停落名单／human_batch_hold：crop_exclude、glyphdb_admit 跳过并计数（GM4 12-28，全唐文 12-23 认不出 5 格）。
事件取自库里 H-web-022-2026-12-23-1412_000001 的真实形状（去会员号）。"""
import json
from types import SimpleNamespace as NS

from guji_manager.feedback import consumers as C


def _ev(key="022:146:5:12", u=24985, batch="H-web-022-2026-12-23-1412"):
    return NS(id=f"evt_{batch}_000001", batch=batch, kind="confirm", ts="2026-12-23T14:13:47Z", level="human", actor="user",
              payload={"by": "member:X", "channel": "web_vote", "level": "human", "note": "", "v": "figure", "unk": "无法识别"},
              target=NS(key=key, unit="cell", book="022", anchor={"u": u}))


def _ws(tmp_path, monkeypatch):
    (tmp_path / ".central.json").write_text(json.dumps({"ws": "995ejelvk0"}), encoding="utf-8")
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    monkeypatch.setattr(C, "is_ai_negative", lambda e: False)


def test_crop_exclude_skips_held_batch_and_counts(tmp_path, monkeypatch):
    _ws(tmp_path, monkeypatch)
    monkeypatch.setattr("guji_manager.account_registry.batch_holds", lambda m, ws, *a, **k: {"H-web-022-2026-12-23-1412"})
    monkeypatch.setattr("guji_manager.land_stop.check_by_u", lambda *a, **k: None)
    r = C.crop_exclude([(_ev(), None)], dry_run=True)
    assert r.added == 0 and r.held_stop == 1


def test_crop_exclude_skips_stop_list_u(tmp_path, monkeypatch):
    _ws(tmp_path, monkeypatch)
    monkeypatch.setattr("guji_manager.account_registry.batch_holds", lambda *a, **k: set())
    monkeypatch.setattr("guji_manager.land_stop.check_by_u", lambda ws, vol, u, addr=None: "在停落名单-u.tsv" if u == 24985 else None)
    assert C.crop_exclude([(_ev(), None)], dry_run=True).held_stop == 1


def test_crop_exclude_unheld_still_writes(tmp_path, monkeypatch):
    _ws(tmp_path, monkeypatch)
    monkeypatch.setattr("guji_manager.account_registry.batch_holds", lambda *a, **k: set())
    monkeypatch.setattr("guji_manager.land_stop.check_by_u", lambda *a, **k: None)
    r = C.crop_exclude([(_ev(u=1, key="022:1:1:1", batch="H-other"), None)], dry_run=True)
    assert r.added == 1 and r.held_stop == 0


def test_held_events_not_marked_consumed_and_reported(tmp_path, monkeypatch):
    """命中的事件进 retry_ids（收单不记已消费），held_stop 出现在结果字典里；未命中的不进。"""
    _ws(tmp_path, monkeypatch)
    monkeypatch.setattr("guji_manager.account_registry.batch_holds", lambda *a, **k: set())
    monkeypatch.setattr("guji_manager.land_stop.check_by_u", lambda ws, vol, u, addr=None: "在停落名单-u.tsv" if u == 24985 else None)
    hit, ok = _ev(), _ev(u=1, key="022:1:1:1", batch="H-other")
    r = C.crop_exclude([(hit, None), (ok, None)], dry_run=True)
    assert r.retry_ids == [hit.id] and r.to_dict()["held_stop"] == 1 and r.added == 1


def test_no_central_json_not_released(tmp_path, monkeypatch, capsys):
    """没有 .central.json 的目录：判不了停落名单，不放行——不写排除名单、计 held_unknown、事件进 retry_ids、有告警。"""
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    monkeypatch.setattr(C, "is_ai_negative", lambda e: False)
    lst = tmp_path / "ex.jsonl"
    e = _ev()
    r = C.crop_exclude([(e, None)], list_path=str(lst))
    assert r.added == 0 and not lst.exists()
    assert r.held_stop == 1 and r.held_unknown == 1 and r.retry_ids == [e.id]
    assert r.to_dict()["held_unknown"] == 1
    assert "判不了停落名单" in capsys.readouterr().err


def test_list_unreadable_not_released(tmp_path, monkeypatch):
    _ws(tmp_path, monkeypatch)
    monkeypatch.setattr("guji_manager.account_registry.batch_holds", lambda *a, **k: set())

    def boom(*a, **k):
        raise OSError("名单取不到")
    monkeypatch.setattr("guji_manager.land_stop.check_by_u", boom)
    r = C.crop_exclude([(_ev(), None)], dry_run=True)
    assert r.added == 0 and r.held_unknown == 1

"""跑完读回人裁绑定（12-10，KX #23479：479 条人裁全 unanchored、0 格放行）。"""
import json

from guji_manager.jobs import human_bind as HB


def _write(tmp_path, chars, nev=3):
    ev = tmp_path / "feedback" / "events"
    ev.mkdir(parents=True)
    with open(ev / "b.jsonl", "w", encoding="utf-8") as f:
        for i in range(nev):
            f.write(json.dumps({"payload": {"level": "human"}, "target": {"book": "03"}}) + "\n")
        f.write(json.dumps({"payload": {"level": "machine"}, "target": {"book": "03"}}) + "\n")
    d = tmp_path / "products" / "03" / "char_decide"
    d.mkdir(parents=True)
    (d / "p0001.json").write_text(json.dumps({"char_decide": {"columns": [{"chars": chars}]}}), encoding="utf-8")
    return tmp_path / "products" / "03", ev


def test_all_unbound_warns(tmp_path):
    chars = [{"evidence": {"human_unbound": {"status": "unanchored", "event": f"e{i}"}}} for i in range(3)]
    pb, ev = _write(tmp_path, chars)
    st = HB.stats(pb, ev, "03")
    assert st == {"events": 3, "human": 0, "ai_pin": 0, "human_unsplit": 0, "ai_pin_split": False, "unbound": {"unanchored": 3}, "unbound_events": 3}
    assert HB.message(st)[1] is True


def test_bound_ok_and_no_events_none(tmp_path):
    pb, ev = _write(tmp_path, [{"provenance": "human"}] * 3)
    st = HB.stats(pb, ev, "03", ai_pins=frozenset())
    assert st["human"] == 3 and HB.message(st)[1] is False
    st = HB.stats(pb, ev, "03")                              # 没给 AI 钉名单：标 human 的不当人裁计，单列、写明分不出
    assert st["human"] == 0 and st["human_unsplit"] == 3 and "分不出 AI 钉" in HB.message(st)[0] and HB.message(st)[1] is False
    assert HB.stats(pb, tmp_path / "nonexistent", "03") is None

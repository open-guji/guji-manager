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
    assert st == {"events": 3, "human": 0, "ai_pin": 0, "human_unsplit": 0, "human_unverified": 0, "ai_pin_split": False, "unbound": {"unanchored": 3}, "unbound_events": 3, "unbound_lost": 0}
    assert HB.message(st)[1] is True


def test_bound_ok_and_no_events_none(tmp_path):
    pb, ev = _write(tmp_path, [{"provenance": "human"}] * 3)
    st = HB.stats(pb, ev, "03", ai_pins=frozenset())
    assert st["human"] == 3 and HB.message(st)[1] is False
    st = HB.stats(pb, ev, "03")                              # 没给 AI 钉名单：标 human 的不当人裁计，单列、写明分不出
    assert st["human"] == 0 and st["human_unsplit"] == 3 and "分不出 AI 钉" in HB.message(st)[0] and HB.message(st)[1] is False
    assert HB.stats(pb, tmp_path / "nonexistent", "03") is None


def test_gate_dropped_counts_human_without_source_rev(tmp_path):
    """12-22 康熙 03 #30778：册 yaml 写了 source_rev，网站票锚只有 u → 被页表修订闸丢，要报出来。"""
    (tmp_path / "books").mkdir()
    (tmp_path / "books" / "03.yaml").write_text("id: '03'\nsource_rev: 1\n", encoding="utf-8")
    ev = tmp_path / "feedback" / "events"
    ev.mkdir(parents=True)
    rows = [
        {"kind": "confirm", "payload": {"level": "human"}, "target": {"book": "03", "page": 5, "anchor": {"u": 7}}},
        {"kind": "confirm", "payload": {"level": "human"}, "target": {"book": "03", "page": 6, "anchor": {"u": 8}}},
        {"kind": "confirm", "payload": {"level": "human"}, "target": {"book": "03", "page": 7, "anchor": {"source_rev": 1, "u": 9}}},
        {"kind": "confirm", "payload": {"level": "ai"}, "target": {"book": "03", "page": 8}},
    ]
    (ev / "b.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    g = HB.gate_dropped(ev, "03")
    assert g == {"human": 2, "all": 3, "derived": 0, "web": 0, "no_rev": 2, "with_u": 2, "non_char": 0, "blank": 0, "present": 0, "page_shift": None}
    assert "需核对" in HB.gate_message(g)
    (tmp_path / "books" / "03.yaml").write_text("id: '03'\n", encoding="utf-8")     # 没写 source_rev：闸不设判据
    assert HB.gate_dropped(ev, "03") is None


def test_revgate_dropped_by_cv_capability(tmp_path):
    """#30938（cv 带丢弃清单、没文件＝0；原件里没补锚的 7 条不能再数）与 #30778（旧 cv 无清单，185 条要数出来）。"""
    import json
    ev = tmp_path / "events"
    ev.mkdir()
    step = tmp_path / "char_decide"
    step.mkdir()
    probe = lambda f, s: HB.mode_from_probe(json.dumps({"file": f, "stamped": s}))   # noqa: E731
    assert probe(True, True) == "file" and probe(False, True) == "stamped" and probe(False, False) == "plain"
    assert HB.mode_from_probe("坏输出") is None and HB.mode_from_probe(json.dumps({"file": None, "stamped": False})) is None
    # #30938：file 版，没文件 → 0（不去数原件）
    assert HB.revgate_dropped("file", step, ev, "03") is None
    (step / "_revgate_dropped.json").write_text(json.dumps({"book": "03", "n": 2, "event_ids": ["a", "b"]}), encoding="utf-8")
    g = HB.revgate_dropped("file", step, ev, "03")
    assert g["human"] == 2 and "需核对" in HB.gate_message(g)
    # 有补锚没清单：数不准，不报
    assert HB.revgate_dropped("stamped", step, ev, "03") is None
    # #30778：旧版走原来的数法（调 gate_dropped）
    called = []
    orig = HB.gate_dropped
    HB.gate_dropped = lambda e, b: called.append(b) or {"human": 185, "all": 185, "no_rev": 185, "with_u": 185}
    try:
        assert HB.revgate_dropped("plain", step, ev, "03")["human"] == 185
        assert HB.revgate_dropped(None, step, ev, "03")["human"] == 185
    finally:
        HB.gate_dropped = orig
    assert called == ["03", "03"]


def test_gate_dropped_skips_derived_rows(tmp_path):
    """12-23 殿本：被闸丢 5,095 条里 4,743 条有同字衍生行（id 带 ~u）或同 u 同字人裁已过闸，不能报成丢；康熙式无衍生行的才是真悬空。"""
    (tmp_path / "books").mkdir()
    (tmp_path / "books" / "03.yaml").write_text("id: '03'\nsource_rev: 5\n", encoding="utf-8")
    ev = tmp_path / "feedback" / "events"
    ev.mkdir(parents=True)

    def r(i, key, shape, u=None, rev=None, level="human"):
        an = {k: v for k, v in (("u", u), ("source_rev", rev)) if v is not None}
        return {"id": i, "kind": "confirm", "payload": {"level": level, "shape": shape},
                "target": {"book": "03", "key": key, "page": 5, "anchor": an}}
    rows = [
        r("evt_a", "03:5:1:1", "日", rev=3),                       # 丢；有 ~u 衍生行同字过闸 → 兜底
        r("evt_a~u", "03:5:1:1", "日", u=7, rev=5),
        r("evt_b", "03:5:1:2", "月", u=9, rev=3),                  # 丢；同 u 同字另一条过闸 → 兜底
        r("evt_c", "03:5:1:2", "月", u=9, rev=5),
        r("evt_H-web-d", "03:5:1:3", "星", u=11),                  # 丢；无任何兜底 → 真悬空（网站票）
        r("evt_e", "03:5:1:4", "雲", u=12, rev=3),                 # 丢；同 u 但字不同的过闸行不算兜底 → 真悬空
        r("evt_f", "03:5:1:4", "雨", u=12, rev=5),
    ]
    (ev / "b.jsonl").write_text("\n".join(json.dumps(x) for x in rows) + "\n", encoding="utf-8")
    g = HB.gate_dropped(ev, "03")
    assert g["human"] == 2 and g["derived"] == 2 and g["web"] == 1 and g["all"] == 4
    assert "真悬空" in HB.gate_message(g) and "有同字衍生行兜底" in HB.gate_message(g)
    # 全有兜底 → 不报
    (ev / "b.jsonl").write_text("\n".join(json.dumps(x) for x in rows[:4]) + "\n", encoding="utf-8")
    assert HB.gate_dropped(ev, "03") is None


def _write_pages(tmp_path, event_pages, chars_by_page):
    ev = tmp_path / "feedback" / "events"
    ev.mkdir(parents=True)
    with open(ev / "b.jsonl", "w", encoding="utf-8") as f:
        for pg in event_pages:
            f.write(json.dumps({"payload": {"level": "human"}, "target": {"book": "03", "key": f"03:{pg}:1:1"}}) + "\n")
    d = tmp_path / "products" / "03" / "char_decide"
    d.mkdir(parents=True)
    for pg, chars in chars_by_page.items():
        (d / f"p{pg:04d}.json").write_text(json.dumps({"char_decide": {"columns": [{"chars": chars}]}}), encoding="utf-8")
    return tmp_path / "products" / "03", ev


def test_partial_run_counts_only_this_jobs_pages(tmp_path):
    """#31237／#31238：只跑第 25 页，人裁在别的页：不报警（stats 为 None）；本单页上有人裁却没放行：仍报警；整册单照旧。"""
    unb = [{"evidence": {"human_unbound": {"status": "unanchored", "event": "e1"}}}]
    pb, ev = _write_pages(tmp_path, [7, 8], {25: [{}], 7: unb})
    assert HB.stats(pb, ev, "03", pages={25}) is None
    st = HB.stats(pb, ev, "03")                                  # 整册：事件 2 条，一格都没放行
    assert st["events"] == 2 and HB.message(st)[1] is True
    pb2, ev2 = _write_pages(tmp_path / "x", [25, 8], {25: unb})
    st = HB.stats(pb2, ev2, "03", pages={25})                    # 本单页上有人裁却没放行
    assert st["events"] == 1 and HB.message(st)[1] is True and "一格都没放行" in HB.message(st)[0]


def test_decision_page_of_row():
    from guji_manager.jobs.submit_light import _decision_page
    assert _decision_page({"cell_key": "03:25:1:2"}) == 25 and _decision_page({"cell_key": "x"}) is None


def test_unbound_warning_parse():
    from guji_manager.jobs import human_bind as HB
    out = "x\nhuman_chars(118)：60 条定字事件里 60 条没绑上现格（超过一半）——多半是本机缺这册的切分产物\n"
    assert HB.unbound_warning(out) == ("118", 60, 60)
    assert HB.unbound_warning("没有警告") is None and HB.unbound_warning("") is None


def test_revgate_dropped_file_mode_subtracts_derived_and_non_char(tmp_path):
    """#31311 殿本 02：清单 7,522 条，真悬空是定字类、无同字衍生行的人裁（374），切分判定／AI／有衍生行的只作附注。"""
    import json
    ev = tmp_path / "events"
    ev.mkdir()
    step = tmp_path / "char_decide"
    step.mkdir()
    H = lambda i, shape, **t: {"id": i, "kind": "confirm", "payload": {"level": "human", "shape": shape}, "target": {"book": "02", "key": "02:1:1:1", "anchor": {"u": 5}, **t}}  # noqa: E731
    rows = [H("e1", "字"), {"id": "e2", "kind": "cutline", "payload": {"level": "human"}, "target": {"book": "02", "step": "row_segment"}},
            {"id": "e3", "kind": "confirm", "payload": {"level": "ai", "shape": "乙"}, "target": {"book": "02", "key": "02:2:2:2"}},
            H("e4", "同", key="02:3:3:3"), {"id": "e4~u5", "kind": "confirm", "payload": {"level": "human", "shape": "同"}, "target": {"book": "02", "key": "02:3:3:3", "anchor": {"u": 5, "source_rev": 5}}}]
    (ev / "b.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    (step / "_revgate_dropped.json").write_text(json.dumps({"n": 4, "event_ids": ["e1", "e2", "e3", "e4"]}), encoding="utf-8")
    g = HB.revgate_dropped("file", step, ev, "02")
    assert g["human"] == 1 and g["raw"] == 4 and g["derived"] == 1 and g["non_char"] == 1
    assert "闸共丢 4 条原始事件" in HB.gate_message(g)


def test_summarize_dropped_excludes_blank_nonchar_and_present(tmp_path):
    """#31311 殿本 02：切坏标记（shape 空）、不是字／跳过标记、现行书文已同字（按数据推页差）都不算没生效。"""
    import json
    cur = {"02:10:1:1": "甲", "02:11:1:2": "乙", "02:12:1:3": "丙"}      # 旧键页号减 2 对上
    mk = lambda i, key, shape, **pl: {"id": i, "kind": "confirm", "payload": {"level": "human", **({"shape": shape} if shape is not None else {}), **pl},  # noqa: E731
                                      "target": {"book": "02", "key": key}}
    dropped = [mk("a", "02:12:1:1", "甲"), mk("b", "02:13:1:2", "乙"), mk("c", "02:14:1:3", "x"),     # c：现行是丙，不同字＝真悬空
               mk("d", "02:20:1:1", ""), mk("e", "02:21:1:1", None, v="not_a_char")]
    g = HB._summarize_dropped([], dropped, cur)
    assert g["human"] == 1 and g["present"] == 2 and g["blank"] == 1 and g["non_char"] == 1 and g["page_shift"] == 2
    assert HB._summarize_dropped([], dropped[3:], cur) is None
    # 产物目录读口
    d = tmp_path / "char_decide"
    d.mkdir()
    (d / "p0010.json").write_text(json.dumps({"columns": [{"chars": [{"id": "02:10:1:1", "char": "甲"}]}]}), encoding="utf-8")
    assert HB.current_chars(d) == {"02:10:1:1": "甲"}


def test_present_offset_zero_when_no_shift_and_none_when_unsure():
    """康熙 03 回放（12-23）：没有页差的书推出 0；页差 3 推出 3；字对不上或没过半就不推、不扣。"""
    import random
    rnd = random.Random(7)
    cur = {f"03:{p}:{c}:1": chr(0x4E00 + rnd.randrange(3000)) for p in range(1, 40) for c in range(1, 6)}      # 不周期，免得页差撞上
    mk = lambda k, s: {"id": "x" + k, "payload": {"level": "human", "shape": s}, "target": {"book": "03", "key": k}}  # noqa: E731
    keys = sorted(cur)[:100]
    good = [mk(k, cur[k]) for k in keys]
    assert HB._present_offset(good, cur) == 0
    assert HB._present_offset([mk(HB._shift_key(k, -3), cur[k]) for k in keys], cur) == 3
    bad = [mk(k, "不" + cur[k]) for k in keys]
    assert HB._present_offset(bad, cur) is None
    g = HB._summarize_dropped([], good[:30] + bad[:70], cur)
    assert g["present"] == 0 and g["human"] == 100          # 只有三成同字：不推页差，全按真悬空报


def test_unbound_lost_counts_only_human_with_char_gone(tmp_path):
    """按文字对位：字挪到邻格不算丢；AI 事件不算。"""
    def hu(ev, ch):
        return {"char": "甲", "evidence": {"human_unbound": {"status": "unanchored", "event": ev, "char": ch}}}
    chars = [hu("h1", "乙"), {"char": "乙"}, {"char": "丙"}, {"char": "丙"}, {"char": "丙"}, hu("h2", "丁"), hu("a1", "戊")]
    pb, ev = _write(tmp_path, chars)
    with open(ev / "b.jsonl", "a", encoding="utf-8") as f:
        for eid, level in (("h1", "human"), ("h2", "human"), ("a1", "ai")):
            f.write(json.dumps({"id": eid, "payload": {"level": level}, "target": {"book": "03"}}) + "\n")
    st = HB.stats(pb, ev, "03")
    assert st["unbound_events"] == 3 and st["unbound_lost"] == 1

"""bench 副本改钉（`--arg corpus_global=N`，CV0 12-02）：只改缓存副本、记备份、跑完原样放回。"""
import json

from guji_manager import _cv
from guji_manager.bench import resources as R


def _fake(monkeypatch, tmp_path):
    pins = tmp_path / "data" / "config" / "corpus-pack" / "pins"
    ymls = tmp_path / "data" / "config" / "volumes"
    ymls.mkdir(parents=True)

    def pins_path(ws, v):
        return pins / f"{v}.json"

    def load_pins(ws, v):
        p = pins_path(ws, v)
        return json.loads(p.read_text(encoding="utf-8"))["rows"] if p.exists() else []

    keep = object()

    def append_pin(ws, v, from_n=None, global_ver=keep, book_ver=keep, note=""):
        rows = load_pins(ws, v) or [{"n": from_n, "global": 35, "book": from_n, "vol": None}]
        row = {"n": max(r["n"] for r in rows) + 1,
               "global": rows[-1]["global"] if global_ver is keep else global_ver,
               "book": rows[-1]["book"] if book_ver is keep else book_ver, "vol": None, "note": note}
        pins.mkdir(parents=True, exist_ok=True)
        pins_path(ws, v).write_text(json.dumps({"rows": rows + [row]}), encoding="utf-8")
        return row

    monkeypatch.setattr(_cv, "corpus_pins_path", pins_path, raising=False)
    monkeypatch.setattr(_cv, "load_pins", load_pins, raising=False)
    monkeypatch.setattr(_cv, "append_pin", append_pin, raising=False)
    monkeypatch.setattr(_cv, "book_yaml_path", lambda v: ymls / f"{v}.yaml", raising=False)
    return pins, ymls


def test_copy_pin_and_restore(monkeypatch, tmp_path):
    pins, ymls = _fake(monkeypatch, tmp_path)
    y = ymls / "1.yaml"
    y.write_text("cv_version: 0.9.11\ncorpus: 1\n", encoding="utf-8")
    cache = tmp_path / "cache"
    got = R.copy_pin(tmp_path, tmp_path, cache, "bk", ["1"], 37, {"1": {"corpus": [1, "册 yaml"]}})
    assert got == {"1": {"from": 1, "to": 2, "global": 37, "book": 1}}
    assert "corpus: 2" in y.read_text(encoding="utf-8")
    assert (pins / "1.json").exists()
    assert (cache / R.COPY_PIN_DIR / "bk.json").exists()
    back = R.copy_pin_restore(cache, "bk")
    assert len(back) == 2
    assert y.read_text(encoding="utf-8") == "cv_version: 0.9.11\ncorpus: 1\n"
    assert not (pins / "1.json").exists()                  # 原来没有钉子账：放回＝删掉
    assert not (cache / R.COPY_PIN_DIR / "bk.json").exists()
    assert R.copy_pin_restore(cache, "bk") == []


def test_copy_pin_adds_line_when_corpus_from_base_layer(monkeypatch, tmp_path):
    pins, ymls = _fake(monkeypatch, tmp_path)
    y = ymls / "004.yaml"
    y.write_text("cv_version: 0.7.104", encoding="utf-8")   # corpus 写在基础配置里，册 yaml 没这行
    cache = tmp_path / "cache"
    R.copy_pin(tmp_path, tmp_path, cache, "bk", ["004"], 37, {"004": {"corpus": [82, "基础配置"]}})
    assert y.read_text(encoding="utf-8") == "cv_version: 0.7.104\ncorpus: 83\n"
    R.copy_pin_restore(cache, "bk")
    assert y.read_text(encoding="utf-8") == "cv_version: 0.7.104"


def test_copy_pin_no_corpus_pin_raises_and_leaves_nothing(monkeypatch, tmp_path):
    _fake(monkeypatch, tmp_path)
    cache = tmp_path / "cache"
    try:
        R.copy_pin(tmp_path, tmp_path, cache, "bk", ["1"], 37, {"1": {"corpus": [None, ""]}})
    except R.Missing as e:
        assert "没钉 corpus" in str(e)
    else:
        raise AssertionError("应报缺资源")
    assert not (cache / R.COPY_PIN_DIR / "bk.json").exists()


def test_copy_pin_book_layer(monkeypatch, tmp_path):
    """`--arg corpus_book=N`（Book 12-05）：副本里连书层一起换；可与底库同给，也可单给。"""
    pins, ymls = _fake(monkeypatch, tmp_path)
    y = ymls / "004.yaml"
    y.write_text("corpus: 82\n", encoding="utf-8")
    cache = tmp_path / "cache"
    got = R.copy_pin(tmp_path, tmp_path, cache, "bk", ["004"], 37, {"004": {"corpus": [82, "册 yaml"]}}, book_ver=97)
    assert got == {"004": {"from": 82, "to": 83, "global": 37, "book": 97}}
    row = json.loads((pins / "004.json").read_text(encoding="utf-8"))["rows"][-1]
    assert (row["global"], row["book"]) == (37, 97) and "b37＋v97" in row["note"]
    R.copy_pin_restore(cache, "bk")
    assert y.read_text(encoding="utf-8") == "corpus: 82\n"
    got = R.copy_pin(tmp_path, tmp_path, cache, "bk", ["004"], None, {"004": {"corpus": [82, "册 yaml"]}}, book_ver=97)
    row = json.loads((pins / "004.json").read_text(encoding="utf-8"))["rows"][-1]
    assert (row["global"], row["book"]) == (35, 97) and got["004"]["book"] == 97
    R.copy_pin_restore(cache, "bk")


def test_copy_pin_restore_skips_when_copy_cleaned(monkeypatch, tmp_path):
    """副本被清（目录没了）后放回备份不崩、备份删掉，不让执行机卡死（12-07 w2-4/w2-11/w2-7 的 bench 单没写出 result.json）。"""
    pins, ymls = _fake(monkeypatch, tmp_path)
    y = ymls / "1.yaml"
    y.write_text("cv_version: 0.9.11\ncorpus: 1\n", encoding="utf-8")
    cache = tmp_path / "cache"
    R.copy_pin(tmp_path, tmp_path, cache, "bk", ["1"], 37, {"1": {"corpus": [1, "册 yaml"]}})
    import shutil
    shutil.rmtree(ymls)
    shutil.rmtree(pins)
    R.copy_pin_restore(cache, "bk")                         # 不抛
    assert not (cache / R.COPY_PIN_DIR / "bk.json").exists()


def _fake_corpus(monkeypatch, tmp_path, pinned_bad, bases):
    """pinned_bad：钉子清单对出的不符条目；bases：{底库号: 对出的不符条目}。"""
    import open_guji_cv.core.corpus_pin as CP
    for b in bases:
        p = tmp_path / "base" / f"b{b}" / "manifest.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"items": [{"base": b}]}), encoding="utf-8")
    monkeypatch.setattr(CP, "load_manifest", lambda ws, n, v: {"items": [{"pin": n}]})
    monkeypatch.setattr(CP, "base_versions", lambda ws: sorted(bases))
    monkeypatch.setattr(CP, "base_manifest_path", lambda ws, b: tmp_path / "base" / f"b{b}" / "manifest.json")

    def check(ws, man):
        it = (man["items"] or [{}])[0]
        bad = pinned_bad if "pin" in it else bases[it["base"]]
        return {"changed": list(bad), "missing": [], "extra": []}
    monkeypatch.setattr(CP, "check_files", check)


def test_auto_corpus_global_picks_newest_matching_base(monkeypatch, tmp_path):
    """v0.11.0 护栏：书钉的底库里 pairkind 是旧版，自动挑与本机 cv 相符的最新底库（CV0 12-14）。"""
    _fake_corpus(monkeypatch, tmp_path, ["repo:config/dicts/variants.pairkind.tsv"],
                 {38: ["repo:x"], 40: [], 41: ["repo:y"]})
    b, why = R.auto_corpus_global(tmp_path, tmp_path, ["1"], {"1": {"corpus": [3, "册 yaml"]}})
    assert b == 40 and "b40" in why


def test_auto_corpus_global_leaves_clean_unpinned_and_ws_drift(monkeypatch, tmp_path):
    _fake_corpus(monkeypatch, tmp_path, [], {40: []})
    assert R.auto_corpus_global(tmp_path, tmp_path, ["1"], {"1": {"corpus": [3, ""]}})[0] is None
    assert R.auto_corpus_global(tmp_path, tmp_path, ["1"], {"1": {"corpus": [None, ""]}})[0] is None
    _fake_corpus(monkeypatch, tmp_path, ["ws:corpus/a.txt", "repo:b"], {40: []})
    b, why = R.auto_corpus_global(tmp_path, tmp_path, ["1"], {"1": {"corpus": [3, ""]}})
    assert b is None and "corpus_book" in why


def test_copy_pin_reuses_last_row_with_same_layers(monkeypatch, tmp_path):
    """账末行已是要改钉的三层（中心库登过的试验号，史記 03/42 总号 16＝b51＋v9，册 yaml 仍钉 15）：
    改指末行，不追加（追加会被 append_pin 以「不空升」拒，#32660 报缺资源 corpus）。"""
    pins, ymls = _fake(monkeypatch, tmp_path)
    pins.mkdir(parents=True)
    rows = [{"n": 15, "global": 38, "book": 9, "vol": None}, {"n": 16, "global": 51, "book": 9, "vol": None}]
    (pins / "42.json").write_text(json.dumps({"rows": rows}), encoding="utf-8")
    y = ymls / "42.yaml"
    y.write_text("corpus: 15\n", encoding="utf-8")
    cache = tmp_path / "cache"

    def refuse(*a, **k):
        raise ValueError("三层版本与最新总号 16 相同，不空升")

    monkeypatch.setattr(_cv, "append_pin", refuse, raising=False)
    got = R.copy_pin(tmp_path, tmp_path, cache, "bk", ["42"], 51, {"42": {"corpus": [15, "册 yaml"]}})
    assert got == {"42": {"from": 15, "to": 16, "global": 51, "book": 9, "reused": True}}
    assert y.read_text(encoding="utf-8") == "corpus: 16\n"
    assert len(json.loads((pins / "42.json").read_text(encoding="utf-8"))["rows"]) == 2   # 没追加
    R.copy_pin_restore(cache, "bk")
    assert y.read_text(encoding="utf-8") == "corpus: 15\n"


def test_copy_pin_last_row_other_layers_still_appends(monkeypatch, tmp_path):
    """末行三层不是要的（底库不同）：照旧追加新行。"""
    pins, ymls = _fake(monkeypatch, tmp_path)
    pins.mkdir(parents=True)
    rows = [{"n": 15, "global": 38, "book": 9, "vol": None}, {"n": 16, "global": 51, "book": 9, "vol": None}]
    (pins / "42.json").write_text(json.dumps({"rows": rows}), encoding="utf-8")
    (ymls / "42.yaml").write_text("corpus: 15\n", encoding="utf-8")
    got = R.copy_pin(tmp_path, tmp_path, tmp_path / "cache", "bk", ["42"], 52, {"42": {"corpus": [15, "册 yaml"]}})
    assert got["42"]["to"] == 17 and got["42"]["global"] == 52 and "reused" not in got["42"]

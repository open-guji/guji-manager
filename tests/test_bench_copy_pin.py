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

    def append_pin(ws, v, from_n=None, global_ver=None, note=""):
        rows = load_pins(ws, v) or [{"n": from_n, "global": 35, "book": from_n, "vol": None}]
        row = {"n": max(r["n"] for r in rows) + 1, "global": global_ver, "book": rows[-1]["book"], "vol": None, "note": note}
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
    assert got == {"1": {"from": 1, "to": 2, "global": 37}}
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

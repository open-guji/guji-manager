"""书层字对配置（seed_admit.pure_meaning_pairs／ref_carved_pairs）是放行闸的单一真源（GM3 12-11，MJ 反馈）。"""
from pathlib import Path

from guji_manager import book_pairs as BP
from guji_manager import book_pairs_check as BPC
from guji_manager import collect as C


def _ws(tmp_path: Path, defaults: str, vol: str = "") -> Path:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "book_defaults.yaml").write_text(defaults, encoding="utf-8")
    if vol:
        (tmp_path / "books").mkdir()
        (tmp_path / "books" / "03.yaml").write_text(vol, encoding="utf-8")
    return tmp_path


DEF = 'seed_admit:\n  pure_meaning_pairs: ["千干"]\n  ref_carved_pairs: "𮮲鼻>𮮲,補𥙷>補"\n'


def test_parse():
    assert BP.parse_pure(["千干", "己已巳"]) == [("千", "干"), ("己", "已"), ("己", "巳"), ("已", "巳")]
    assert BP.parse_pure("千干,日曰") == [("千", "干"), ("日", "曰")]
    assert BP.parse_carved("𮮲鼻>𮮲,補𥙷>補") == [("𮮲鼻", "𮮲"), ("補𥙷", "補")]


def test_gate_reads_book_layer(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_BOOK_CONFIG_DIR", str(_ws(tmp_path, DEF)))
    monkeypatch.delenv("GUJI_CARVE_PAIRS", raising=False)
    monkeypatch.delenv("GUJI_CONTEXT_PAIRS", raising=False)
    pairs, carve = C.context_pairs(), C.carve_pairs_env()
    assert "干" in pairs["千"] and "鼻" in carve["𮮲"] and "𥙷" in carve["補"]
    # 千干 是纯文意对：不再按形近 G 档要看图
    assert C.release_tier("千", "干", "", pairs) == "A"
    # 刻形守卫默认开：机器字＝刻形 𮮲，AI 按文意写 鼻 → 拦
    ok = {"conf": "high", "ab": ["鼻", "鼻"], "conf_ab": ["high", "high"]}
    why = C.release_gate("鼻", "𮮲", "", ok, pairs, None, None, {})
    assert why and "刻形" in why


def test_vol_layer_and_carve_union(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_BOOK_CONFIG_DIR", str(_ws(tmp_path, DEF, 'seed_admit:\n  pure_meaning_pairs: ["未末"]\n  ref_carved_pairs: "匈𦙄>匈"\n')))
    assert "末" not in BP.load().pure.get("未", set())            # 不给册号：只认 book_defaults
    assert "末" in BP.load(vol="3").pure["未"] and "末" in BP.load(vol="03").pure["未"]
    assert "𦙄" in BP.load().carve["匈"]                           # 刻形取各册并集


def test_check_consistent_and_errors(tmp_path):
    ws = _ws(tmp_path, DEF)
    errs, _ = BPC.check(ws)
    assert errs == []
    bad = _ws(tmp_path / "b", 'seed_admit:\n  ref_carved_pairs: "甲乙>丙"\n') if (tmp_path / "b").mkdir() is None else None
    errs, _ = BPC.check(bad)
    assert any("刻形字不在对里" in e for e in errs)


def test_in_name_whitelist():
    assert BP.in_name_ok("千", "", "金方", ["千金"]) is True
    assert BP.in_name_ok("千", "安叔", "", ["千金"]) is False
    assert BP.in_name_ok("金", "千", "方", ["千金"]) is True


def test_reads_params_char_decide(tmp_path, monkeypatch):
    """书层写在 params.char_decide（seed_admit 改名后的段名，史記 12-11）也要读到。"""
    from guji_manager import book_pairs as BP
    d = _ws(tmp_path, 'params:\n  char_decide:\n    ref_carved_pairs: "圖圗,冀兾"\n')
    BP._CACHE.clear()
    bp = BP.load(d)
    assert "圗" in bp.carve.get("圖", set()) and "兾" in bp.carve.get("冀", set())


def test_carve_pairs_env_unions_tsv_when_book_given(tmp_path, monkeypatch):
    """GM2 12-22：给了书名时书层配置与 tools/dianjiao/carve_pairs/<书名>.tsv 取并集（此前书层一读到 TSV 就被忽略）；不给书名不读 TSV。"""
    monkeypatch.setenv("GUJI_BOOK_CONFIG_DIR", str(_ws(tmp_path, DEF)))
    monkeypatch.delenv("GUJI_CARVE_PAIRS", raising=False)
    m = C.carve_pairs_env(book="全唐文")
    assert "鼻" in m["𮮲"] and "剌" in m["刺"]            # 书层＋TSV
    assert "刺" not in C.carve_pairs_env()               # 不给书名：只书层



def test_gate_callers_pass_book_to_carve_pairs_env(monkeypatch):
    """GM2 12-22：admit_gate／gate_check 要把书传给 carve_pairs_env，否则书名 TSV 在放行闸里读不到。"""
    seen = []
    monkeypatch.setattr(C, "carve_pairs_env", lambda book=None, vol=None: seen.append(book) or {})
    C.admit_gate("刺", "剌", "", None, book="995ejelvk0")
    assert seen == ["995ejelvk0"]
    from guji_manager.ops import glyph_audit_ai as G
    G.gate_check("刺", "剌", "", None, "995ejelvk0")
    assert seen[-1] == "995ejelvk0"

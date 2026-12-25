"""册号口径表测（`guji_manager/volkey.py`）：几份旧 `vol_key`／`norm_vol` 迁过来后逐值不变；
`pending_stats.vol_key` 以前 `int()` 遇 `vol01` 会崩。"""
from __future__ import annotations

import pytest

from guji_manager import cli_parity, pending_stats, progress_sync, volkey
from guji_manager.datastore import sources

#           输入      number_key  label_key  r2_key
TABLE = [
    ("1",      "1",      "1",      "01"),
    ("01",     "1",      "1",      "01"),
    ("001",    "1",      "1",      "001"),
    ("vol01",  "vol01",  "1",      "01"),
    ("vol1",   "vol1",   "1",      "01"),
    ("12",     "12",     "12",     "12"),
    ("0",      "0",      "0",      "00"),
    ("abc",    "abc",    "abc",    ValueError),
    ("",       "",       "",       ValueError),
]


@pytest.mark.parametrize(("v", "num", "label", "r2"), TABLE)
def test_key_table(v, num, label, r2):
    assert volkey.number_key(v) == num
    assert progress_sync.vol_key(v) == num
    assert volkey.label_key(v) == label
    assert cli_parity.vol_key(v) == label
    assert pending_stats.vol_key(v) == label          # 以前 vol01／vol1／abc／空串都抛 ValueError
    if r2 is ValueError:
        with pytest.raises(ValueError):
            volkey.r2_key(v)
    else:
        assert volkey.r2_key(v) == r2 == sources.norm_vol(v)


def test_pending_stats_int_input():
    assert pending_stats.vol_key(7) == "7"


def test_r2_width():
    assert volkey.r2_key("vol3", 3) == "003"
    assert volkey.r2_key("248", 3) == "248"
    assert volkey.r2_key("3", 1) == "03"          # 至少两位


@pytest.mark.parametrize("a", ["1", "01", "001", "vol01", "vol1", "abc", "x2"])
@pytest.mark.parametrize("b", ["1", "01", "001", "vol01", "vol1", "abc", "x2"])
def test_number_key_matches_cv_same_number(a, b):
    """严格比较键与 cv `same_number` 一致：键相等 ⇔ 字面相同或 same_number。"""
    assert (volkey.number_key(a) == volkey.number_key(b)) == volkey.same_volume(a, b)


def test_resolve_and_display():
    books = {"01": ["vol01"], "02": []}
    assert volkey.resolve("vol01", books) == ("01", "alias")
    assert volkey.resolve("1", books) == ("01", "number")
    assert volkey.resolve("9", books) == (None, "")
    assert volkey.display("vol01", books) == "01"
    assert volkey.display("9", books) == "9"
    assert volkey.display("001") == "001"


# ---- P0-F（WYG 12-21）：册号入口统一补零 ----
@pytest.mark.parametrize(("spec", "want"), [
    ("8", ["08"]), ("08", ["08"]), ("vol8", ["08"]), ("1-3", ["01", "02", "03"]), ("01-03", ["01", "02", "03"]),
    ("8,10-11,3", ["03", "08", "10", "11"]), ("8，08、9 9", ["08", "09"]), ("25", ["25"]), ("32,1", ["01", "32"]),
])
def test_parse_vol_spec(spec, want):
    assert volkey.parse_vol_spec(spec) == want


def test_parse_vol_spec_width3_and_errors():
    assert volkey.parse_vol_spec("1,248", 3) == ["001", "248"]
    with pytest.raises(ValueError):
        volkey.parse_vol_spec("abc")
    with pytest.raises(ValueError):
        volkey.parse_vol_spec("5-2")


def test_only_arg_pads_and_merges_books():
    assert volkey.only_arg("988g25ri0x", "8,25") == "988g25ri0x/08,988g25ri0x/25"
    assert volkey.only_arg("988g44mdch", [14, 5]) == "988g44mdch/05,988g44mdch/14"
    assert volkey.only_arg("x", "") == ""
    assert volkey.only_arg("", {"988g25ri0x": "2", "988g89tszv": "32"}) == "988g25ri0x/02,988g89tszv/32"


def test_pending_stats_parse_vols_accepts_padded_and_prefixed():
    assert pending_stats.parse_vols("20-22,vol08,03") == {3, 8, 20, 21, 22}
    assert pending_stats.parse_vols("") is None


def test_vol_key_command(capsys):
    from guji_manager import commands
    commands.run(["vol-key", "8,10", "--book-id", "988g25ri0x"])
    out = capsys.readouterr().out.split()
    assert out == ["08,10", "988g25ri0x/08,988g25ri0x/10"]

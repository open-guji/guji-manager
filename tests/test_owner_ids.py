"""本人名单（owner_ids）：读不到／坏／空都硬错；四处判定用同一份名单。"""
import json

import pytest

from guji_manager import owner_ids as O


def _fresh(monkeypatch, **env):
    for k in ("GUJI_OWNER_IDS", "GUJI_OWNER_IDS_FILE", "GUJI_OWNER_IDS_LEGACY_OK"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    O.reset()


def test_env_loaded(monkeypatch):
    _fresh(monkeypatch, GUJI_OWNER_IDS='{"member":["M0000001"],"anon":["AAAA0000AAAA0000"]}')
    assert O.member_codes() == {"M0000001"} and O.anon_ids() == {"aaaa0000aaaa0000"}
    assert "member:M0000001" in O.owner_bys() and "anon:aaaa0000aaaa0000" in O.owner_bys()
    assert O.owner_anon_map() == {"aaaa0000aaaa0000": "sheldon"}


def test_file_loaded(monkeypatch, tmp_path):
    p = tmp_path / "o.json"
    p.write_text(json.dumps({"member": ["M0000002"], "anon": []}))
    _fresh(monkeypatch, GUJI_OWNER_IDS_FILE=str(p))
    assert O.member_codes() == {"M0000002"}


@pytest.mark.parametrize("raw", ["{bad", "[]", '{"member":[],"anon":[]}', "{}"])
def test_bad_or_empty_is_hard_error(monkeypatch, raw):
    _fresh(monkeypatch, GUJI_OWNER_IDS=raw)
    with pytest.raises(O.OwnerIdsMissing):
        O.member_codes()


def test_missing_file_is_hard_error(monkeypatch, tmp_path):
    _fresh(monkeypatch, GUJI_OWNER_IDS_FILE=str(tmp_path / "nope.json"))
    with pytest.raises(O.OwnerIdsMissing):
        O.anon_ids()


def test_missing_without_legacy_is_hard_error(monkeypatch):
    _fresh(monkeypatch, GUJI_OWNER_IDS_LEGACY_OK="0")
    with pytest.raises(O.OwnerIdsMissing):
        O.owner_bys()


def test_legacy_fallback_warns(monkeypatch, capsys):
    _fresh(monkeypatch)
    assert O.member_codes() and O.anon_ids()
    assert "GUJI_OWNER_IDS 未设置" in capsys.readouterr().err


def test_four_sites_agree(monkeypatch):
    _fresh(monkeypatch, GUJI_OWNER_IDS='{"member":["M0000001"],"anon":["aaaa0000aaaa0000"]}')
    from guji_manager import land_web as L, voter as V
    from guji_manager.decision_ai_gap import is_real_human
    from guji_manager.ops.exclusion_reconcile import _anon_own
    assert V.is_owner_by("member:M0000001") and V.is_owner_by("anon:aaaa0000aaaa0000") and not V.is_owner_by("member:OTHER001")
    assert L.is_owner_vote({"voter": "aaaa0000aaaa0000"}) and L.is_owner_vote({"voter": "M0000001"})
    assert not L.is_owner_vote({"voter": "bbbb0000bbbb0000"})
    assert is_real_human({"submitted_by": "member:M0000001"}) and not is_real_human({"submitted_by": "member:OTHER001"})
    assert is_real_human({"submitted_by": "x", "extra": {"source": "意见来源 aaaa0000aaaa0000"}})
    assert "anon:aaaa0000aaaa0000" in _anon_own()


@pytest.mark.parametrize("raw", ["", "   "])
def test_empty_env_string_means_unset(monkeypatch, capsys, raw):
    """流水线里 secret 没设会传空串：当「没设」走内置并告警，不是空名单。"""
    _fresh(monkeypatch, GUJI_OWNER_IDS=raw)
    assert O.member_codes() and O.anon_ids()
    assert "GUJI_OWNER_IDS 未设置" in capsys.readouterr().err
    _fresh(monkeypatch, GUJI_OWNER_IDS=raw, GUJI_OWNER_IDS_LEGACY_OK="0")
    with pytest.raises(O.OwnerIdsMissing):
        O.owner_bys()


def test_legacy_fallback_is_flagged(monkeypatch):
    _fresh(monkeypatch)
    O.reset()
    assert O.legacy_used() is False
    O.member_codes()                      # 缺省退路：走旧名单
    assert O.legacy_used() is True
    O.reset()
    assert O.legacy_used() is False

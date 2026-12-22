"""cell_ref 的 cells_sha 核对（CV4 建议 12-22）：没入账的重放包不借同号主格的 u。真例：后汉书 05:222:7:18b。"""
import pytest

from guji_manager import cell_ref as C
from guji_manager import u_stamp as U
from guji_manager.uid.ledger import Ledger, UidMissing, make_line

MAIN = "aaaa1111+m1"
ALT = "bbbb2222+a1"       # 重放包备选切法，没入账


@pytest.fixture
def led(tmp_path, monkeypatch):
    p = tmp_path / "uid" / "hh.jsonl"
    p.parent.mkdir()
    l = Ledger("hh", p, [make_line("hh", 222, MAIN, {"hh:222:7:18b": 34302, "hh:222:7:1": 5}, src="t")])
    monkeypatch.setattr(C, "_ledger", lambda book, root=None: l)
    monkeypatch.setattr(U, "_ledger", lambda book: l)
    C._WARNED.clear()
    return l


def test_without_sha_borrows_and_warns_once(led, capsys):
    assert C.cell_ref("hh:222:7:18b") == 34302
    C.cell_ref("hh:222:7:18b")
    assert capsys.readouterr().err.count("没传 cells_sha") == 1


def test_sha_match(led):
    assert C.cell_ref("hh:222:7:18b", cells_sha=MAIN) == 34302


def test_sha_mismatch_refuses_same_number(led):
    with pytest.raises(UidMissing):
        C.cell_ref("hh:222:7:18b", cells_sha=ALT)


def test_cell_not_in_matching_row(led):
    with pytest.raises(UidMissing):
        C.cell_ref("hh:222:7:99", cells_sha=MAIN)


def test_historic_row_ok(led):
    led.lines.append(make_line("hh", 222, "cccc3333", {"hh:222:7:18b": 34302}, src="t"))
    assert C.cell_ref("hh:222:7:18b", cells_sha=MAIN) == 34302


def test_stamp_path_passes_sha(led):
    ref = U._cell_ref()
    assert U.u_of("hh:222:7:18b", ref, MAIN) == 34302
    with pytest.raises(UidMissing):
        U.u_of("hh:222:7:18b", ref, ALT)
    assert U.u_of("hh:222:7:18b", ref) == 34302          # 旧数据没 sha：照旧


def test_skip_env(led, monkeypatch):
    monkeypatch.setenv(C.SKIP_SHA_ENV, "1")
    assert U.u_of("hh:222:7:18b", U._cell_ref(), ALT) == 34302


def test_stamp_rulings_with_sha(led):
    from guji_manager._cv import RULING_KIND, EventTarget, make_event
    def ev(sha):
        p = {"group": "O", "prompt_ver": "x", "cell": "hh:222:7:18b", "char": "一", **({"cells_sha": sha} if sha else {})}
        return make_event("b", 1, RULING_KIND, EventTarget(step="s", unit="cell", key="hh:222:7:18b", book="hh"), p, actor="model")
    good, none_ = ev(MAIN), ev(None)
    assert U.stamp_rulings([good, none_]) == 2 and good.payload["u"] == 34302
    with pytest.raises(UidMissing):
        U.stamp_rulings([ev(ALT)])

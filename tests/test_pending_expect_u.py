"""重开待审防呆（GM4 12-23）：u 每册自编、跨册会撞号，--from-void 必须同时给册和 u，u 对不上就拒。"""
import pytest

from guji_manager.cli_pending import check_expect_u


@pytest.mark.parametrize("book", ["脉经 2 册", "全唐文 004 册"])   # 两种书的格号写法一样走同一检查
def test_ok(book):
    check_expect_u(["27:6:13"], {"27:6:13": 5527}, ["27:6:13=5527"], True)


def test_from_void_needs_expect_u():
    with pytest.raises(SystemExit, match="同时给册和 u"):
        check_expect_u(["27:6:13"], {"27:6:13": 5527}, [], True)


def test_u_mismatch_is_refused():          # 撞号：别册这格的 u 不是被撤裁定那格的 u
    with pytest.raises(SystemExit, match="不是你要的"):
        check_expect_u(["27:6:13"], {"27:6:13": 9999}, ["27:6:13=5527"], True)


def test_missing_ledger_is_refused():
    with pytest.raises(SystemExit, match="不是你要的"):
        check_expect_u(["27:6:13"], {}, ["27:6:13=5527"], True)


def test_bad_format_and_extra():
    with pytest.raises(SystemExit, match="格号=u"):
        check_expect_u(["27:6:13"], {}, ["5527"], False)
    with pytest.raises(SystemExit, match="不在本次格号"):
        check_expect_u(["27:6:13"], {"27:6:13": 1}, ["27:6:13=1", "1:1:1=2"], False)


def test_without_flags_unchanged():
    check_expect_u(["27:6:13"], {"27:6:13": 5527}, [], False)

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import vol_gate as g  # noqa: E402
import pytest  # noqa: E402


N = dt.datetime(2026, 12, 5, 3, 0, tzinfo=dt.timezone.utc)   # UTC 03:00＝洛杉矶 19:00


def test_unlocked_and_missing():
    assert g.locked("状态：已解锁", N) == ""
    assert "认不出" in g.locked("状态：占着呢", N)       # 12-23：写法认不出按已锁处理并报原文，不再默认当没锁
    assert "没有「状态：」" in g.locked("随便写的", N)
    assert g.locked("", N) == ""                        # 空文件才算没锁


def test_locked_variants():
    assert g.locked("状态：锁定", N)
    assert g.locked("状态：锁定，至 02:00", N)        # 洛杉矶读法下还没到（宁多跳过）
    assert g.locked("状态：锁定，至 18:00", N) == ""  # 两种读法都已过

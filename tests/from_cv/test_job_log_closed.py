"""日志在收尾关掉后，心跳线程再写日志不能抛（cc-B-31 12-10：I/O operation on closed file）。"""
import types

from guji_manager.jobs import runner as R


def test_w_after_close_is_noop(tmp_path):
    j = types.SimpleNamespace(log=(tmp_path / "run.log").open("a", encoding="utf-8"))
    R.Job._w(j, "第一行")
    j.log.close()
    R.Job._w(j, "关了之后的一行")           # 不抛
    assert (tmp_path / "run.log").read_text(encoding="utf-8") == "第一行\n"

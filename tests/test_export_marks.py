"""导出目录状态标记：失败标记 swap 拒用，没标记的旧导出只告警，成功标记放行（GM2 12-26，MJ 脉经 5）。"""
from guji_manager import land_text as T


def test_marks(tmp_path):
    d = tmp_path / "export"
    d.mkdir()
    assert T.export_mark_problem(d)[0] == "none"           # 旧导出：只告警
    T.mark_export(d, "failed", why="往返不同")
    k, why = T.export_mark_problem(d)
    assert k == "failed" and "失败" in why
    T.mark_export(d, "ok", products="p")
    assert T.export_mark_problem(d) is None
    (d / T.EXPORT_MARK).write_text("{坏", encoding="utf-8")
    assert T.export_mark_problem(d)[0] == "failed"

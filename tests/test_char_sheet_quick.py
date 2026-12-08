from types import SimpleNamespace as NS

from guji_manager.review_pages.char_review import quick_ok

A = NS(cov_min=0.90, cov_max=0.95, col_len=21, with_jiazhu=False)


def test_quick_ok_rules():
    assert quick_ok("3:12:4:5", "天", 0.92, A)
    assert not quick_ok("3:12:4:5a", "天", 0.92, A)       # 小注
    assert not quick_ok("3:12:4:1", "天", 0.92, A)        # 列首
    assert not quick_ok("3:12:4:21", "天", 0.92, A)       # 列尾
    assert not quick_ok("3:12:4:5", "日", 0.92, A)        # 难辨字
    assert not quick_ok("3:12:4:5", "天", 0.97, A)        # cov 越上限
    assert not quick_ok("3:12:4:5", "天", 0.80, A)
    off = NS(cov_min=0, cov_max=0, col_len=0, with_jiazhu=True)
    assert quick_ok("3:12:4:5a", "天", 0.99, off) and not quick_ok("3:12:4:1", "天", 0.99, off)

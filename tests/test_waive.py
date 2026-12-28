

def test_bad_reason():
    from guji_manager import waive as W
    for bad in ("", "测试", "同上", "放行一下", "test", "aaaa", "1234", "。。。。", "无   "):
        assert W.bad_reason(bad), bad
    assert W.bad_reason("殿本 20 册第 76 页换图，核过产物切分") == ""

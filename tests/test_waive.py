

def test_bad_reason():
    from guji_manager import waive as W
    for bad in ("", "测试", "同上", "放行一下", "test", "aaaa", "1234", "。。。。", "无   "):
        assert W.bad_reason(bad), bad
    assert W.bad_reason("殿本 20 册第 76 页换图，核过产物切分") == ""


def test_scrub_removes_tokens_member_codes_and_names():
    from guji_manager import waive as W
    s = W.scrub("用 GUJI_DATA_TOKEN=abcdef123456 与 Bearer abcdefghijkl123 ，会员 KPMPK8HK 匿名 010088dcf43c462b，sheldon 的票 ghp_" + "a" * 30)
    assert "abcdef123456" not in s and "abcdefghijkl123" not in s and "KPMPK8HK" not in s
    assert "010088dcf43c462b" not in s and "sheldon" not in s and "ghp_" not in s
    assert "[令牌]" in s and "[号]" in s and "用户" in s
    long = "x" * 30
    assert long not in W.scrub("参数 " + long)


def test_scrub_keeps_ticket_numbers():
    from guji_manager import waive as W
    for t in ("GUJI-1234", "cmsg_01Nn4MTLbD2GEMPDfDbGczf1D9kL4zLfzP5wyemLuvZpBt"):
        assert W.scrub(t, ticket=True) == t


def test_waive_log_file_is_scrubbed(tmp_path, monkeypatch):
    import sys
    from guji_manager import waive as W
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["guji", "swap", "KPMPK8HK"])
    W._log("swap_page_waive", {"why": "表格页整页删，已看图，匿名010088dcf43c462b", "ticket": "GUJI-1234"})
    txt = (tmp_path / "reports" / "_waivers.tsv").read_text(encoding="utf-8")
    assert "KPMPK8HK" not in txt and "010088dcf43c462b" not in txt and "GUJI-1234" in txt

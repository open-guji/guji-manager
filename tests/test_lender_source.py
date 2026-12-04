"""实验分支里没复制的只读借库改从 main 读（workcopy.lender_source，12-04）。"""
from guji_manager.datastore.workcopy import lender_source


class FakeSrc:
    def __init__(self, url=None, token="t", branch="main", have=()):
        self.url, self.token, self.branch, self.have = url, token, branch, set(have)

    def rows(self, table, ws=None, cols=None, **kw):
        assert table == "workspaces"
        if ws in self.have:
            yield {"ws": ws}


def test_main_branch_untouched():
    s = FakeSrc()
    assert lender_source(s, "995ejelvk0", "main", "main") == (s, "main")


def test_on_branch_reads_branch():
    s = FakeSrc(branch="exp/GUJI-1-x", have={"corpus-base"})
    assert lender_source(s, "corpus-base", "exp/GUJI-1-x", "exp") == (s, "exp")


def test_missing_on_branch_falls_back_to_main(capsys):
    s = FakeSrc(url="u", branch="exp/GUJI-1-x", have={"99k3i35yww"})
    got, bucket = lender_source(s, "995ejelvk0", "exp/GUJI-1-x", "exp")
    assert got is not s and got.branch == "main" and got.token == "t" and got.url == "u"
    assert bucket == "main"
    assert "995ejelvk0" in capsys.readouterr().err


def test_non_worker_source_untouched():
    class Sql:
        def rows(self, *a, **k):
            raise AssertionError
    s = Sql()
    assert lender_source(s, "x", "exp/GUJI-1-x", "exp") == (s, "exp")

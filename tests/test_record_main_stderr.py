from guji_manager import _cv, online_lists as OL


def test_record_main_logs_failure_to_stderr(monkeypatch, capsys):
    monkeypatch.setenv("GUJI_DATA_TOKEN", "tok")
    monkeypatch.setattr(OL, "board_ident", lambda book, ws=None: ("bid0000000", "01"))

    def _boom():
        raise RuntimeError("db offline")

    monkeypatch.setattr(_cv, "connect", _boom)
    OL.record_main("01", "lbl-test", ws=None)
    err = capsys.readouterr().err
    assert "01/lbl-test" in err and "RuntimeError: db offline" in err

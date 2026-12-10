import errno, os
from pathlib import Path
from guji_manager.datastore import workcopy as W
def test_move_xdev(monkeypatch, tmp_path):
    a=tmp_path/"a.txt"; a.write_text("x"); b=tmp_path/"b.txt"
    real=os.replace
    def fake(s,d):
        if str(s)==str(a): raise OSError(errno.EXDEV,"Invalid cross-device link")
        return real(s,d)
    monkeypatch.setattr(W.os,"replace",fake)
    W._move(a,b)
    assert b.read_text()=="x" and not a.exists()
def test_move_other_error(monkeypatch, tmp_path):
    import pytest
    monkeypatch.setattr(W.os,"replace",lambda s,d:(_ for _ in ()).throw(OSError(errno.EACCES,"x")))
    with pytest.raises(OSError): W._move(tmp_path/"a",tmp_path/"b")

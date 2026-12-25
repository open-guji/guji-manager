from guji_manager.jobs import cli


def test_rebuild_tools_missing_lists_absent(monkeypatch):
    import shutil
    monkeypatch.setattr(shutil, "which", lambda t: None if t == "ddjvu" else "/usr/bin/" + t)
    assert cli._rebuild_tools_missing() == ["ddjvu"]


def test_install_skipped_when_not_root(monkeypatch):
    import os
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    assert cli._try_install_rebuild_tools() is False

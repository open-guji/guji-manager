

def test_resolve_cv_short_sha_falls_back_to_github(monkeypatch):
    import subprocess
    from guji_manager.jobs import spec as SP
    full = "7735b199" + "a" * 32
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", ""))
    monkeypatch.setattr(SP, "_expand_short_sha", lambda repo, ref: full)
    assert SP.resolve_cv("7735b199", local=None) == full

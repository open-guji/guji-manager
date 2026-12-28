from guji_manager import waive


def test_post_log_offline_by_default(monkeypatch):
    assert waive.WAIVE_LOG_ONLINE is False
    called = []
    monkeypatch.setattr("guji_manager.decisions_client.DecisionsClient.waive_log_post", lambda self, **k: called.append(k))
    waive._post_log("g", {"why": "x", "ticket": "GUJI-1"})
    assert not called


def test_post_log_scrubs_and_never_raises(monkeypatch):
    monkeypatch.setattr(waive, "WAIVE_LOG_ONLINE", True)
    got = {}
    monkeypatch.setattr("guji_manager.decisions_client.DecisionsClient.__init__", lambda self, *a, **k: None)
    monkeypatch.setattr("guji_manager.decisions_client.DecisionsClient.waive_log_post", lambda self, **k: got.update(k))
    waive._post_log("g", {"why": "TOKEN=abcdef1234567890abcdef 理由", "ticket": "GUJI-1"})
    assert got["gate"] == "g" and "abcdef1234567890abcdef" not in got["why"] and got["ticket"] == "GUJI-1"
    monkeypatch.setattr("guji_manager.decisions_client.DecisionsClient.waive_log_post", lambda self, **k: (_ for _ in ()).throw(RuntimeError("x")))
    waive._post_log("g", {"why": "x", "ticket": "GUJI-1"})

from guji_manager import waive


def test_post_log_offline_switch(monkeypatch):
    monkeypatch.setattr(waive, "WAIVE_LOG_ONLINE", False)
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


def test_post_log_fits_server_limits(monkeypatch):
    monkeypatch.setattr(waive, "WAIVE_LOG_ONLINE", True)
    got = {}
    monkeypatch.setattr("guji_manager.decisions_client.DecisionsClient.__init__", lambda self, *a, **k: None)
    monkeypatch.setattr("guji_manager.decisions_client.DecisionsClient.waive_log_post", lambda self, **k: got.update(k))
    monkeypatch.setattr(waive.sys, "argv", ["guji", "补锚", "很长的参数" * 100])
    waive.load()
    monkeypatch.delitem(waive._GRANTS, "g2", raising=False)
    waive.internal("g2", "理由很长" * 300)
    g = waive._GRANTS.pop("g2")
    waive._post_log("g2", g)
    assert len(got["why"]) == 500 and len(got["cmd"]) == 200 and len(got["ticket"]) >= 3

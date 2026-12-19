def test_more_android_keys_can_be_listed(monkeypatch):
    from nowcast.config import load_settings

    monkeypatch.setenv("NOWCAST_ANDROID_CERTS", "AA:BB, CC:DD")
    assert load_settings().android_certs == ("AA:BB", "CC:DD")

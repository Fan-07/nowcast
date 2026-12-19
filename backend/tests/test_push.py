from helpers import NOW
from nowcast import push
from nowcast.engine.headline import Headline


def alert(subject="place:1", **h):
    head = Headline(
        **({"kind": "rain", "phase": "starting", "starts_at": NOW + 45 * 60, "severity": 1} | h)
    )
    return {"id": 7, "created_at": NOW, "subject": subject, "label": "Home", "headline": head}


def test_the_words_match_the_page():
    assert push.message(alert(), NOW) == {
        "title": "Rain starting in 45 min",
        "body": "Home",
        "tag": f"nowcast-7:{NOW}",
        "urgent": True,
    }
    assert push.message(alert("trip:2"), NOW)["title"] == "Rain along your route in 45 min"
    assert push.message(alert(phase="lasting"), NOW)["title"] == "Rain for the next few hours"
    assert (
        push.message(alert(kind="cloudy", starts_at=NOW + 3 * 3600), NOW)["title"]
        == "Heavy cloud cover in 3 hours"
    )


def test_alerts_are_pushed_and_dead_phones_forgotten(svc, monkeypatch):
    sent = []

    def fake(info, data, **kw):
        sent.append(info["endpoint"])
        if info["endpoint"].endswith("gone"):
            raise push.WebPushException("gone", response=type("R", (), {"status_code": 410})())

    monkeypatch.setattr(push, "webpush", fake)
    for end in ("https://push.example/ok", "https://push.example/gone"):
        svc.store.add_push(end, {"p256dh": "x", "auth": "y"}, NOW)
    import asyncio

    asyncio.run(svc.push.send(alert(), NOW))
    assert sorted(sent) == ["https://push.example/gone", "https://push.example/ok"]
    assert [s["endpoint"] for s in svc.store.push_subscriptions()] == ["https://push.example/ok"]


def test_raising_an_alert_tells_the_push_hook(svc):
    seen = []
    svc.watcher.on_raise = seen.append
    svc.watcher.test()
    assert seen[0]["subject"] == "test" and seen[0]["label"] == "Test alert"


def test_a_key_from_the_environment_survives_a_wiped_disk(tmp_path):
    import base64

    from py_vapid import Vapid02

    made = Vapid02()
    made.generate_keys()
    number = made.private_key.private_numbers().private_value.to_bytes(32, "big")
    given = base64.urlsafe_b64encode(number).rstrip(b"=").decode()
    a = push.Push(None, tmp_path / "one", key=given)
    b = push.Push(None, tmp_path / "two", key=given)
    assert a.key == b.key and not (tmp_path / "one" / "vapid.pem").exists()

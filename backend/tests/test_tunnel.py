import pytest
from fastapi.testclient import TestClient
from nowcast import tunnel
from nowcast.main import create_app

THROUGH = {"cf-connecting-ip": "203.0.113.9"}


@pytest.fixture
def guarded(make_service):
    with TestClient(create_app(make_service(tunnel=True, passcode="sesame"), poll=False)) as c:
        yield c


def test_nothing_changes_at_home(guarded, svc):
    assert guarded.get("/api/config").status_code == 200
    with TestClient(create_app(svc, poll=False)) as plain:  # tunnel off: no lock at all
        assert plain.get("/api/config", headers=THROUGH).status_code == 200


def test_the_tunnel_asks_for_the_passcode_once(guarded):
    assert guarded.get("/api/config", headers=THROUGH).status_code == 401
    assert guarded.get("/?key=wrong", headers=THROUGH).status_code == 401
    let_in = guarded.get("/?key=sesame", headers=THROUGH, follow_redirects=False)
    assert let_in.status_code == 303 and let_in.headers["location"] == "/"
    assert "nowcast_key=sesame" in let_in.headers["set-cookie"]
    assert "secure" in let_in.headers["set-cookie"].lower()
    guarded.cookies.set(tunnel.COOKIE, "sesame")
    assert guarded.get("/api/config", headers=THROUGH).status_code == 200


def test_a_made_up_passcode_is_kept(tmp_path):
    class S:
        passcode, db_path = "", tmp_path / "data" / "n.db"

    first = tunnel.passcode(S)
    assert len(first) >= 12 and tunnel.passcode(S) == first


def test_tunnel_address_is_read_from_cloudflared():
    line = b"2026 INF |  https://quiet-river-1234.trycloudflare.com  |"
    assert tunnel.ADDRESS.search(line).group() == b"https://quiet-river-1234.trycloudflare.com"

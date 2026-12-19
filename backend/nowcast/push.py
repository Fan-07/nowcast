"""Alerts that reach a phone with the app closed and the screen locked (Web Push).

The phone's browser hands us a private address at its push service (Google, Apple or Mozilla).
We sign each message with this computer's own key (VAPID, made once and kept in data/) and the
push service wakes the phone. No account anywhere. While anyone is subscribed, weather keeps
refreshing in the background, so alerts can happen with no page open.
"""

import asyncio
import base64
import json
import logging
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02
from pywebpush import WebPushException, webpush

from .engine.headline import Headline

log = logging.getLogger(__name__)

# Who runs this server, for the push services: an https host or a mailto. Set NOWCAST_CONTACT
# to your own; the default is the project owner's GitHub Pages host, not a person's address.
CONTACT = "https://fan-07.github.io"
TTL_SECONDS = 3600  # an alert older than this is no use; let the push service drop it
GONE = (404, 410)  # the phone unsubscribed or the app was removed

CONDITIONS = {
    "clear": "Clear",
    "partly": "Partly cloudy",
    "cloudy": "Cloudy",
    "fog": "Fog",
    "wind": "Strong wind",
    "rain": "Rain",
    "heavy_rain": "Heavy rain",
    "snow": "Snow",
    "storm": "Thunderstorms",
}  # fmt: skip  (the same words as frontend/js/format.js)


def until(t: int, now: int) -> str:
    minutes = round((t - now) / 60)
    if minutes < 3:
        return "now"
    if minutes < 15:
        return f"in {minutes} min"
    rounded = round(minutes / 5) * 5
    if rounded < 110:
        return f"in {rounded} min"
    return f"in {round(minutes / 30) / 2:g} hours"


def headline_text(h: Headline, subject: str, now: int) -> str:
    """The same sentence the page shows (headlineText in frontend/js/format.js)."""
    what = "Heavy cloud cover" if h.kind == "cloudy" else CONDITIONS[h.kind]
    if h.phase == "lasting":
        return f"{what} for the next few hours"
    if h.phase == "ending":
        return f"{what} easing {until(h.ends_at or now, now)}"
    if subject.startswith(("trip", "route", "plan")):
        return f"{what} along your route {until(h.starts_at, now)}"
    verb = "" if h.kind == "cloudy" else "starting "
    return f"{what} {verb}{until(h.starts_at, now)}"


def message(alert: dict, now: int) -> dict:
    """What the phone shows. The tag matches the page's, so one alert is shown once."""
    h: Headline = alert["headline"]
    return {
        "title": headline_text(h, alert["subject"], now),
        "body": alert["label"],
        "tag": f"nowcast-{alert['id']}:{alert['created_at']}",
        "urgent": h.starts_at - alert["created_at"] < 3600 or h.severity > 1,
    }


class Push:
    def __init__(self, store, folder: Path, contact: str = CONTACT, key: str = ""):
        self.store, self.contact, self.given = store, contact, key
        self.file = Path(folder) / "vapid.pem"
        self._vapid: Vapid02 | None = None

    @property
    def vapid(self) -> Vapid02:
        if self._vapid is None and self.given:
            # From the environment, for hosts whose disk is wiped on restart: a new key would
            # silently stop every phone's alerts. The raw private key, base64url (vapid --gen).
            self._vapid = Vapid02.from_raw(self.given.encode())
        if self._vapid is None:
            if not self.file.exists():
                self.file.parent.mkdir(parents=True, exist_ok=True)
                made = Vapid02()
                made.generate_keys()
                made.save_key(str(self.file))
            self._vapid = Vapid02.from_file(str(self.file))
        return self._vapid

    @property
    def key(self) -> str:
        """The public half, as the browser's pushManager.subscribe wants it."""
        raw = self.vapid.public_key.public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    @property
    def wanted(self) -> bool:
        return bool(self.store.push_subscriptions())

    async def send(self, alert: dict, now: int) -> None:
        data = json.dumps(message(alert, now))
        for sub in self.store.push_subscriptions():
            await asyncio.to_thread(self._one, sub, data)

    def _one(self, sub: dict, data: str) -> None:
        info = {"endpoint": sub["endpoint"], "keys": json.loads(sub["keys"])}
        try:
            webpush(
                info, data, vapid_private_key=self.vapid, vapid_claims={"sub": self.contact},
                ttl=TTL_SECONDS, timeout=10, headers={"Urgency": "high"},
            )  # fmt: skip
        except WebPushException as e:
            status = e.response.status_code if e.response is not None else None
            if status in GONE:
                self.store.remove_push(sub["endpoint"])
            else:
                log.warning("push not delivered (%s)", status or e)

"""Turns forecasts into alerts: for each place, each recurring trip and each time window."""

from collections.abc import Callable
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .engine.headline import Headline, place_headline, window_headline
from .engine.outlook import Outlook, outlooks
from .engine.timeline import HOUR, usable
from .errors import NotFound
from .live import LiveUpdates
from .schema import Series
from .store import Store

TEST_ALERT_SECONDS = 600


def next_window(start: str, finish: str, days: str, timezone: str, now: int) -> tuple[int, int]:
    """The current or next occurrence, as (start, end). A finish before the start is next day."""
    tz = ZoneInfo(timezone)
    begin, end = (datetime.strptime(t, "%H:%M").time() for t in (start, finish))
    today = datetime.fromtimestamp(now, tz).date()
    for i in range(-1, 9):  # yesterday's may still be running past midnight
        day = today + timedelta(days=i)
        if str(day.weekday()) not in days:
            continue
        last = day + timedelta(days=finish <= start)
        a = int(datetime.combine(day, begin, tzinfo=tz).timestamp())
        b = int(datetime.combine(last, end, tzinfo=tz).timestamp())
        if b > now:
            return a, b
    raise ValueError("no upcoming occurrence")  # unreachable: days always names at least one


class Watcher:
    def __init__(
        self,
        store: Store,
        cfg: dict,
        live: LiveUpdates,
        now: Callable[[], int],
        series: Callable[[int], list[Series]],
        pending: Callable[[int], bool],
    ):
        self.store, self.cfg, self.live, self.now = store, cfg, live, now
        self.series, self.pending = series, pending
        self.on_raise: Callable[[dict], None] | None = None  # told about each new alert

    @property
    def lead(self) -> int:
        return self.cfg["window"]["lead_hours"]

    def hours(self, place_id: int, count: int) -> list[Outlook]:
        now = self.now()
        series = usable(self.series(place_id), now, self.cfg)
        return outlooks(series, now, count, self.cfg, self.store.assessment(place_id))

    def headline(self, place_id: int, hours: list[Outlook]) -> Headline | None:
        return place_headline(hours[: self.lead + 1], self.series(place_id), self.now())

    def check_places(self) -> None:
        """Runs after each refresh and again when the local models finish."""
        now, names = self.now(), {}
        for p in self.store.places():
            names[p["id"]] = p
            if hours := self.hours(p["id"], self.lead + 1):
                found = self.headline(p["id"], hours)
                news = found if found and found.severity else None
                until = (news and news.ends_at) or now + self.lead * HOUR
                self.settle(f"place:{p['id']}", 0, p["name"], news, until, self.pending(p["id"]))
        for w in self.store.watches():
            place = names[w["place_id"]]
            start, end = next_window(w["start"], w["finish"], w["days"], place["timezone"], now)
            hours = self.hours(place["id"], self.lead + 1)
            if start > now + self.lead * HOUR or not hours:
                continue
            news = window_headline(hours, start, end, w["kind"], now)
            waiting = self.pending(place["id"])
            self.settle(f"watch:{w['id']}", start, place["name"], news, end, waiting)
        self.live.publish()

    def settle(
        self,
        subject: str,
        occurrence: int,
        label: str,
        news: Headline | None,
        expires: int,
        pending: bool = False,
    ) -> None:
        """Raise once, keep the details current, speak again only if it gets worse.

        Good news waits until the local models have finished, so a warning they caused is not
        dropped and raised again on every refresh.
        """
        old = self.store.alert(subject)
        if not news:
            if old and not pending:
                self.store.delete_alert(subject)
        elif old and old["occurrence"] == occurrence and news.severity <= old["headline"].severity:
            self.store.revise_alert(subject, label, news, expires)
        else:
            self.store.raise_alert(subject, occurrence, label, news, self.now(), expires)
            self._raised(subject)

    def dismiss(self, alert_id: int) -> None:
        if not self.store.dismiss_alert(alert_id):
            raise NotFound("alert")
        self.live.publish()

    def forget(self, subject: str) -> None:
        self.store.delete_alert(subject)
        self.live.publish()

    def test(self) -> None:
        """Invented weather, real alert path. Nothing else is touched; it removes itself."""
        now = self.now()
        news = Headline(kind="storm", phase="starting", starts_at=now + 45 * 60, severity=3)
        self.store.raise_alert("test", now, "Test alert", news, now, now + TEST_ALERT_SECONDS)
        self._raised("test")
        self.live.publish()

    def _raised(self, subject: str) -> None:
        if self.on_raise and (alert := self.store.alert(subject)):
            self.on_raise(alert)

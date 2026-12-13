"""ShiftDetected events: one per spot and signal, followed until it passes or clears."""

from dataclasses import dataclass, field

from ..schema import Delta, ModelShift, ShiftDetected
from .timeline import HOUR, lead_minutes

SAME_EVENT_WITHIN = 2 * HOUR


def detect_shifts(spot_id: int, deltas: list[Delta], now: int) -> list[ShiftDetected]:
    out = []
    for signal in dict.fromkeys(d.signal for d in deltas):
        rows = [d for d in deltas if d.signal == signal and d.change is not None]
        hits = [d for d in rows if d.flagged]
        if not hits:
            continue
        agree = []
        for key in dict.fromkeys(d.series_key for d in hits):
            mine = [d for d in hits if d.series_key == key]
            agree.append(
                ModelShift(
                    series_key=key,
                    label=mine[0].label,
                    change=max((d.change for d in mine), key=abs),
                    expected_at=min(d.valid_at for d in mine),
                )
            )
        keys = {m.series_key for m in agree}
        expected = min(m.expected_at for m in agree)
        out.append(
            ShiftDetected(
                spot_id=spot_id,
                signal=signal,
                unit=hits[0].unit,
                window_hours=hits[0].window_hours,
                change=max((m.change for m in agree), key=abs),
                expected_at=expected,
                eta_minutes=lead_minutes(expected, now),
                models_agree=agree,
                models_disagree=list(
                    dict.fromkeys(d.label for d in rows if d.series_key not in keys)
                ),
                first_detected_at=now,
                updated_at=now,
            )
        )
    return out


@dataclass
class Reconciled:
    created: list[ShiftDetected] = field(default_factory=list)
    updated: list[ShiftDetected] = field(default_factory=list)
    expired: list[ShiftDetected] = field(default_factory=list)

    @property
    def fired(self) -> bool:
        """A new ShiftDetected event appeared this run."""
        return bool(self.created)


def reconcile(active: list[ShiftDetected], detected: list[ShiftDetected], now: int) -> Reconciled:
    """Matches this run's shifts to the stored active ones by signal and timing."""
    result = Reconciled()
    fresh = {d.signal: d for d in detected}
    for old in active:
        new = fresh.get(old.signal)
        if new and abs(new.expected_at - old.expected_at) <= SAME_EVENT_WITHIN:
            del fresh[old.signal]
            result.updated.append(
                new.model_copy(update={"id": old.id, "first_detected_at": old.first_detected_at})
            )
        else:
            status = "passed" if now >= old.expected_at else "cleared"
            result.expired.append(old.model_copy(update={"status": status, "updated_at": now}))
    result.created = list(fresh.values())
    return result

"""Weighted, safety-leaning vote over the models' answers, with the rules as the floor."""

from ..schema import RISK_ORDER, Assessment, FinalAssessment, ModelRun

RAISE_SHARE = 1 / 3  # a level wins once models holding this share of the weight vote it or higher


def weighted_median(values: list[tuple[float, float]]) -> float:
    """values: (value, weight). The lower median when the weight splits exactly in half."""
    ordered = sorted(values)
    half, acc = sum(w for _, w in ordered) / 2, 0.0
    for value, weight in ordered:
        acc += weight
        if acc >= half:
            return value
    return ordered[-1][0]


def synthesize(
    runs: list[ModelRun], rules: Assessment, chance_range: tuple[int, int], computed_at: int
) -> FinalAssessment:
    valid = [r for r in runs if r.ok and r.answer]
    if not valid:
        return FinalAssessment(
            **rules.model_dump(), method="rules", computed_at=computed_at, runs=runs
        )
    total = sum(r.weight for r in valid)
    rank = {level: i for i, level in enumerate(RISK_ORDER)}
    voted = 0
    for i in range(len(RISK_ORDER) - 1, -1, -1):
        if sum(r.weight for r in valid if rank[r.answer.risk_level] >= i) >= RAISE_SHARE * total:
            voted = i
            break
    final = max(voted, rank[rules.risk_level])
    level = RISK_ORDER[final]

    lo, hi = chance_range
    median = weighted_median([(r.answer.rain_probability_adjusted, r.weight) for r in valid])
    chance = round(min(max(median, lo), hi))

    backers = [r for r in valid if r.answer.risk_level == level]
    # Heaviest backer speaks; ties go to the earlier model in the configured order.
    speaker = max(backers, key=lambda r: r.weight, default=None)
    etas = [r.answer.shift_eta_minutes for r in backers if r.answer.shift_eta_minutes is not None]
    if level == "clear":
        eta = None
    elif etas:
        eta = min(etas)
    else:
        eta = rules.shift_eta_minutes
    source = speaker.answer if speaker else rules
    return FinalAssessment(
        risk_level=level,
        shift_eta_minutes=eta,
        rain_probability_adjusted=chance,
        source_discrepancy_note=source.source_discrepancy_note,
        actionable_summary=source.actionable_summary,
        method="ensemble",
        computed_at=computed_at,
        runs=runs,
    )

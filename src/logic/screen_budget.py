from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from fractions import Fraction
from math import isfinite


def default_settings(categories, today):
    return {
        "cards": ["budget"],
        "start": today.isoformat(), "opening": 0, "ratio": 4, "cap": 600, "warning": -180,
        "productive": [c["category_id"] for c in categories if c["category_name"] not in ("Screen", "Sleep")],
        "screen": [c["category_id"] for c in categories if c["category_name"] == "Screen"],
    }


def validate_settings(settings, categories):
    try:
        date.fromisoformat(settings["start"])
    except (ValueError, TypeError):
        raise ValueError("Choose a start date.") from None
    for key in ("opening", "ratio", "cap", "warning"):
        value = settings[key]
        if not isinstance(value, (float, int)) or not isfinite(value):
            raise ValueError("Fill in all four numeric settings.")
    if settings["ratio"] <= 0 or settings["cap"] < 0 or settings["warning"] >= 0:
        raise ValueError("Use a positive ratio, a nonnegative cap and a negative warning level.")
    if settings["opening"] > settings["cap"]:
        raise ValueError("Starting balance cannot exceed the cap.")
    productive, screen = set(settings["productive"]), set(settings["screen"])
    if productive & screen:
        raise ValueError("Remove the overlapping category from one of the two lists.")
    if (productive | screen | set(settings.get("category_cards", []))) - {c["category_id"] for c in categories}:
        raise ValueError("Choose categories belonging to this user.")


def _union_minutes(intervals):
    total = Fraction()
    through = None
    for start, end in sorted(intervals):
        if through is None or end > through:
            uncovered = end - max(start, through or start)
            total += Fraction(str(uncovered.total_seconds())) / 60
            through = end
    return total


def _source(row):
    return row["category_id"], (row["subcategory"] or "").strip().casefold()


def logged_usage(tasks, metrics) -> Fraction:
    """Count timed overlap once, then add only the uncovered part of daily totals."""
    totals = defaultdict(Fraction)
    untimed = defaultdict(Fraction)
    intervals = defaultdict(list)
    for row in metrics:
        minutes = row["minutes"]
        if minutes is not None and isfinite(minutes) and minutes >= 0:
            totals[_source(row)] += Fraction(str(minutes))

    for row in tasks:
        key = _source(row)
        start, end = row["start_at"], row["end_at"]
        if start and end:
            start, end = datetime.fromisoformat(str(start)), datetime.fromisoformat(str(end))
            if end > start:
                intervals[key].append((start, end))
                continue
        if row["duration_min"] is not None and row["duration_min"] >= 0:
            untimed[key] += row["duration_min"]

    total = _union_minutes(span for group in intervals.values() for span in group)
    total += sum(untimed.values())
    for key, minutes in totals.items():
        # Only a named subcategory is evidence of a matching source.
        matched = _union_minutes(intervals[key]) + untimed[key] if key[1] else 0
        total += max(0, minutes - matched)
    return total


@dataclass(frozen=True)
class BudgetDay:
    day: date
    productive: int
    earned: Fraction
    used: Fraction
    balance: Fraction


def calculate_budget(settings, today, productive, tasks, metrics):
    """Apply the cap after each day's net change. Unlogged usage contributes zero."""
    day = date.fromisoformat(settings["start"])
    balance = Fraction(str(settings["opening"]))
    ratio = Fraction(str(settings["ratio"]))
    cap = Fraction(str(settings["cap"]))
    history = []
    while day <= today:
        minutes = productive.get(day, 0)
        earned = minutes / ratio
        used = logged_usage(tasks.get(day, []), metrics.get(day, []))
        balance = min(cap, balance + earned - used)
        history.append(BudgetDay(day, minutes, earned, used, balance))
        day += timedelta(days=1)
    return history

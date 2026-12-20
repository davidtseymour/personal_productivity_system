from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

from src.data_access.current_task import load_current_task
from src.data_access.db import load_calendar_tasks, load_progress_metrics


@dataclass(frozen=True)
class ProgressRow:
    name: str
    today: float
    average: float | None


def progress_rows(intervals, now, match_day_type=True, metrics=()):
    """Compare hours from local midnight through the same wall-clock time each day."""
    today = now.date()
    first = today - timedelta(days=28)
    weekend = today.weekday() >= 5
    daily = defaultdict(lambda: defaultdict(float))

    def matches(day):
        return not match_day_type or (day.weekday() >= 5) == weekend

    # Today's entries are already measured. Historical totals have no timestamps.
    elapsed_fraction = (now - datetime.combine(today, datetime.min.time())) / timedelta(days=1)
    for day, name, minutes in metrics:
        if first <= day <= today and matches(day):
            fraction = 1 if day == today or name == "Sleep" else elapsed_fraction
            daily[day][name] += minutes / 60 * fraction

    for name, start, end in intervals:
        if not name or end <= start:
            continue
        if name == "Sleep":
            # Keep a night together on the wake-up date, including across weekends.
            day = end.date()
            if first <= day <= today and matches(day):
                daily[day][name] += (end - start).total_seconds() / 3600
            continue
        day = max(first, start.date())
        while day <= today:
            midnight = datetime.combine(day, datetime.min.time())
            if midnight >= end:
                break
            if matches(day):
                cutoff = datetime.combine(day, now.time())
                elapsed = min(end, cutoff) - max(start, midnight)
                # A day logged only after the cutoff is a valid zero at this hour.
                daily[day][name] += max(0, elapsed.total_seconds()) / 3600
            day += timedelta(days=1)

    current = daily.pop(today, {})
    names = set(current).union(*daily.values())
    bottom_order = {"Screen": 1, "Sleep": 2}
    productive = names - bottom_order.keys()

    def row(label, categories):
        def total(values):
            return sum(values.get(name, 0) for name in categories)

        average = sum(map(total, daily.values())) / len(daily) if len(daily) >= 2 else None
        return ProgressRow(label, total(current), average)

    rows = [row(name, [name]) for name in names]
    rows = [r for r in rows if r.today or r.average]
    rows.sort(key=lambda r: (bottom_order.get(r.name, 0), -(r.average or 0), -r.today, r.name))
    return [row("Productivity", productive), *rows], len(daily)


def load_progress(user_id, now, match_day_type):
    today = now.date()
    first, end = today - timedelta(days=28), today + timedelta(days=1)
    tasks = load_calendar_tasks(user_id, first, end)
    totals = load_progress_metrics(user_id, first, end)
    metrics = ((pd.Timestamp(r.date).date(), r.category, float(r.minutes)) for r in totals.itertuples())
    intervals = [(r.category, pd.Timestamp(r.start_at).to_pydatetime(), pd.Timestamp(r.end_at).to_pydatetime())
                 for r in tasks.dropna(subset=["category", "start_at", "end_at"]).itertuples()]
    running = load_current_task(user_id)
    if running:
        intervals.append((running["category_name"], datetime.fromtimestamp(running["started_epoch"]), now))
    return progress_rows(intervals, now, match_day_type, metrics)

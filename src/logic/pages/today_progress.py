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


def _period_start(day, weekly):
    return day - timedelta(days=day.weekday()) if weekly else day


def progress_rows(intervals, now, metrics=(), *, weekly=False):
    """Compare elapsed time by day or Monday-based week, up to the same local time."""
    today = now.date()
    current_start = _period_start(today, weekly)
    first = current_start - timedelta(weeks=4)
    weekend = today.weekday() >= 5
    periods = defaultdict(lambda: defaultdict(float))

    def matches(day):
        if weekly:
            return day.weekday() <= today.weekday()
        return (day.weekday() >= 5) == weekend

    def completed(day):
        return weekly and day.weekday() < today.weekday()

    def add(day, name, hours):
        periods[_period_start(day, weekly)][name] += hours

    # Only the corresponding partial day in previous periods needs an estimate.
    elapsed_fraction = (now - datetime.combine(today, datetime.min.time())) / timedelta(days=1)
    for day, name, minutes in metrics:
        if first <= day <= today and matches(day):
            fraction = 1 if day == today or completed(day) or name == "Sleep" else elapsed_fraction
            add(day, name, minutes / 60 * fraction)

    for name, start, end in intervals:
        if not name or end <= start:
            continue
        if name == "Sleep":
            # Keep a night together on the wake-up date, including across weekends.
            day = end.date()
            if first <= day <= today and matches(day):
                add(day, name, (end - start).total_seconds() / 3600)
            continue
        day = max(first, start.date())
        while day <= today:
            midnight = datetime.combine(day, datetime.min.time())
            if midnight >= end:
                break
            if matches(day):
                cutoff = midnight + timedelta(days=1) if completed(day) else datetime.combine(day, now.time())
                elapsed = min(end, cutoff) - max(start, midnight)
                # A day logged only after the cutoff is a valid zero at this hour.
                add(day, name, max(0, elapsed.total_seconds()) / 3600)
            day += timedelta(days=1)

    current = periods.pop(current_start, {})
    names = set(current).union(*periods.values())
    bottom_order = {"Screen": 1, "Sleep": 2}
    productive = names - bottom_order.keys()

    def row(label, categories):
        def total(values):
            return sum(values.get(name, 0) for name in categories)

        average = sum(map(total, periods.values())) / len(periods) if len(periods) >= 2 else None
        return ProgressRow(label, total(current), average)

    rows = [row(name, [name]) for name in names]
    rows = [r for r in rows if r.today or r.average]
    rows.sort(key=lambda r: (bottom_order.get(r.name, 0), -(r.average or 0), -r.today, r.name))
    return [row("Productivity", productive), *rows], len(periods)


def load_progress(user_id, now, *, weekly=False):
    today = now.date()
    first = _period_start(today, weekly) - timedelta(weeks=4)
    end = today + timedelta(days=1)
    tasks = load_calendar_tasks(user_id, first, end)
    totals = load_progress_metrics(user_id, first, end)
    metrics = []
    for row in totals.itertuples():
        day = pd.Timestamp(row.date).date()
        if row.untimed and row.category != "Sleep" and not (weekly and day.weekday() < today.weekday()):
            continue
        metrics.append((day, row.category, float(row.minutes)))
    intervals = [(r.category, pd.Timestamp(r.start_at).to_pydatetime(), pd.Timestamp(r.end_at).to_pydatetime())
                 for r in tasks.dropna(subset=["category", "start_at", "end_at"]).itertuples()]
    running = load_current_task(user_id)
    if running:
        intervals.append((running["category_name"], datetime.fromtimestamp(running["started_epoch"]), now))
    return progress_rows(intervals, now, metrics, weekly=weekly)

from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

from src.helpers.validate_tasks import validate_process_time_inputs


def week_start(action: str, today: date, selected: date | None = None) -> date:
    monday = today - timedelta(days=today.weekday())
    if action == "this-week":
        return monday
    if action == "last-week":
        return monday - timedelta(days=7)
    if action == "last-seven":
        return today - timedelta(days=7)
    offset = {"prev-week": -7, "next-week": 7}[action]
    return (selected or monday) + timedelta(days=offset)


def selected_times(selection: dict[str, Any], now: datetime) -> dict[str, str]:
    midnight = datetime.fromisoformat(selection["day"])
    start = midnight + timedelta(minutes=selection["start"])
    end = min(midnight + timedelta(minutes=selection["end"]), now.replace(second=0, microsecond=0))
    if start >= end:
        raise ValueError("Choose a time in the past to log completed work.")
    return {
        "start_date": start.date().isoformat(), "start_time": start.strftime("%H:%M"),
        "end_date": end.date().isoformat(), "end_time": end.strftime("%H:%M"),
    }


def calendar_times(
    values: dict[str, Any], original: dict[str, Any] | None, now: datetime,
) -> dict[str, Any]:
    # Minute-resolution inputs must not truncate an unchanged timer entry.
    if original and not values["hours"] and not values["minutes"]:
        if all(
            pd.notna(original[f"{key}_at"])
            and original[f"{key}_at"].strftime("%Y-%m-%d %H:%M") == f"{values[key + '_date']} {values[key + '_time']}"
            for key in ("start", "end")
        ):
            return {key: original[key] for key in ("date", "start_at", "end_at", "duration_min")}
    invalid, times = validate_process_time_inputs(values)
    if any(invalid.values()) or not times["duration_min"]:
        raise ValueError("Check the start, end and duration. The end must be after the start.")
    if times["end_at"] > now:
        raise ValueError("Completed tasks cannot end in the future.")
    return times


def changed_times(task: dict[str, Any], change: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Resolve a drop against the full task, including portions outside the displayed week."""
    start, end = task["start_at"], task["end_at"]
    if pd.isna(start) or pd.isna(end) or [start.isoformat(), end.isoformat()] != change["expected"]:
        raise ValueError("This task has changed. Refresh the calendar before adjusting it.")

    action = change["action"]
    duration = task["duration_min"]
    if action == "undo":
        start, end = (datetime.fromisoformat(value) for value in change["restore"])
        duration = change["duration"]
        if type(duration) is not int or duration < 1 or abs(duration - (end - start).total_seconds() / 60) > 1:
            raise ValueError("The original duration is invalid.")
    else:
        minute = change["minute"]
        if type(minute) is not int or minute % 15 or not 0 <= minute <= 1440:
            raise ValueError("Choose a 15-minute boundary.")
        target = datetime.combine(date.fromisoformat(change["day"]), datetime.min.time()) + timedelta(minutes=minute)
        if action == "move":
            start, end = target, target + (end - start)
        elif action == "start":
            start = target
        elif action == "end":
            end = target
        else:
            raise ValueError("Unknown calendar action.")
    if end <= start:
        raise ValueError("The end must be after the start.")
    if end > now:
        raise ValueError("Completed tasks cannot end in the future.")
    if action in ("start", "end"):
        duration = max(1, int((end - start).total_seconds() / 60 + 0.5))
    return {"date": start.date(), "start_at": start, "end_at": end, "duration_min": duration}

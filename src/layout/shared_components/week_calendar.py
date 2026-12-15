from datetime import date, datetime, timedelta

from dash import html
import pandas as pd

from src.logic.pages.daily_summary_timeline import (
    _build_timeline_category_color_map,
    assign_tracks,
    normalize_intervals,
)


def day_segments(tasks: pd.DataFrame, day: date) -> pd.DataFrame:
    """Only narrow blocks in a group of intersecting tasks."""
    segments, _ = assign_tracks(normalize_intervals(tasks, day))
    previous_end = segments["display_end"].cummax().shift()
    group = (segments["display_start"] >= previous_end).cumsum()
    segments["lanes"] = segments.groupby(group)["track"].transform("max") + 1
    return segments


def _blocks(day: date, segments: pd.DataFrame, colors: dict[str, str]) -> list[html.Button]:
    blocks = []
    minutes_per_day = 24 * 60
    for row in segments.itertuples():
        running = row.task_id == -1
        start = (row.display_start - pd.Timestamp(day)).total_seconds() / 60
        end = "24:00" if row.display_end.date() != day else row.display_end.strftime("%H:%M")
        times = f"{row.display_start:%H:%M} – {end}"
        activity = row.activity or row.subcategory or row.category
        category = " / ".join(filter(None, [row.category, row.subcategory]))
        label = f"{day:%a %b %d} · {times} · {category} · {activity}"
        if running:
            label += " · Running"
        width = 100 / row.lanes
        blocks.append(html.Button(
            [
                html.Div(("Running · " if running else "") + activity, className="fw-semibold"),
                html.Div(category),
                html.Div(times),
                None if running or row.clipped_left else html.Span(className="week-grip", **{"data-edge": "start"}),
                None if running or row.clipped_right else html.Span(className="week-grip", **{"data-edge": "end"}),
            ],
            className="week-block" + (" running" if running else ""),
            title=label,
            tabIndex=0,
            type="button",
            **{
                "aria-label": f"Edit {label}", "data-task": str(row.task_id),
                "data-start": row.start_at.isoformat(), "data-end": row.end_at.isoformat(),
                "data-start-minute": (row.start_at - pd.Timestamp(day)).total_seconds() / 60,
                "data-end-minute": (row.end_at - pd.Timestamp(day)).total_seconds() / 60,
            },
            style={
                "top": f"{100 * start / minutes_per_day}%",
                "height": f"{100 * row.display_duration_min / minutes_per_day}%",
                "left": f"{row.track * width}%",
                "width": f"{width}%",
                "--category": colors.get(row.category.strip(), "#adb5bd"),
            },
        ))
    return blocks


def week_calendar(start: date, tasks: pd.DataFrame, category_colors: dict[str, str], now: datetime) -> html.Div:
    days = [start + timedelta(days=i) for i in range(7)]
    if not tasks.empty:
        # The Dash store can mix whole-minute and fractional-second ISO timestamps.
        for field in ("start_at", "end_at"):
            tasks[field] = pd.to_datetime(tasks[field], format="mixed", errors="coerce")
    columns = [day_segments(tasks, day) for day in days]
    visible = [column for column in columns if not column.empty]
    colors = _build_timeline_category_color_map(pd.concat(visible), category_colors=category_colors) if visible else {}
    initial_hour = min((column["display_start"].dt.hour.min() for column in visible), default=7)
    headers = [html.Div("Time", className="week-heading week-corner")]
    body = [html.Div([
        html.Span(f"{hour:02d}:00", style={"top": f"{hour / 24 * 100}%"})
        for hour in range(24)
    ], className="week-hours")]
    for day, segments in zip(days, columns):
        today = day == now.date()
        headers.append(html.Button(
            [html.Div(day.strftime("%a")), html.Strong(day.strftime("%b %d"))],
            type="button", title=f"Start week on {day:%A, %B %d}",
            **{"data-date": day.isoformat()},
            className="week-heading" + (" today" if today else ""),
        ))
        blocks = _blocks(day, segments, colors)
        if today:
            minutes = now.hour * 60 + now.minute
            blocks.append(html.Div(
                className="week-now",
                style={"top": f"{100 * minutes / 1440}%"},
                **{"aria-label": f"Current time {now:%H:%M}"},
            ))
        body.append(html.Div(
            blocks,
            className="week-day" + (" today" if today else ""),
            **{"data-date": day.isoformat()},
        ))

    return html.Div([
        html.Div(
            [html.Div(headers + body, className="week-grid")],
            className="week-scroll",
            tabIndex=0,
            role="region",
            **{"aria-label": "Weekly task calendar", "data-hour": int(max(0, initial_hour - 1))},
        ),
        html.Div(id="week-inspect", className="small mt-2", **{"aria-live": "polite"}),
        html.Div(
            ("No timed tasks in this period. " if not visible else "")
            + "Click to edit or add. Drag a block to move it, its edges to resize, or empty space to select. ← / → change weeks.",
            className="small text-muted mt-1",
        ),
    ], key=start.isoformat())

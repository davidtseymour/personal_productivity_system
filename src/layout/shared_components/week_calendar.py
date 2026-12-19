from datetime import date, datetime, timedelta

from dash import html
import pandas as pd

from src.helpers.general import fmt_h_m
from src.logic.pages.daily_summary_timeline import (
    _build_timeline_category_color_map,
    assign_tracks,
    compute_horizon_window,
    normalize_intervals,
)


def day_segments(tasks: pd.DataFrame, day: date) -> pd.DataFrame:
    """Only narrow blocks in a group of intersecting tasks."""
    segments, _ = assign_tracks(normalize_intervals(tasks, day))
    previous_end = segments["display_end"].cummax().shift()
    group = (segments["display_start"] >= previous_end).cumsum()
    segments["lanes"] = segments.groupby(group)["track"].transform("max") + 1
    return segments


def _blocks(day: date, segments: pd.DataFrame, colors: dict[str, str], *,
            window: tuple[float, float] | None = None) -> list[html.Button]:
    blocks = []
    first, last = window or (0, 1440)
    span = last - first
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
        if window:
            duration = fmt_h_m(row.display_duration_min).removesuffix(" 0m")
            label += f" · {duration}"
            position = {
                "left": f"{100 * (start - first) / span}%",
                "width": f"{100 * row.display_duration_min / span}%",
                "top": f"calc({row.track} * var(--lane) + 3px)",
            }
        else:
            width = 100 / row.lanes
            position = {
                "top": f"{100 * (start - first) / span}%",
                "height": f"{100 * row.display_duration_min / span}%",
                "left": f"{row.track * width}%",
                "width": f"{width}%",
            }
        blocks.append(html.Button(
            [
                html.Div(("Running · " if running else "") + activity, className="fw-semibold"),
                html.Div(duration if window else category),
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
            style={**position, "--category": colors.get(row.category.strip(), "#adb5bd")},
        ))
    return blocks


def day_timeline(day: date, tasks: pd.DataFrame, category_colors: dict[str, str], now: datetime) -> html.Div:
    """Use the original timeline bounds for the ruler, blocks and pointer gestures."""
    segments, tracks = assign_tracks(normalize_intervals(tasks, day))
    colors = _build_timeline_category_color_map(segments, category_colors=category_colors) if tracks else {}
    horizon = compute_horizon_window(segments, day)
    first = (horizon["start_at"] - pd.Timestamp(day)).total_seconds() / 60
    last = (horizon["end_at"] - pd.Timestamp(day)).total_seconds() / 60
    span = last - first
    blocks = _blocks(day, segments, colors, window=(first, last))
    ruler = html.Div([
        html.Span(f"{hour:02d}", style={"--tick": f"{(hour * 60 - first) / span:.6%}"})
        for hour in range(25) if first <= hour * 60 <= last
    ], className="day-ruler", **{"aria-hidden": "true"})
    minutes = now.hour * 60 + now.minute
    marker = []
    if day == now.date() and first <= minutes <= last:
        marker.append(html.Div(
            className="day-now",
            style={"left": f"{(minutes - first) / span:.6%}"},
            **{"aria-label": f"Current time {now:%H:%M}"},
        ))
    strip = html.Div(
        blocks + marker, className="day-strip",
        style={"--tracks": max(1, tracks), "--hour-width": f"{60 / span:.6%}",
               "--hour-offset": f"{-(first % 60) / span:.6%}"},
        **{"data-date": day.isoformat(), "data-first": first, "data-last": last},
    )
    legend = html.Div([
        html.Span(name, style={"--category": color}) for name, color in colors.items()
    ], className="day-key")
    return html.Div([
        html.Div(html.Div([ruler, strip], className="day-canvas"),
                 className="day-scroll", role="region", tabIndex=0,
                 **{"aria-label": f"Task timeline for {day:%A, %B %d}"}),
        html.Div([
            legend,
            html.Span("Click to edit or add. Drag to move, resize or select time." if blocks else
                      "No timed tasks. Click or drag to add one.", className="day-hint"),
            html.Span(className="day-detail", **{"aria-live": "polite"}),
        ], className="day-caption"),
    ], className="day-view")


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

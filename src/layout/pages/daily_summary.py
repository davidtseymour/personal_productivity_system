from datetime import date, datetime, timedelta

from dash import dcc, html
import dash_bootstrap_components as dbc
import pandas as pd

from src.data_access.current_task import load_current_task
from src.data_access.db import load_calendar_tasks
from src.helpers.general import fmt_h_m
from src.layout.pages.calendar import calendar_actions, calendar_dialogs
from src.layout.shared_components.components import date_cycler_row
from src.layout.shared_components.week_calendar import day_timeline
from src.logic.pages.category_colors import load_category_palette
from src.logic.pages.daily_summary import get_subcategory_df_for_date


def daily_summary_content(user_id: str, selected_date: str):
    combined = get_subcategory_df_for_date(user_id, selected_date)
    day = date.fromisoformat(selected_date)
    tasks = load_calendar_tasks(user_id, day, day + timedelta(days=1))
    for field in ("start_at", "end_at"):
        tasks[field] = pd.to_datetime(tasks[field], format="mixed", errors="coerce")
    now = datetime.now()
    running = load_current_task(user_id) if day <= now.date() else None
    if running:
        tasks.loc[len(tasks)] = {
            "task_id": -1, "category_id": running["category_id"], "category": running["category_name"],
            "subcategory": running["subcategory"], "activity": running["activity"],
            "start_at": datetime.fromtimestamp(running["started_epoch"]), "end_at": now,
        }
    colors = load_category_palette(user_id)
    refresh_running = running is not None and day == now.date()
    return daily_ranking(combined, colors), day_timeline(day, tasks, colors), not refresh_running


def create_daily_summary_page(user_id: str, selected_date: str | None = None) -> dbc.Container:
    selected_date = selected_date or date.today().isoformat()
    report, bar, paused = daily_summary_content(user_id, selected_date)
    ranking = html.Section(report, id="daily-ranking")
    timeline = html.Section([
        dbc.Row([
            dbc.Col(html.H6("Timeline", className="mb-0")),
            dbc.Col(html.Button([html.I(className="bi bi-zoom-in me-1"), "Zoom"], id="day-zoom",
                               type="button", className="btn btn-sm btn-outline-secondary", **{"aria-pressed": "false"}),
                    width="auto"),
            *calendar_actions(),
        ], className="g-2 align-items-center mb-2"),
        *calendar_dialogs(),
        dcc.Interval(id="day-minute", interval=60000, disabled=paused),
        html.Div(bar, id="day-timeline"),
    ])
    return dbc.Container([
        html.H5("Daily Summary"),
        html.Div([
            date_cycler_row(
                "daily-summary", selected_date,
                prev_name="prev-day", next_name="next-day",
                prev_tooltip="Go to previous day", next_tooltip="Go to next day",
                row_class="g-2 align-items-center",
            ),
        ], className="trend-controls"),
        html.Div([ranking, timeline], className="trend-panels"),
    ], fluid=True, className="p-0 trend-option")


def daily_ranking(combined: pd.DataFrame, colors: dict):
    groups = {}
    for row in combined.dropna(subset=["category"]).itertuples(index=False):
        items = groups.setdefault((row.category_id, row.category), {})
        label = row.subcategory.strip() or "Unassigned"
        items[label] = items.get(label, 0) + row.total_minutes
    if not groups:
        return html.Div("No entries for this day.", className="text-muted py-4")

    totals = {key: sum(items.values()) for key, items in groups.items()}
    total = sum(totals.values())
    peak = max(totals.values()) or 1

    def bar(minutes):
        return html.Span(html.Span(style={"width": f"{minutes / peak:.2%}"}), className="daily-length")

    panels = []
    for key in sorted(groups, key=lambda k: (-totals[k], k[1])):
        name = key[1]
        minutes = totals[key]
        heading = html.Div([
            html.Span(name), bar(minutes),
            html.Span(f"{minutes / total:.1%}" if total else "–", className="text-muted"),
            html.Strong(fmt_h_m(minutes)),
        ], className="daily-parent")
        details = [
            html.Li([html.Span(label), bar(value), html.Span(fmt_h_m(value))])
            for label, value in sorted(groups[key].items(), key=lambda item: (-item[1], item[0]))
        ]
        panels.append(html.Div([heading, html.Ul(details)], className="daily-group",
                               style={"--daily-color": colors.get(name, "#636EFA")}))
    return html.Div([
        html.H6(["Daily total",
                 html.Span(fmt_h_m(total), className="float-end")]),
        html.Div(panels, className="daily-groups"),
    ], className="daily-report")

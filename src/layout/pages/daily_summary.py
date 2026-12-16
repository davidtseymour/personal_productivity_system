from datetime import date

from dash import dcc, html
import dash_bootstrap_components as dbc
import pandas as pd

from src.data_access.daily_summary import load_timeline_tasks_for_date
from src.helpers.general import fmt_h_m
from src.layout.shared_components.components import date_cycler_row
from src.logic.pages.category_colors import load_category_palette
from src.logic.pages.daily_summary import get_subcategory_df_for_date
from src.logic.pages.daily_summary_timeline import build_timeline_figure


def daily_summary_content(user_id: str, selected_date: str):
    combined = get_subcategory_df_for_date(user_id, selected_date)
    tasks = load_timeline_tasks_for_date(user_id, selected_date)
    colors = load_category_palette(user_id)
    timeline = build_timeline_figure(tasks, selected_date, category_colors=colors)
    timeline.update_layout(legend_itemclick=False, legend_itemdoubleclick=False)
    if not timeline.data:
        timeline.update_layout(height=60)
    return daily_ranking(combined, colors), timeline


def create_daily_summary_page(user_id: str, selected_date: str | None = None) -> dbc.Container:
    selected_date = selected_date or date.today().isoformat()
    report, figure = daily_summary_content(user_id, selected_date)
    ranking = html.Section(report, id="daily-ranking")
    timeline = html.Section([
        html.H6("Timeline"),
        html.Div(dcc.Graph(
            id={"page": "daily-summary", "name": "timeline-graph", "type": "graph"},
            figure=figure, config={"displayModeBar": False}, className="daily-summary-timeline-graph",
        ), className="daily-summary-timeline-scroll"),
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

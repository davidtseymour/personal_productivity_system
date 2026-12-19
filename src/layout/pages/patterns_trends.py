from dash import dcc, html
import dash_bootstrap_components as dbc

from src.data_access.db import load_category_id_to_name
from src.layout.pages.trend_views import HEALTH_PERIODS, trend_panels
from src.logic.pages.category_colors import load_category_palette
from src.logic.pages.patterns_trends import get_task_summary_data, plot_ts


def create_trends_page(
    user_id: str, filters: dict | None = None,
) -> html.Div:
    # NOTE: These data fetches/figures are computed at layout creation time.
    # If load time becomes an issue, move into callbacks and/or cache results.
    colors = load_category_palette(user_id)
    category_dict = load_category_id_to_name(user_id)
    task_summary_agg, category_ts = get_task_summary_data(user_id)

    fig_ts = plot_ts(category_ts, category_dict, colors=colors)

    if not filters or filters.get("user") != user_id:
        filters = {}
    selected = filters.get("category")
    if selected not in {str(key) for key in category_dict}:
        selected = "all"
    return html.Div([
        dcc.Store(id="trend-source", data={
            "summary": task_summary_agg, "names": category_dict, "colors": colors,
            "series": [trace.name for trace in fig_ts.data],
        }),
        html.H5("Patterns & Trends"),
        html.Div([
            dbc.RadioItems(
                id="trend-period", value=filters.get("period", "1"),
                options=[{"label": label, "value": value} for label, value in [
                    ("Yesterday", "1"), ("7 days", "7"), ("14 days", "14"),
                    ("28 days", "28"), ("Last year", "365"), ("All time", "-1"),
                ]],
                className="trend-period", inputClassName="btn-check",
                labelClassName="btn btn-sm btn-outline-primary",
                labelCheckedClassName="active",
            ),
            html.Label([
                html.Span("Category", className="visually-hidden"),
                dbc.Select(id="trend-category", value=selected, size="sm",
                           options=[{"label": "All categories", "value": "all"}] +
                                   [{"label": name, "value": str(key)} for key, name in category_dict.items()]),
            ]),
        ], className="trend-controls"),
        trend_panels(fig_ts),
        html.Section([
            html.Div([
                html.H6("Daily metrics", className="mb-0"),
                dbc.RadioItems(
                    id="health-period", value=filters.get("health_period", "28"),
                    options=HEALTH_PERIODS,
                    className="trend-period", inputClassName="btn-check",
                    labelClassName="btn btn-sm btn-outline-primary", labelCheckedClassName="active",
                ),
            ], className="trend-controls"),
            html.Div(id="health-charts", className="health-charts"),
        ], className="border-top"),
    ], className="trend-option")

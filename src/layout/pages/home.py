from datetime import date

import dash_bootstrap_components as dbc
from dash import dcc, html

from src.data_access.db import get_daily_metrics_definitions
from src.data_access.screen_budget import home_settings, load_budget
from src.data_access.settings import fetch_user_categories_sort_order_rows
from src.helpers.general import fmt_h_m
from src.layout.pages.today_progress import progress_card
from src.layout.pages.trend_views import HEALTH_PERIODS, metric_chart
from src.logic.pages.category_colors import PLOTLY_COLORWAY, category_palette
from src.logic.pages.daily_metric import metric_specs_by_key
from src.logic.pages.patterns_trends import HEALTH_KEYS, metric_series, time_series


METRIC_PREFIX = "metric:"


QUICK_PERIODS = {"7": ("7D", "7 days"), "14": ("14D", "14 days"),
                 "1m": ("1M", "1 month"), "1y": ("1Y", "1 year")}
HOME_PERIODS = [{"label": label, "value": key} for key, (_, label) in QUICK_PERIODS.items()]
HOME_PERIODS.extend(option for option in HEALTH_PERIODS if option["value"] in ("28", "-1"))


def home_period(settings):
    period = settings.get("health_period", "28")
    return "1y" if period == "365" else period


def trend_buttons(index, period):
    buttons = [
        html.Button(short, id={"type": "home-range", "chart": index, "period": value},
                    type="button", n_clicks=0, title=label,
                    className="btn btn-outline-secondary" + (" active" if period == value else ""),
                    **{"aria-label": f"Show {label} on all Home charts", "aria-pressed": str(period == value).lower()})
        for value, (short, label) in QUICK_PERIODS.items()
    ]
    return html.Div(buttons, className="btn-group home-range", role="group", **{"aria-label": "Trend period"})


def visible_cards(settings):
    # Add new cards for older preferences while preserving saved switches.
    cards = [METRIC_PREFIX + key if key in HEALTH_KEYS else key
             for key in settings["cards"] if key != "links"]
    if "cards_version" not in settings and "productivity" not in cards:
        cards.append("productivity")
    if "health_period" not in settings:
        cards.extend(METRIC_PREFIX + key for key in HEALTH_KEYS)
    return cards


def duration(minutes):
    seconds = round(abs(minutes) * 60)
    whole, remainder = divmod(seconds, 60)
    value = fmt_h_m(whole) if whole or not remainder else ""
    if remainder:
        value = f"{value} {remainder}s".strip()
    return ("−" if minutes < 0 else "") + value


def budget_summary(history, settings):
    if not history:
        return html.P(f"Starts on {settings['start']}", className="text-muted")
    today = history[-1]
    notes = []
    if today.balance <= settings["warning"]:
        notes.append(dbc.Alert("Your balance is at or below your debt warning level.",
                               color="warning", className="small mt-3 mb-0 py-2"))
    if not settings["screen"]:
        notes.append(html.Div("No screen categories selected. Choose categories in Customize.",
                              className="text-secondary small mt-2"))
    return html.Div([
        html.Div("Balance", className="text-secondary small"),
        html.Div(duration(today.balance), className="fs-2 fw-semibold mb-3"),
        dbc.Row([
            dbc.Col([html.Div(label, className="text-secondary small"), html.Strong(duration(value))])
            for label, value in [("Credited activity", today.productive), ("Earned today", today.earned),
                                 ("Used today", today.used)]
        ], className="g-2 border-top pt-2"),
        *notes,
    ])


def metric_specs(user_id):
    return metric_specs_by_key(get_daily_metrics_definitions(user_id))


def settings_fields(settings, categories, specs):
    options = [{"label": c["category_name"], "value": c["category_id"]} for c in categories]
    card_options = [{"label": "Screen budget", "value": "budget"},
                    {"label": "Today’s Progress", "value": "progress"},
                    {"label": "Productivity score", "value": "productivity"}]
    card_options.extend({"label": spec["display_name"] or key, "value": METRIC_PREFIX + key}
                        for key, spec in specs.items())
    available = {option["value"] for option in card_options}
    return [
        html.H6("Visible cards"),
        dbc.Checklist(id="home-cards", options=card_options,
                      value=[key for key in visible_cards(settings) if key in available],
                      switch=True, className="home-card-options"),
        html.H6("Category cards", className="mt-3"),
        dbc.Checklist(id="home-category_cards", options=options,
                      value=[c["category_id"] for c in categories
                             if c["category_id"] in settings.get("category_cards", [])],
                      switch=True, className="home-card-options"),
        dbc.Label("Trend period", html_for="home-health_period", className="small mt-3"),
        dbc.Select(id="home-health_period", options=HOME_PERIODS, value=home_period(settings)),
        html.H6("Screen budget", className="mt-4"),
        dbc.Row([
            dbc.Col([
                dbc.Label(label, html_for=f"home-{key}", className="small"),
                dbc.Input(id=f"home-{key}", type="date" if key == "start" else "number",
                          value=settings[key]),
            ], sm=6)
            for key, label in [("start", "Start date"), ("opening", "Starting balance (min)"),
                               ("cap", "Positive cap (min)"), ("warning", "Debt warning (min)"),
                               ("ratio", "Activity minutes per screen minute")]
        ], className="g-2"),
        *[html.Div([
            dbc.Label(label, html_for=f"home-{key}", className="small"),
            dcc.Dropdown(id=f"home-{key}", options=options, multi=True, value=settings[key],
                         placeholder="No categories"),
        ], className="mt-3") for key, label in [("productive", "Earn credit"), ("screen", "Count as screen time")]],
        html.P("Changes recalculate all days from the start date. Unselected categories have no effect.",
               className="text-secondary small mt-3 mb-0"),
    ]


def home_cards(user_id, settings, today, specs=None, categories=None):
    cards = []
    if "budget" in settings["cards"]:
        history = load_budget(user_id, settings, today)
        cards.append(dbc.Card(dbc.CardBody([
            html.H6([html.I(className="bi bi-display me-2"), "Screen budget"], className="mb-3"),
            budget_summary(history, settings),
        ])))
    if "progress" in settings["cards"]:
        cards.append(progress_card(user_id, today))
    cards.extend(trend_cards(user_id, settings, today, specs, categories))
    return cards or [html.P("Choose cards in Customize.", className="text-muted")]


def trend_cards(user_id, settings, today, specs=None, categories=None):
    visible = visible_cards(settings)
    period = home_period(settings)
    charts = []
    selected_ids = settings.get("category_cards", [])
    if "productivity" in visible or selected_ids:
        data = time_series(user_id, period, today, selected_ids)
        if "productivity" in visible:
            charts.append(metric_chart(data, "productivity", "Productivity score", " h", "#16816c",
                                       average_format=".2f", smoothed_only=True))
        if selected_ids:
            if categories is None:
                categories = fetch_user_categories_sort_order_rows(user_id)
            colors = category_palette(categories)
            for category in categories:
                category_id = category["category_id"]
                if category_id in selected_ids:
                    name = category["category_name"].strip()
                    charts.append(metric_chart(data, f"category_{category_id}", name, " h", colors[name],
                                               average_format=".2f", smoothed_only=True))
    if any(key.startswith(METRIC_PREFIX) for key in visible):
        if specs is None:
            specs = metric_specs(user_id)
        selected = {key: spec for key, spec in specs.items() if METRIC_PREFIX + key in visible}
        series = metric_series(user_id, period, today, selected) if selected else {}
        for index, (key, spec) in enumerate(specs.items()):
            if key not in selected:
                continue
            unit = "h" if spec["is_duration"] else (spec["unit"] or "").strip()
            charts.append(metric_chart(
                series[key], key, spec["display_name"] or key, f" {unit}" if unit else "",
                PLOTLY_COLORWAY[index % len(PLOTLY_COLORWAY)],
                average_format=".2f" if spec["is_duration"] else ".1f", smoothed_only=True,
            ))
    cards = []
    for index, chart in enumerate(charts):
        title, *content = chart.children
        if period not in QUICK_PERIODS:
            title.children = [title.children, html.Small(" · 28 days" if period == "28" else " · All time",
                                                        className="text-muted fw-normal")]
        header = html.Div([title, trend_buttons(index, period)],
                          className="d-flex align-items-center justify-content-between flex-wrap gap-1 mb-1")
        cards.append(dbc.Card(dbc.CardBody([header, *content], className="d-flex flex-column pb-2")))
    return cards


def create_home_page(user_id):
    if not user_id:
        return html.P("Select a user to view Home.")
    today = date.today()
    categories = fetch_user_categories_sort_order_rows(user_id)
    settings = home_settings(user_id, categories, today)
    specs = metric_specs(user_id)
    return html.Div([
        html.Div([
            html.H5("Home", className="mb-0"),
            dbc.Button([html.I(className="bi bi-sliders me-2"), "Customize"], id="home-customize",
                       color="secondary", outline=True, size="sm"),
        ], className="d-flex justify-content-between align-items-center mb-3"),
        dcc.Store(id="home-owner", data=user_id),
        dcc.Store(id="home-settings-saved"),
        dcc.Store(id="home-today", data=today.isoformat()),
        dcc.Interval(id="home-clock", interval=60000),
        html.Div(home_cards(user_id, settings, today, specs, categories), id="home-content", className="d-grid gap-3",
                 style={"gridTemplateColumns": "repeat(auto-fit, minmax(min(100%, 26rem), 1fr))",
                        "gridAutoRows": "1fr", "gridAutoFlow": "row dense"}),
        dbc.Modal([
            dbc.ModalHeader(dbc.ModalTitle("Customize Home"), close_button=False),
            dbc.ModalBody([
                html.Div(settings_fields(settings, categories, specs), id="home-fields"),
                html.Div(id="home-error", className="text-danger small mt-2", role="alert"),
            ]),
            dbc.ModalFooter([
                dbc.Button("Cancel", id="home-cancel", color="secondary", outline=True),
                dbc.Button("Save", id="home-save"),
            ]),
        ], id="home-modal", size="lg", scrollable=True, centered=True),
    ])

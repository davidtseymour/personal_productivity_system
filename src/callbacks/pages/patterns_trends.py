from datetime import date

from dash import ALL, Dash, Input, Output, Patch, State, ctx
from dash.exceptions import PreventUpdate

from src.layout.pages.trend_views import health_charts, render_summary
from src.logic.pages.patterns_trends import health_series


def register_trends_callbacks(app: Dash) -> None:
    @app.callback(
        Output("trend-summary", "children"),
        Input("trend-period", "value"),
        Input("trend-category", "value"),
        Input("trend-source", "data"),
    )
    def update_summary(period, category, source):
        return render_summary(
            source["summary"].get(str(period), {}), source["names"],
            None if category == "all" else category, source["colors"],
        )

    @app.callback(
        Output("trend-filters", "data"),
        Input("trend-period", "value"),
        Input("trend-category", "value"),
        Input("health-period", "value"),
        State("user-id", "data"),
    )
    def remember_filters(period, category, health_period, user_id):
        return {"period": period, "category": category, "health_period": health_period, "user": user_id}

    @app.callback(
        Output("health-charts", "children"),
        Input("health-period", "value"),
        State("user-id", "data"),
    )
    def update_health(period, user_id):
        return health_charts(health_series(user_id, period, date.today()))

    @app.callback(
        Output("trend-category", "value"),
        Input({"type": "trend-focus", "category": ALL}, "n_clicks"),
        Input("trend-clear", "n_clicks"),
        prevent_initial_call=True,
    )
    def focus_category(clicks, clear):
        if ctx.triggered_id == "trend-clear" and clear:
            return "all"
        if isinstance(ctx.triggered_id, dict) and any(clicks):
            return ctx.triggered_id["category"]
        raise PreventUpdate

    @app.callback(
        Output("trend-chart", "figure"),
        Output("trend-clear", "hidden"),
        Output("trend-chart-note", "children"),
        Input("trend-category", "value"),
        Input("trend-source", "data"),
    )
    def update_history(category, source):
        patch = Patch()
        selected = source["names"].get(str(category))
        for index, name in enumerate(source["series"]):
            active = selected and name.strip() == selected.strip()
            patch["data"][index]["opacity"] = 1 if not selected or active else .16
            patch["data"][index]["line"]["width"] = 3 if active else 2
        return patch, not selected, f"{selected or 'All categories'} · Smoothed 7-day average"

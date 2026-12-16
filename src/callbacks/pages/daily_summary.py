from datetime import date, timedelta

from dash import ALL, Dash, Input, Output, State, ctx
from dash.exceptions import PreventUpdate

from src.layout.pages.daily_summary import daily_summary_content


def _should_skip_last_update(
    last_update: dict | None,
    selected_date: str,
    user_id: str,
    triggered_id: dict | str | None,
) -> bool:
    if triggered_id != "last-update":
        return False
    if not isinstance(last_update, dict):
        return False

    event_user = last_update.get("user_id")
    event_date = last_update.get("date")

    if event_user and event_user != user_id:
        return True
    if event_date and event_date != selected_date:
        return True
    return False


def register_daily_summary_callbacks(app: Dash) -> None:
    page = "daily-summary"

    @app.callback(
        Output({"page": page, "name": "date", "type": "date-input"}, "value"),
        Input({"page": page, "name": "prev-day", "type": "button"}, "n_clicks"),
        Input({"page": page, "name": "next-day", "type": "button"}, "n_clicks"),
        State({"page": page, "name": "date", "type": "date-input"}, "value"),
        prevent_initial_call=True,
    )
    def cycle_daily_summary_date(_prev_clicks, _next_clicks, selected_date):
        triggered = ctx.triggered_id
        if not isinstance(triggered, dict):
            raise PreventUpdate

        try:
            base_date = date.fromisoformat(selected_date) if selected_date else date.today()
        except (TypeError, ValueError):
            base_date = date.today()

        source_name = triggered.get("name")
        if source_name == "prev-day":
            return (base_date - timedelta(days=1)).isoformat()
        if source_name == "next-day":
            return (base_date + timedelta(days=1)).isoformat()

        raise PreventUpdate

    # Navigation can remove the picker while Dash resolves pending callbacks.
    # ALL permits zero matches during teardown and one while the page is mounted.
    dates = Input({"page": page, "name": ALL, "type": "date-input"}, "value")

    @app.callback(
        Output("daily-ranking", "children"),
        Output("day-timeline", "children"),
        Output("day-minute", "disabled"),
        dates,
        Input("user-id", "data"),
        Input("last-update", "data"),
        Input("timer-edit-saved", "data"),
        Input("day-minute", "n_intervals"),
        prevent_initial_call=True,
    )
    def update_daily_summary(date_values, user_id, last_update, _edit=None, _tick=None):
        if not user_id or not date_values or not date_values[0]:
            raise PreventUpdate
        selected_date = date_values[0]
        if _should_skip_last_update(last_update, selected_date, user_id, ctx.triggered_id):
            raise PreventUpdate

        return daily_summary_content(user_id, selected_date)

    # The date store outlives the page. Only the page's date input should trigger it.
    @app.callback(
        Output("daily-summary-date", "data"),
        dates,
        State("user-id", "data"),
        prevent_initial_call=True,
    )
    def remember_daily_date(date_values, user_id):
        if not user_id or not date_values or not date_values[0]:
            raise PreventUpdate
        return {"user": user_id, "date": date_values[0]}

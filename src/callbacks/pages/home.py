from datetime import date, datetime

from dash import ALL, Dash, Input, Output, Patch, State, ctx, no_update
from dash.exceptions import PreventUpdate

from src.data_access.screen_budget import home_settings, save_settings
from src.data_access.settings import fetch_user_categories_sort_order_rows
from src.layout.pages.today_progress import progress_body
from src.logic.pages.today_progress import load_progress
from src.layout.pages.home import (
    QUICK_PERIODS, home_cards, home_period, metric_specs, settings_fields, trend_cards, visible_cards,
)


def register_home_callbacks(app: Dash):
    fields = ("cards", "category_cards", "health_period", "start", "opening", "cap", "warning", "ratio", "productive", "screen")

    @app.callback(
        Output("home-modal", "is_open"), Output("home-fields", "children"),
        Output("home-error", "children"), Output("home-settings-saved", "data"),
        Input("home-customize", "n_clicks"), Input("home-cancel", "n_clicks"), Input("home-save", "n_clicks"),
        State("home-owner", "data"), State("user-id", "data"),
        *[State(f"home-{key}", "value") for key in fields],
        prevent_initial_call=True,
    )
    def customize(open_clicks, cancel, save, owner, user_id, *values):
        if owner != user_id:
            raise PreventUpdate
        if ctx.triggered_id == "home-cancel":
            return False, no_update, "", no_update
        categories = fetch_user_categories_sort_order_rows(user_id)
        if ctx.triggered_id == "home-customize":
            settings = home_settings(user_id, categories, date.today())
            return True, settings_fields(settings, categories, metric_specs(user_id)), "", no_update
        settings = dict(zip(fields, values))
        for key in ("productive", "screen", "cards", "category_cards"):
            settings[key] = settings[key] or []
        try:
            save_settings(user_id, settings, categories)
        except ValueError as error:
            return True, no_update, str(error), no_update
        return False, no_update, "", datetime.now().isoformat()

    @app.callback(
        Output("progress-caption", "children"), Output("progress-body", "children"),
        Input("progress-view", "value"),
        Input("home-clock", "n_intervals"),
        Input("timer-edit-saved", "data"),
        State("home-owner", "data"), State("user-id", "data"),
    )
    def refresh_progress(view, ticks, edited, owner, user_id):
        if not user_id or user_id != owner:
            raise PreventUpdate
        now = datetime.now()
        weekly = view == "week"
        rows, count = load_progress(user_id, now, weekly=weekly)
        return progress_body(rows, count, now, fetch_user_categories_sort_order_rows(user_id), weekly)

    @app.callback(
        Output("home-content", "children"), Output("home-today", "data"),
        Input("home-settings-saved", "data"),
        Input("last-update", "data"), Input("update-summary-tasks", "n_clicks"),
        Input("home-clock", "n_intervals"),
        Input({"type": "home-range", "chart": ALL, "period": ALL}, "n_clicks"),
        State("home-today", "data"), State("home-owner", "data"), State("user-id", "data"),
        prevent_initial_call=True,
    )
    def refresh(settings_saved, update, refresh_clicks, ticks, clicks, shown, owner, user_id):
        today = date.today()
        if owner != user_id or (ctx.triggered_id == "home-clock" and shown == today.isoformat()):
            raise PreventUpdate
        trigger = ctx.triggered_id
        if isinstance(trigger, dict) and not any(clicks):
            raise PreventUpdate
        categories = fetch_user_categories_sort_order_rows(user_id)
        settings = home_settings(user_id, categories, today)
        if isinstance(trigger, dict):
            period = trigger["period"]
            if period not in QUICK_PERIODS or period == home_period(settings):
                raise PreventUpdate
            settings.update(cards=visible_cards(settings), health_period=period)
            save_settings(user_id, settings, categories)
            # Only replace the trend cards to leave the budget untouched.
            patch = Patch()
            offset = sum(key in settings["cards"] for key in ("budget", "progress"))
            for index, card in enumerate(trend_cards(user_id, settings, today, categories=categories), offset):
                patch[index] = card
            return patch, no_update
        return home_cards(user_id, settings, today, categories=categories), today.isoformat()

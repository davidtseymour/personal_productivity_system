from datetime import datetime
import logging
from time import time

from dash import ALL, Dash, Input, Output, State, ctx, no_update
from dash.exceptions import PreventUpdate
from sqlalchemy.exc import SQLAlchemyError

from src.data_access.current_task import finish_current_task, load_current_task, update_current_task
from src.helpers.general import combine_datetime
from src.helpers.update_events import build_update_event
from src.layout.navigation import sidebar_task_details
from src.layout.pages.log_time import current_task_editor


def register_current_task_callbacks(app: Dash) -> None:
    @app.callback(
        Output("current-task", "data"),
        Output("current-task-details", "children"),
        Output("current-task-card", "style"),
        Output("current-task-clock", "disabled"),
        Input("user-id", "data"),
        Input("last-update-log-time", "data"),
        Input("last-update-timer", "data"),
        Input("update-summary-tasks", "n_clicks"),
        Input("timer-edit-saved", "data"),
        Input("last-update-calendar", "data"),
    )
    def refresh_timer(user_id, _log_event, _timer_event, _refresh, _edited=None, _calendar=None):
        task = load_current_task(user_id) if user_id else None
        if not task:
            return None, [], {"display": "none"}, True
        started = datetime.fromtimestamp(task["started_epoch"])
        time_format = "%I:%M %p" if started.date() == datetime.now().date() else "%b %d, %I:%M %p"
        details = sidebar_task_details(
            started.strftime(time_format) + " – Now", task["category_name"], task["subcategory"], task["activity"]
        )
        timer = {"token": task["token"], "started_epoch": task["started_epoch"]}
        return timer, details, {"display": "block"}, False

    @app.callback(
        Output("current-task-elapsed", "children"),
        Input("current-task-clock", "n_intervals"),
        Input("current-task", "data"),
    )
    def display_elapsed(_tick, task):
        # Recompute from the stored start so delayed ticks never cause drift.
        if not task:
            return ""
        seconds = max(0, int(time() - task["started_epoch"]))
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    @app.callback(
        Output({"page": ALL, "name": "start-task", "type": "button"}, "disabled"),
        Input("current-task", "data"),
    )
    def disable_start(task):
        # The Log Time button is absent while other pages use the sidebar.
        return [bool(task) for _ in ctx.outputs_list]

    @app.callback(
        Output("discard-confirm-modal", "is_open"),
        Output("pending-discard-token", "data"),
        Input("current-task-discard", "n_clicks"),
        Input("cancel-discard", "n_clicks"),
        Input("confirm-discard", "n_clicks"),
        Input("current-task", "data"),
        prevent_initial_call=True,
    )
    def toggle_discard(open_clicks, _cancel, _confirm, task):
        if ctx.triggered_id == "current-task-discard" and open_clicks and task:
            return True, task["token"]
        return False, None

    @app.callback(
        Output("timer-edit-modal", "is_open"),
        Output("timer-edit-modal", "children"),
        Input("current-task-edit", "n_clicks"),
        Input("timer-edit-saved", "data"),
        Input("user-id", "data"),
        State("current-task", "data"),
        prevent_initial_call=True,
    )
    def open_editor(clicks, _saved, user_id, timer):
        if ctx.triggered_id != "current-task-edit" or not clicks or not timer or not user_id:
            return False, []
        task = load_current_task(user_id)
        if not task or task["token"] != timer["token"]:
            return False, []
        return True, current_task_editor(user_id, task)

    field = {"page": "timer-edit", "group": "task-input"}

    @app.callback(
        Output("timer-edit-saved", "data"),
        Output("timer-edit-error", "children"),
        Output("timer-edit-modal", "is_open", allow_duplicate=True),
        Input("timer-edit-save", "n_clicks"),
        Input("timer-edit-cancel", "n_clicks"),
        State("timer-edit-original", "data"),
        State("timer-edit-date", "value"),
        State("timer-edit-time", "value"),
        State({**field, "name": "task-category", "type": "dropdown"}, "value"),
        State({**field, "name": "task-subcategory", "type": "input"}, "value"),
        State({**field, "name": "task-activity", "type": "input"}, "value"),
        State({**field, "name": "task-notes", "type": "textarea"}, "value"),
        State("user-id", "data"),
        prevent_initial_call=True,
    )
    def save_editor(save, cancel, original, day, clock, category, subcategory, activity, notes, user_id):
        if ctx.triggered_id == "timer-edit-cancel" and cancel:
            return no_update, "", False
        if not save or not original or not user_id:
            raise PreventUpdate
        started = combine_datetime(day, clock)
        if not started:
            return no_update, "Enter a valid start date and time.", no_update
        if started.isoformat(timespec="minutes") == original["start"]:
            started = None
        try:
            update_current_task(user_id, original["token"], category, subcategory, activity, notes, started)
        except ValueError as exc:
            return no_update, str(exc), no_update
        except SQLAlchemyError:
            logging.exception("Unable to edit current task")
            return no_update, "Could not save changes. Try again.", no_update
        return build_update_event(event_type="update", entity="task", user_id=user_id), "", no_update

    feedback = {"page": "nav", "type": "toast", "name": "current-task"}

    @app.callback(
        Output("last-update-timer", "data"),
        Output(feedback, "children"),
        Output(feedback, "icon"),
        Output(feedback, "is_open"),
        Input("current-task-stop", "n_clicks"),
        Input("confirm-discard", "n_clicks"),
        State("pending-discard-token", "data"),
        State("current-task", "data"),
        State("user-id", "data"),
        prevent_initial_call=True,
    )
    def finish_timer(stop, discard, pending_token, task, user_id):
        if not user_id or not task or not (stop or discard):
            raise PreventUpdate
        remove = ctx.triggered_id == "confirm-discard"
        if remove and (not discard or pending_token != task["token"]):
            raise PreventUpdate
        try:
            started = finish_current_task(user_id, task["token"], datetime.now(), discard=remove)
        except SQLAlchemyError:
            logging.exception("Unable to finish current task")
            return no_update, "Could not save. Refresh the sidebar and try again.", "danger", True
        except ValueError as exc:
            return build_update_event(event_type="refresh", entity="task", user_id=user_id), str(exc), "warning", True
        event = build_update_event(
            event_type="discard" if remove else "create", entity="task", user_id=user_id, date=started
        )
        return event, "Timer discarded" if remove else "Task saved", "success", True

from datetime import datetime, timedelta
import logging

from dash import ALL, ClientsideFunction, Dash, Input, Output, State, ctx, html, no_update
from dash.exceptions import PreventUpdate
import pandas as pd
from sqlalchemy.exc import SQLAlchemyError

from src.data_access.current_task import start_current_task
from src.data_access.db import insert_task, load_quick_log_tasks, load_task_suggestion_counts
from src.helpers.general import (
    combine_datetime,
    determine_missing_times,
    get_category_from_id,
    get_category_id_list,
    is_valid_date,
)
from src.helpers.update_events import build_update_event
from src.layout.pages.log_time import quick_log_buttons
from src.layout.toasts import hide_toast, toast, update_toast
from src.logic.pages.category_colors import load_category_palette
from src.logic.pages.log_time import rank_task_suggestions, validate_task_fields


def _parse_nonnegative_int(raw: str | None) -> int | None:
    if raw in (None, ""):
        return None
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def _normalize_duration_parts(hours_raw: str | None, minutes_raw: str | None) -> tuple[str, str] | None:
    """
    If minutes overflow (>= 60), carry into hours and return normalized string values.
    Returns None when no normalization should be applied.
    """
    minutes_val = _parse_nonnegative_int(minutes_raw)
    if minutes_val is None or minutes_val < 60:
        return None

    hours_val = _parse_nonnegative_int(hours_raw)
    if hours_raw not in (None, "") and hours_val is None:
        return None

    total_minutes = (hours_val or 0) * 60 + minutes_val
    norm_hours = total_minutes // 60
    norm_minutes = total_minutes % 60

    return str(norm_hours), f"{norm_minutes:02d}"


def _register_task_suggestions(app: Dash, page: str) -> None:
    field = {"page": page, "group": "task-input"}

    @app.callback(
        Output(f"{page}-subcategory-suggestions", "children"),
        Output(f"{page}-activity-options", "data"),
        Input({**field, "name": "task-category", "type": "dropdown"}, "value"),
        Input("user-id", "data"),
    )
    def suggest_subcategories(category_id, user_id):
        if not user_id or category_id in (None, ""):
            return [], {}
        rows = load_task_suggestion_counts(user_id, int(category_id))
        labels, activities = rank_task_suggestions(rows)
        return [html.Option(value=label) for label in labels], activities

    # Filter locally so typing a subcategory never triggers a database or server request here.
    app.clientside_callback(
        ClientsideFunction(namespace="taskSuggestions", function_name="activities"),
        Output(f"{page}-activity-suggestions", "children"),
        Input({**field, "name": "task-subcategory", "type": "input"}, "value"),
        Input(f"{page}-activity-options", "data"),
    )


def _register_quick_log(app: Dash, page: str, store: str) -> None:
    group = "task-input"
    category_field = {"page": page, "group": group, "name": "task-category", "type": "dropdown"}
    subcategory_field = {"page": page, "group": group, "name": "task-subcategory", "type": "input"}
    activity_field = {"page": page, "group": group, "name": "task-activity", "type": "input"}

    @app.callback(
        Output(category_field, "value", allow_duplicate=True),
        Output(subcategory_field, "value", allow_duplicate=True),
        Output(activity_field, "value", allow_duplicate=True),
        Input({"page": page, "type": "quick-log", "index": ALL}, "n_clicks"),
        State(store, "data"),
        prevent_initial_call=True,
    )
    def fill_quick_log(clicks, tasks):
        # Dash also fires when the list of buttons is rebuilt.
        triggered = ctx.triggered_id
        if not isinstance(triggered, dict) or not tasks:
            raise PreventUpdate
        index = triggered["index"]
        if not 0 <= index < min(len(clicks), len(tasks)) or not clicks[index]:
            raise PreventUpdate
        task = tasks[index]
        return task["category_id"], task["subcategory"], task["activity"]


def register_log_time_callbacks(app: Dash) -> None:
    page = "log-time"
    group = "task-input"
    _register_task_suggestions(app, page)
    _register_task_suggestions(app, "edit-modal")
    _register_task_suggestions(app, "timer-edit")
    _register_task_suggestions(app, "calendar-task")

    _register_quick_log(app, page, "quick-log-tasks")
    _register_quick_log(app, "calendar-task", "calendar-presets")

    @app.callback(
        Output("quick-log-buttons", "children"),
        Output("quick-log-tasks", "data"),
        Input("user-id", "data"),
        Input("task-nav-update-store", "data"),
    )
    def refresh_quick_log(user_id, _task_update):
        tasks = load_quick_log_tasks(user_id) if user_id else []
        if not tasks:
            return [], []
        return quick_log_buttons(tasks, colors=load_category_palette(user_id))

    # ---------- Handle form submission: update toast + clear fields ----------
    @app.callback(
        [
            # Toast outputs
            Output({"page": page, "name": "save-task", "type": "toast"}, "is_open"),
            Output({"page": page, "name": "save-task", "type": "toast"}, "children"),
            Output({"page": page, "name": "save-task", "type": "toast"}, "icon"),

            # Form field outputs
            Output({"page": page, "group": group, "name": "end-date", "type": "input"}, "value"),
            Output({"page": page, "group": group, "name": "end-time", "type": "input"}, "value"),
            Output({"page": page, "group": group, "name": "duration-hours", "type": "input"}, "value"),
            Output({"page": page, "group": group, "name": "duration-minutes", "type": "input"}, "value"),
            Output({"page": page, "group": group, "name": "start-date", "type": "input"}, "value"),
            Output({"page": page, "group": group, "name": "start-time", "type": "input"}, "value"),
            Output({"page": page, "group": group, "name": "task-category", "type": "dropdown"}, "value"),
            Output({"page": page, "group": group, "name": "task-subcategory", "type": "input"}, "value"),
            Output({"page": page, "group": group, "name": "task-activity", "type": "input"}, "value"),
            Output({"page": page, "group": group, "name": "task-notes", "type": "textarea"}, "value"),
            Output("last-update-log-time", "data"),
        ],
        [
            Input({"page": page, "name": "save-task", "type": "button"}, "n_clicks"),
            Input({"page": page, "name": "start-task", "type": "button"}, "n_clicks"),
            Input({"page": page, "name": "clear-task", "type": "button"}, "n_clicks"),
            Input({"page": page, "group": group, "name": "start-date", "type": "input"}, "value"),
            Input({"page": page, "group": group, "name": "duration-hours", "type": "input"}, "value"),
            Input({"page": page, "group": group, "name": "duration-minutes", "type": "input"}, "value"),
            State({"page": page, "group": group, "name": "start-time", "type": "input"}, "value"),
            State({"page": page, "group": group, "name": "end-date", "type": "input"}, "value"),
            State({"page": page, "group": group, "name": "end-time", "type": "input"}, "value"),
            State({"page": page, "group": group, "name": "task-category", "type": "dropdown"}, "value"),
            State({"page": page, "group": group, "name": "task-subcategory", "type": "input"}, "value"),
            State({"page": page, "group": group, "name": "task-activity", "type": "input"}, "value"),
            State({"page": page, "group": group, "name": "task-notes", "type": "textarea"}, "value"),
            State("user-id","data")
        ],
        prevent_initial_call=True,
    )
    def handle_form_submission(
        nclicks_save,
        nclicks_start,
        nclicks_clear,
        start_date,
        hours,
        minutes,
        start_time,
        end_date,
        end_time,
        category_id,
        subcategory,
        activity,
        notes,
        user_id,
    ):
        # Todo: Implement convert to dictionary as passthrough
        # form_values = {'start_date': start_date, 'start_time': start_time, 'end_date': end_date, 'end_time': end_time,
        #               'hours': hours, 'minutes': minutes, 'category_id': category_id, 'subcategory': subcategory,
        #               'activity': activity, 'notes': notes}


        # Identify which button was clicked
        triggered = ctx.triggered_id
        if not triggered:
            raise PreventUpdate

        if isinstance(triggered, dict):
            source_name = triggered.get("name")
        else:
            source_name = str(triggered)

        if source_name == "start-date":
            if not is_valid_date(start_date):
                raise PreventUpdate

            new_end_date = start_date
            if start_time and end_time and start_time > end_time:
                start_day = datetime.strptime(start_date, "%Y-%m-%d")
                new_end_date = (start_day + timedelta(days=1)).strftime("%Y-%m-%d")

            return (
                no_update,
                no_update,
                no_update,
                new_end_date,
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
            )

        if source_name in {"duration-hours", "duration-minutes"}:
            normalized_duration = _normalize_duration_parts(hours, minutes)
            if normalized_duration is None:
                raise PreventUpdate

            normalized_hours, normalized_minutes = normalized_duration
            return (
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                normalized_hours,
                normalized_minutes,
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
                no_update,
            )

        if source_name not in {"save-task", "start-task", "clear-task"}:
            raise PreventUpdate

        # Default toast values
        toast_type = "LOG_TIME_SAVED"
        toast_return = update_toast(toast(toast_type))
        update_event = no_update

        if source_name == "start-task":
            if not nclicks_start or not user_id:
                raise PreventUpdate
            now = datetime.now()
            started = combine_datetime(start_date, start_time) if start_time else now
            try:
                if not category_id or not (subcategory or "").strip() or not (activity or "").strip():
                    raise ValueError("Choose a category and enter a subcategory and activity.")
                if end_time or hours or minutes:
                    raise ValueError("Clear the end time and duration before starting a timer.")
                if not started or started > now:
                    raise ValueError("Enter a valid start date and time no later than now.")
                start_current_task(user_id, int(category_id), subcategory.strip(), activity.strip(), notes, started)
            except ValueError as exc:
                return True, str(exc), "warning", *(no_update,) * 11
            except SQLAlchemyError:
                logging.exception("Unable to start current task")
                return True, "Could not start the timer. Check the database connection.", "danger", *(no_update,) * 11
            toast_return = True, "Task started", "success"
            update_event = build_update_event(event_type="start", entity="task", user_id=user_id, date=started)

        elif source_name == "save-task":

            # --- 1. Run field-level validation ---
            invalid_flags = validate_task_fields(
                start_date, start_time, end_date, end_time, hours, minutes,include_placeholders=False
            )
            has_field_error = any(invalid_flags)

            # --- 2. Time / inference checks (only if basic validation passed) ---
            has_time_error = False
            if not has_field_error:
                duration_min, start_at, end_at = determine_missing_times(
                    start_date, start_time, end_date, end_time, hours, minutes
                )

                # Guard against None before numeric comparison
                if (
                        duration_min is None
                        or duration_min <= 0
                        or start_at is None
                        or end_at is None
                ):
                    has_time_error = True

            try:
                category_id_int = int(category_id) if category_id is not None else None
            except (TypeError, ValueError):
                category_id_int = None

            # Validate cateogory error
            category_id_list = get_category_id_list(user_id)

            has_category_error = (
                    category_id_int is None
                    or category_id_int not in category_id_list
                    or not subcategory or not subcategory.strip()
                    or not activity or not activity.strip()
            )

            # --- 3. Handle error cases (separate branches for future customization) ---
            if has_field_error or has_time_error or has_category_error:
                if has_field_error:
                    toast_type = "VALIDATION_ERROR"
                elif has_time_error:
                    toast_type = "TIME_CONSISTENCY_ERROR"
                elif has_category_error:
                    toast_type = "CATEGORY_ERROR"

                display_t = toast(toast_type)

                return *update_toast(display_t), *(no_update,) * 10, no_update

            category = get_category_from_id(user_id, category_id_int)

            row_dict = {

                "date": pd.to_datetime(start_at).date(),
                "category": category,
                "category_id": category_id_int,
                "subcategory": subcategory,
                "activity": activity,
                "start_at": start_at,
                "end_at": end_at,
                "duration_min": int(duration_min),
                "notes": notes,
                "user_id":user_id,
            }

            insert_task(row_dict)
            update_event = build_update_event(
                event_type="create",
                entity="task",
                user_id=user_id,
                date=row_dict["date"].isoformat(),
            )


        elif source_name == "clear-task":
            toast_return = hide_toast()

        if is_valid_date(end_date) and source_name == "save-task":
            new_date = end_date
        else:
            new_date = datetime.now().strftime("%Y-%m-%d")

        cleared_values = (
            new_date,  # end-date
            "",  # end-time
            "",  # duration-hours
            "",  # duration-minutes
            new_date,  # start-date
            "",  # start-time
            "",  # category
            "",  # subcategory
            "",  # activity
            "",  # notes
        )

        return (*toast_return, *cleared_values, update_event)

    # ---------- Validation callback ----------
    @app.callback(
        [
            # invalid flags
            Output({"page": page, "group": group, "name": "start-date", "type": "input"}, "invalid"),
            Output({"page": page, "group": group, "name": "start-time", "type": "input"}, "invalid"),
            Output({"page": page, "group": group, "name": "end-date", "type": "input"}, "invalid"),
            Output({"page": page, "group": group, "name": "end-time", "type": "input"}, "invalid"),
            Output({"page": page, "group": group, "name": "duration-hours", "type": "input"}, "invalid"),
            Output({"page": page, "group": group, "name": "duration-minutes", "type": "input"}, "invalid"),

            # purely cosmetic warning surfaces
            Output({"page": page, "group": group, "name": "duration-hours", "type": "input"}, "className"),
            Output({"page": page, "group": group, "name": "duration-minutes", "type": "input"}, "className"),
            Output({"page": page, "name": "duration-warning", "type": "text"}, "children"),

            Output({"page": page, "group": group, "name": "duration-hours", "type": "input"}, "placeholder"),
            Output({"page": page, "group": group, "name": "duration-minutes", "type": "input"}, "placeholder"),
        ],
        [
            Input({"page": page, "group": group, "name": "start-date", "type": "input"}, "value"),
            Input({"page": page, "group": group, "name": "start-time", "type": "input"}, "value"),
            Input({"page": page, "group": group, "name": "end-date", "type": "input"}, "value"),
            Input({"page": page, "group": group, "name": "end-time", "type": "input"}, "value"),
            Input({"page": page, "group": group, "name": "duration-hours", "type": "input"}, "value"),
            Input({"page": page, "group": group, "name": "duration-minutes", "type": "input"}, "value"),
        ],
    )

    def check_valid_times(start_date, start_time, end_date, end_time, hours, minutes):
        return validate_task_fields(start_date, start_time, end_date, end_time, hours, minutes, include_placeholders=True)

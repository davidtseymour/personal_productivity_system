from datetime import date, datetime, timedelta

from dash import ALL, Dash, Input, Output, State, ctx, no_update
from dash.exceptions import PreventUpdate
import dash_bootstrap_components as dbc
import pandas as pd
from sqlalchemy.exc import NoResultFound, SQLAlchemyError

from src.data_access.current_task import load_current_task, start_current_task
from src.data_access.db import (
    change_task_times, delete_task_sql, insert_task, load_calendar_tasks,
    load_quick_log_tasks, load_task_db, overlapping_tasks, update_task,
)
from src.helpers.general import combine_datetime
from src.helpers.task_adapters import task_row_to_form_initial
from src.helpers.update_events import build_update_event
from src.helpers.validate_tasks import validate_category_complete
from src.layout.pages.calendar import calendar_editor
from src.layout.shared_components.week_calendar import week_calendar
from src.logic.pages.calendar import calendar_times, changed_times, selected_times, week_start
from src.logic.pages.category_colors import load_category_palette
from src.logic.pages.log_time import validate_task_fields


def register_calendar_callbacks(app: Dash) -> None:
    date_id = {"page": "calendar", "name": "date", "type": "date-input"}
    _register_editor(app)
    _register_changes(app)
    buttons = ["prev-week", "next-week", "this-week", "last-week", "last-seven"]

    @app.callback(
        Output(date_id, "value"),
        Output("calendar-month", "value"),
        *[Input({"page": "calendar", "name": name, "type": "button"}, "n_clicks") for name in buttons],
        Input("calendar-jump", "data"),
        Input("calendar-today", "n_clicks"),
        Input("calendar-month", "value"),
        Input(date_id, "value"),
        prevent_initial_call=True,
    )
    def cycle_week(*values):
        jump, _, month, value = values[-4:]
        source = ctx.triggered_id
        try:
            selected = date.fromisoformat(value)
        except (TypeError, ValueError):
            selected = None
        if source == date_id:
            return no_update, value[:7] if selected else ""
        if source == "calendar-today":
            start = date.today()
        elif source == "calendar-jump" and jump:
            start = date.fromisoformat(jump["day"])
        elif source == "calendar-month" and month:
            try:
                start = date.fromisoformat(month + "-01")
            except ValueError:
                raise PreventUpdate
        elif isinstance(source, dict):
            start = week_start(source["name"], date.today(), selected)
        else:
            raise PreventUpdate
        return start.isoformat(), start.isoformat()[:7]

    @app.callback(
        Output("weekly-range", "children"),
        Output("weekly-calendar-data", "data"),
        Output("weekly-minute", "disabled"),
        Input(date_id, "value"),
        Input("user-id", "data"),
        Input("last-update", "data"),
        Input("timer-edit-saved", "data"),
    )
    def load_week(value, user_id, _update, _edit):
        if not user_id:
            return "", None, True
        try:
            start = date.fromisoformat(value)
            end = start + timedelta(days=7)
        except (TypeError, ValueError, OverflowError):
            return "Choose a valid start date.", None, True

        last = end - timedelta(days=1)
        label = f"{start:%a, %b %d, %Y} – {last:%a, %b %d, %Y}"
        rows = load_calendar_tasks(user_id, start, end)
        running = load_current_task(user_id)
        data = {
            "start": value,
            "rows": rows.to_dict("records"),
            "colors": load_category_palette(user_id),
        }
        if running:
            started = datetime.fromtimestamp(running["started_epoch"])
            if started.date() < end and date.today() >= start:
                data["running"] = {
                    "task_id": -1, "start_at": started, "category": running["category_name"],
                    "category_id": running["category_id"], "subcategory": running["subcategory"],
                    "activity": running["activity"],
                }
        return label, data, not (start <= date.today() < end)

    @app.callback(
        Output("weekly-calendar", "children"),
        Input("weekly-calendar-data", "data"),
        Input("weekly-minute", "n_intervals"),
    )
    def render_calendar(data, _minute):
        if not data:
            return None
        now = datetime.now()
        rows = list(data["rows"])
        if "running" in data:
            rows.append({**data["running"], "end_at": now.isoformat()})
        return week_calendar(date.fromisoformat(data["start"]), pd.DataFrame(rows), data["colors"], now)


def _register_editor(app: Dash) -> None:
    def field(name: str, kind: str = "input") -> dict[str, str]:
        return {"page": "calendar-task", "group": "task-input", "type": kind, "name": name}

    time_fields = ["start-date", "start-time", "end-date", "end-time", "duration-hours", "duration-minutes"]

    @app.callback(
        Output("calendar-editor", "is_open"),
        Output("calendar-editor", "children"),
        Output("calendar-open-error", "children"),
        Input("calendar-selection", "data"),
        Input("calendar-add", "n_clicks"),
        State({"page": ALL, "name": "date", "type": "date-input"}, "value"),
        State("url", "pathname"),
        State("user-id", "data"),
        prevent_initial_call=True,
    )
    def open_editor(selection, add, dates, pathname, user_id):
        if not user_id:
            raise PreventUpdate
        now = datetime.now()
        try:
            if ctx.triggered_id == "calendar-add" and add:
                if len(dates) != 1 or not dates[0]:
                    raise ValueError("Choose a valid date first.")
                start_date = dates[0]
                first = date.fromisoformat(start_date)
                today = now.date()
                days = 1 if pathname == "/daily_summary" else 7
                if first <= today < first + timedelta(days=days):
                    end = now.replace(second=0, microsecond=0)
                    start = end - timedelta(minutes=30)
                    minute = start.hour * 60 + start.minute
                    selection = {"day": start.date().isoformat(), "start": minute, "end": minute + 30}
                else:
                    selection = {"day": start_date, "start": 540, "end": 570}
            if not selection:
                raise PreventUpdate
            task_id = selection.get("task_id")
            if task_id:
                values = task_row_to_form_initial(load_task_db(task_id, user_id))
            else:
                values = selected_times(selection, now)
            editor = calendar_editor(
                user_id, values, task_id, load_quick_log_tasks(user_id),
                colors=load_category_palette(user_id),
                default_range=ctx.triggered_id == "calendar-add",
                running=not task_id and bool(load_current_task(user_id)),
            )
            return True, editor, ""
        except (TypeError, ValueError, OverflowError) as exc:
            return False, [], str(exc)
        except SQLAlchemyError:
            return False, [], "Unable to open the task. Refresh the calendar and try again."

    @app.callback(
        Output("calendar-fields", "className"),
        Output("calendar-timer-hint", "className"),
        Output(field("start-date"), "value"),
        Output(field("start-time"), "value"),
        Input("calendar-in-progress", "value"),
        State("calendar-default-start", "data"),
        State(field("start-date"), "value"),
        State(field("start-time"), "value"),
        prevent_initial_call=True,
    )
    def toggle_timer(enabled, default_start, day, clock):
        # Replace only the suggested start from Add Task. Keep grid selections and manual edits.
        if enabled:
            if default_start == [day, clock]:
                day, clock = date.today().isoformat(), ""
            return "timer-mode", "", day, clock
        if default_start and not clock:
            day, clock = default_start
        return "", "d-none", day, clock

    @app.callback(
        *[Output(field(name), "invalid") for name in time_fields],
        Output(field("duration-hours"), "className"),
        Output(field("duration-minutes"), "className"),
        Output({"page": "calendar-task", "name": "duration-warning", "type": "text"}, "children"),
        Output(field("duration-hours"), "placeholder"),
        Output(field("duration-minutes"), "placeholder"),
        Input("calendar-in-progress", "value"),
        *[Input(field(name), "value") for name in time_fields],
    )
    def check_times(in_progress, *values):
        if in_progress:
            return validate_task_fields(*values[:2], "", "", "", "")
        return validate_task_fields(*values)

    @app.callback(
        Output("calendar-delete-confirm-modal", "is_open"),
        Input("calendar-delete", "n_clicks"),
        Input("calendar-cancel-delete", "n_clicks"),
        Input("calendar-confirm-delete", "n_clicks"),
        prevent_initial_call=True,
    )
    def confirm_delete(request, _cancel, _confirm):
        return bool(request and ctx.triggered_id == "calendar-delete")

    @app.callback(
        Output("calendar-editor", "is_open", allow_duplicate=True),
        Output("calendar-message", "children"),
        Output("calendar-warning", "data"),
        Output("calendar-save", "children"),
        Output("last-update-calendar", "data"),
        Input("calendar-save", "n_clicks"),
        Input("calendar-cancel", "n_clicks"),
        Input("calendar-confirm-delete", "n_clicks"),
        Input("calendar-in-progress", "value"),
        State("calendar-task-id", "data"),
        State("calendar-warning", "data"),
        State("user-id", "data"),
        *[State(field(name), "value") for name in time_fields],
        State(field("task-category", "dropdown"), "value"),
        State(field("task-subcategory"), "value"),
        State(field("task-activity"), "value"),
        State(field("task-notes", "textarea"), "value"),
        running=[(Output("calendar-save", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def submit(save, cancel, delete, in_progress, task_id, warning, user_id, *values):
        source = ctx.triggered_id
        label = "Start Task" if in_progress else "Save Task"
        if source == "calendar-in-progress":
            return no_update, None, None, label, no_update
        if source == "calendar-cancel" and cancel:
            return False, None, None, "Save Task", no_update
        if not user_id or not (save or delete):
            raise PreventUpdate
        try:
            if source == "calendar-confirm-delete" and delete and task_id:
                delete_task_sql(task_id, user_id)
                action = "delete"
            elif source == "calendar-save" and save:
                form = dict(zip(
                    ["start_date", "start_time", "end_date", "end_time", "hours", "minutes",
                     "category_id", "subcategory", "activity", "notes"], values, strict=True
                ))
                invalid, details = validate_category_complete(user_id, form)
                if invalid:
                    raise ValueError("Choose a category and enter a subcategory and activity.")
                if in_progress:
                    if task_id:
                        raise PreventUpdate
                    return _start_timer(user_id, form, details, warning)
                original = load_task_db(task_id, user_id) if task_id else None
                times = calendar_times(form, original, datetime.now())
                signature, names = _conflicts(user_id, task_id, times)
                if names and warning != signature:
                    alert = dbc.Alert(f"Overlaps {names}. Save both entries?", color="warning")
                    return no_update, alert, signature, "Save Anyway", no_update
                entry = {**times, **details, "user_id": user_id}
                if task_id:
                    update_task(task_id, entry, user_id)
                    action = "update"
                else:
                    insert_task(entry)
                    action = "create"
            else:
                raise PreventUpdate
        except (ValueError, OverflowError) as exc:
            return no_update, dbc.Alert(str(exc), color="danger"), None, label, no_update
        except NoResultFound:
            return no_update, dbc.Alert("This task is no longer available.", color="danger"), None, label, no_update
        except SQLAlchemyError:
            return no_update, dbc.Alert("Could not save changes. Try again.", color="danger"), None, label, no_update
        event = build_update_event(event_type=action, entity="task", user_id=user_id)
        return False, None, None, "Save Task", event


def _start_timer(user_id, form, details, warning):
    now = datetime.now()
    day, clock = form["start_date"], form["start_time"]
    start = combine_datetime(day, clock) if clock else now
    if not start or start > now or (not clock and day != now.date().isoformat()):
        raise ValueError("Choose a start date and time no later than now, or leave today's time blank.")
    if load_current_task(user_id):
        raise ValueError("Stop the current task before starting another.")
    if start < now:
        conflicts = overlapping_tasks(user_id, start, now, None)
        # The end advances between clicks. Bind confirmation to the start and overlapping tasks.
        signature = ["timer", start.isoformat(), [c["task_id"] for c in conflicts]]
        if conflicts and warning != signature:
            names = ", ".join(c["activity"] or "Unnamed task" for c in conflicts)
            alert = dbc.Alert(f"Overlaps {names}. Start the timer anyway?", color="warning")
            return no_update, alert, signature, "Start Anyway", no_update
    start_current_task(user_id, start_at=start, **details)
    event = build_update_event(event_type="start", entity="task", user_id=user_id, date=start)
    return False, None, None, "Save Task", event


def _conflicts(user_id, task_id, times):
    start, end = times["start_at"], times["end_at"]
    conflicts = overlapping_tasks(user_id, start, end, task_id)
    timer = load_current_task(user_id)
    if timer and end.timestamp() > timer["started_epoch"]:
        conflicts.append({"task_id": timer["token"], "activity": timer["activity"] + " (running)"})
    signature = [start.isoformat(), end.isoformat(), [c["task_id"] for c in conflicts]]
    return signature, ", ".join(c["activity"] or "Unnamed task" for c in conflicts)


def _register_changes(app: Dash) -> None:
    @app.callback(
        Output("last-update-calendar", "data", allow_duplicate=True),
        Output("calendar-undo-data", "data"),
        Output("calendar-undo", "disabled"),
        Output("calendar-pending", "data"),
        Output("calendar-drop-modal", "is_open"),
        Output("calendar-conflicts", "children"),
        Output("calendar-drop-error", "children"),
        Input("calendar-change", "data"),
        Input("calendar-undo", "n_clicks"),
        Input("calendar-drop-confirm", "n_clicks"),
        Input("calendar-drop-cancel", "n_clicks"),
        State("calendar-undo-data", "data"),
        State("calendar-pending", "data"),
        State("user-id", "data"),
        prevent_initial_call=True,
    )
    def apply_change(change, _undo, _confirm, _cancel, undo, pending, user_id):
        source = ctx.triggered_id
        unchanged = (no_update, no_update, no_update, None, False, "")
        if source == "calendar-drop-cancel":
            return *unchanged, ""
        confirmed = None
        if source == "calendar-drop-confirm" and pending:
            change, confirmed = pending
        elif source == "calendar-undo":
            change = undo
        elif source != "calendar-change":
            raise PreventUpdate
        if not user_id or not change:
            raise PreventUpdate
        try:
            task_id = int(change["task_id"])
            task = load_task_db(task_id, user_id)
            times = changed_times(task, change, datetime.now())
            if all(task[k] == times[k] for k in ("start_at", "end_at")):
                return *unchanged, ""
            signature, names = _conflicts(user_id, task_id, times)
            if names and confirmed != signature:
                message = f"Overlaps {names}. Save both entries?"
                return no_update, no_update, no_update, [change, signature], True, message, ""
            change_task_times(user_id, task, times)
        except ValueError as exc:
            return *unchanged, str(exc)
        except (TypeError, KeyError, OverflowError, SQLAlchemyError):
            return *unchanged, "Could not adjust this task. Refresh the calendar and try again."
        undo = None
        if change["action"] != "undo":
            undo = dict(action="undo", task_id=task_id, expected=signature[:2],
                        restore=change["expected"], duration=task["duration_min"])
        event = build_update_event(event_type="update", entity="task", user_id=user_id)
        return event, undo, undo is None, None, False, "", ""

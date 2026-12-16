from datetime import date
from typing import Any

from dash import dcc, html
import dash_bootstrap_components as dbc

from src.layout.overlays import task_confirmation
from src.layout.pages.log_time import create_task_inputs, quick_log_buttons
from src.layout.shared_components.components import date_cycler_row
from src.logic.pages.calendar import week_start


def calendar_actions():
    return [
        dbc.Col(dbc.Button("Undo", id="calendar-undo", color="secondary", outline=True,
                           size="sm", disabled=True, title="Undo last move or resize"), width="auto"),
        dbc.Col(dbc.Button("Add Task", id="calendar-add", size="sm"), width="auto"),
    ]


def calendar_dialogs():
    return [
        dcc.Store(id="calendar-selection"),
        dcc.Store(id="calendar-change"),
        dcc.Store(id="calendar-pending"),
        dcc.Store(id="calendar-undo-data"),
        dbc.Modal([
            dbc.ModalHeader("Overlapping tasks"),
            dbc.ModalBody(id="calendar-conflicts"),
            dbc.ModalFooter([
                dbc.Button("Cancel", id="calendar-drop-cancel", color="secondary", outline=True),
                dbc.Button("Save Anyway", id="calendar-drop-confirm", color="primary"),
            ]),
        ], id="calendar-drop-modal", centered=True),
        html.Div(id="calendar-drop-error", role="alert", className="text-danger"),
        dbc.Modal(id="calendar-editor", size="xl", centered=True, scrollable=True),
        html.Div(id="calendar-open-error", role="alert", className="text-danger"),
    ]


def create_calendar_page() -> dbc.Container:
    start = week_start("this-week", date.today())
    return dbc.Container(
        [
            dbc.Row([
                dbc.Col(html.H5("Calendar", className="mb-0")),
                *calendar_actions(),
            ], className="g-2 align-items-center mb-2"),
            *calendar_dialogs(),
            dcc.Store(id="calendar-jump"),
            dbc.Row([
                dbc.Col(
                    date_cycler_row(
                        "calendar", start.isoformat(),
                        label_text="Start date", label_width="6.25rem",
                        prev_name="prev-week", next_name="next-week",
                        prev_tooltip="Go back seven days", next_tooltip="Go forward seven days",
                        row_class="g-2 align-items-center",
                    ),
                    width="auto",
                ),
                dbc.Col(
                    dbc.ButtonGroup([
                        dbc.Button(label, id={"page": "calendar", "type": "button", "name": name},
                                   color="primary", outline=True, size="sm", title=hint)
                        for name, label, hint in [
                            ("this-week", "This Week", "Monday through Sunday"),
                            ("last-week", "Last Week", "Previous Monday through Sunday"),
                            ("last-seven", "Last 7 Days", "Seven complete days ending yesterday"),
                        ]
                    ]),
                    width="auto",
                ),
            ], className="align-items-center g-3 mb-3"),
            html.Div([
                html.Div(id="weekly-range", className="fw-semibold me-auto", **{"aria-live": "polite"}),
                dbc.Button("Today", id="calendar-today", size="sm", color="secondary", outline=True,
                           title="Jump to the current time (T)"),
                html.Label([html.Span("Jump to month", className="visually-hidden"),
                            dbc.Input(type="month", id="calendar-month", size="sm",
                                      value=start.isoformat()[:7], style={"width": "11rem"})],
                          title="Jump to the first day of a month"),
            ], className="d-flex align-items-center gap-2 flex-wrap mb-2"),
            dcc.Interval(id="weekly-minute", interval=60000, disabled=True),
            dcc.Store(id="weekly-calendar-data"),
            html.Div(id="weekly-calendar"),
        ],
        fluid=True,
        className="p-0", id="calendar-page",
    )


def calendar_editor(
    user_id: str, values: dict[str, Any], task_id: int | None, presets: list[dict[str, Any]],
    *, colors: dict[str, str], default_range: bool = False, running: bool = False,
) -> list[Any]:
    buttons, ordered = quick_log_buttons(presets, "calendar-task", colors=colors)
    return [
        dbc.ModalBody([
            html.H5("Edit Task" if task_id else "Add Task"),
            dcc.Store(id="calendar-task-id", data=task_id),
            dcc.Store(id="calendar-presets", data=ordered),
            dcc.Store(id="calendar-warning"),
            html.Div(buttons, className="mb-3"),
            dcc.Store(id="calendar-default-start", data=(
                [values["start_date"], values["start_time"]] if default_range else None
            )),
            html.Div([
                dbc.Switch(id="calendar-in-progress", value=False, disabled=running,
                           label="In progress", className="mb-0"),
                dbc.FormText("Stop the current task before starting another." if running else
                             "Leave the start time blank to start now.", id="calendar-timer-hint",
                             className="" if running else "d-none"),
            ], className="mb-3" if not task_id else "d-none"),
            html.Div(create_task_inputs("calendar-task", user_id, values=values), id="calendar-fields"),
            html.Div(id="calendar-message", role="alert"),
            html.Div([
                dbc.Button("Delete", id="calendar-delete", color="danger", outline=True,
                           className="me-auto" if task_id else "d-none"),
                dbc.Button("Cancel", id="calendar-cancel", color="secondary"),
                dbc.Button("Save Task", id="calendar-save", color="primary"),
            ], className="d-flex justify-content-end gap-2"),
        ]),
        task_confirmation("delete", "This action cannot be undone.", prefix="calendar-"),
    ]

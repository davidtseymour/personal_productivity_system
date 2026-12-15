from datetime import date, datetime
from typing import Any

from dash import dcc, html
import dash_bootstrap_components as dbc

from src.helpers.general import get_category_layout
from src.layout.common_components import create_toast, labeled_control_row


# IF there are values they should be all be validated, but better to assume that there are issues
# Select function --> dictionary of values
# keep same keys but expand start_at and stop_at into their date time components


def get_default_task_values() -> dict[str, str]:
    today = date.today().isoformat()
    return {
        "start_date": today,
        "start_time": "",
        "end_date": today,
        "end_time": "",
        "duration_hours": "",
        "duration_minutes": "",
        "category": "",
        "category_id": "",
        "subcategory": "",
        "activity": "",
        "notes": "",
    }


def normalize_task_values(values: dict[str, Any] | None = None) -> dict[str, Any]:
    base = get_default_task_values()
    if values:
        base.update({k: v for k, v in values.items() if v is not None})
    return base


def create_task_inputs(
    page: str,
    user_id: str,
    store_data: dict[str, Any] | None = None,
    values: dict[str, Any] | None = None,
) -> list[Any]:
    group = "task-input"
    values = normalize_task_values(values)

    return [
        # ---------------------- Start/End Time ----------------------
        dbc.Row(
            [
                dbc.Col(
                    [
                        dbc.Label("Start time"),
                        dbc.Row(
                            [
                                dbc.Col(
                                    dbc.Input(
                                        id={"page": page, "group": group, "name": "start-date", "type": "input"},
                                        type="date",
                                        value=values["start_date"],
                                    ),
                                    width=6,
                                ),
                                dbc.Col(
                                    dbc.Input(
                                        id={"page": page, "group": group, "name": "start-time", "type": "input"},
                                        type="time",
                                        value=values["start_time"],
                                    ),
                                    width=6,
                                ),
                            ],
                            className="g-2",
                        ),
                    ],
                    width=6,
                ),
                dbc.Col(
                    [
                        dbc.Label("End time"),
                        dbc.Row(
                            [
                                dbc.Col(
                                    dbc.Input(
                                        id={"page": page, "group": group, "name": "end-date", "type": "input"},
                                        type="date",
                                        value=values["end_date"],
                                    ),
                                    width=6,
                                ),
                                dbc.Col(
                                    dbc.Input(
                                        id={"page": page, "group": group, "name": "end-time", "type": "input"},
                                        type="time",
                                        value=values["end_time"],
                                    ),
                                    width=6,
                                ),
                            ],
                            className="g-2",
                        ),
                    ],
                    width=6,
                    className="task-end",
                ),
            ],
            className="mb-3 gy-2 task-times",
        ),

        # ---------------------- Duration ----------------------
        dbc.Row(
            [
                dbc.Col(
                    [
                        dbc.Label("Duration"),
                        html.Div(
                            [
                                dbc.InputGroup(
                                    [
                                        dbc.Input(
                                            id={"page": page, "group": group, "name": "duration-hours", "type": "input"},
                                            type="text",
                                            autoComplete="off",
                                            debounce=True,
                                            style={"width": "3.4375rem", "textAlign": "right"},
                                            value="", #Intentionally blank for edit
                                        ),
                                        dbc.InputGroupText("h"),
                                    ],
                                    style={"display": "inline-flex", "width": "auto", "marginRight": "1.25rem"},
                                ),
                                dbc.InputGroup(
                                    [
                                        dbc.Input(
                                            id={"page": page, "group": group, "name": "duration-minutes", "type": "input"},
                                            type="text",
                                            autoComplete="off",
                                            debounce=True,
                                            style={"width": "3.4375rem", "textAlign": "right"},
                                            value="", #Intentionally blank for edit
                                        ),
                                        dbc.InputGroupText("m"),
                                    ],
                                    style={"display": "inline-flex", "width": "auto"},
                                ),
                            ],
                            style={"display": "flex", "alignItems": "center"},
                        ),
                        dbc.FormText(
                            id={"page": page, "name": "duration-warning", "type": "text"},
                            className="text-warning",
                            children="",
                        ),
                    ],
                    width=12,
                ),
            ],
            className="mb-3 task-duration",
        ),

        *task_detail_inputs(page, user_id, values),
    ]


def task_detail_inputs(
    page: str, user_id: str, values: dict[str, Any], width: int = 6,
) -> list[Any]:
    group = "task-input"
    return [
        # ---------------------- Category / Subcategory ----------------------
        dbc.Row(
            [
                labeled_control_row(
                    "Category",
                    dcc.Dropdown(
                        id={"page": page, "group": group, "name": "task-category", "type": "dropdown"},
                        options=get_category_layout(user_id, include_all_option=False),
                        placeholder="Select category",
                        value=values["category_id"],
                    ),
                    col_width=width,
                    label_width="6.875rem",
                ),
            ]
        ),
        dbc.Row(
            [
                labeled_control_row(
                    "Subcategory",
                    [
                        dbc.Input(
                            id={"page": page, "group": group, "name": "task-subcategory", "type": "input"},
                            type="text",
                            placeholder="Enter subcategory",
                            list=f"{page}-subcategory-suggestions",
                            autoComplete="off",
                            value=values["subcategory"],
                        ),
                        html.Datalist(id=f"{page}-subcategory-suggestions"),
                        dcc.Store(id=f"{page}-activity-options"),
                    ],
                    col_width=width,
                    label_width="6.875rem",
                ),
            ]
        ),

        # ---------------------- Activity ----------------------
        dbc.Row(
            [
                labeled_control_row(
                    "Activity",
                    [
                        dbc.Input(
                            id={"page": page, "group": group, "name": "task-activity", "type": "input"},
                            type="text",
                            placeholder="Enter activity",
                            list=f"{page}-activity-suggestions",
                            autoComplete="off",
                            value=values["activity"],
                        ),
                        html.Datalist(id=f"{page}-activity-suggestions"),
                    ],
                    col_width=width,
                    label_width="6.875rem",
                ),
            ]
        ),

        # ---------------------- Notes ----------------------
        dbc.Row(
            [
                dbc.Col(
                    [
                        dbc.Label("Notes"),
                        dbc.Textarea(
                            id={"page": page, "group": group, "name": "task-notes", "type": "textarea"},
                            placeholder="Add optional notes",
                            rows=3,
                            value=values["notes"],
                        ),
                    ],
                    width=12,
                ),
            ],
            className="mb-3",
        ),
    ]


def current_task_editor(user_id: str, task: dict[str, Any]) -> dbc.ModalBody:
    started = datetime.fromtimestamp(task["started_epoch"])
    return dbc.ModalBody([
        html.H5("Edit Current Task"),
        dcc.Store(id="timer-edit-original", data={
            "token": task["token"], "start": started.isoformat(timespec="minutes"),
        }),
        dbc.Label("Start time"),
        dbc.Row([
            dbc.Col(dbc.Input(id="timer-edit-date", type="date", value=started.date().isoformat())),
            dbc.Col(dbc.Input(id="timer-edit-time", type="time", value=started.strftime("%H:%M"))),
        ], className="g-2 mb-3"),
        *task_detail_inputs("timer-edit", user_id, normalize_task_values(task), width=12),
        html.Div(id="timer-edit-error", role="alert", className="text-danger small mb-2"),
        html.Div([
            dbc.Button("Cancel", id="timer-edit-cancel", color="secondary", className="me-2"),
            dbc.Button("Save Changes", id="timer-edit-save", color="primary"),
        ], className="d-flex justify-content-end"),
    ])


def quick_log_buttons(
    tasks: list[dict[str, Any]], page: str = "log-time", *, colors: dict[str, str],
) -> tuple[list[Any], list[dict[str, Any]]]:
    """Return grouped controls and their store in the same order as Dash's click indices."""
    if not tasks:
        return [], []

    groups = {}
    for rank, task in enumerate(tasks):
        groups.setdefault(task["category_name"].strip(), []).append((rank, task))

    ordered = []
    sections = []
    for category, presets in groups.items():
        buttons = []
        for rank, task in presets:
            buttons.append(dbc.Button(
                [
                    html.Span(task["activity"], className="d-block fw-semibold", **{"data-rank": rank}),
                    html.Small(task["subcategory"]),
                ],
                title=f'{task["activity"]} · {category} / {task["subcategory"]}',
                id={"page": page, "type": "quick-log", "index": len(ordered)},
                type="button",
                n_clicks=0,
                color="secondary",
                outline=True,
                size="sm",
                className="text-start text-break",
            ))
            ordered.append(task)
        sections.append(html.Div([
            html.Div(category, className="quick-log-label small fw-semibold mb-1"),
            html.Div(buttons, className="quick-log-presets d-flex"),
        ], role="group", className="quick-log-category",
            style={"--category": colors.get(category, "#6c757d")}, **{"aria-label": category}))

    return [
        html.H6("Quick Log"),
        html.Div(sections, className="quick-log-row d-flex"),
    ], ordered


def create_task_form(user_id: str) -> dbc.Container:
    page = "log-time"

    return dbc.Container(
        [
            dbc.Row(
                dbc.Col(
                    dbc.Form(
                        [
                            html.H5("Log Time"),
                            dcc.Store(id="quick-log-tasks"),
                            dbc.Row(
                                dbc.Col(id="quick-log-buttons", width=12),
                                className="mb-3",
                            ),
                            dbc.Row(
                                dbc.Col(
                                    [
                                        *create_task_inputs(page, user_id),
                                    ],
                                    width=12,
                                    className="log-task-fields",
                                ),
                            ),

                            # ---------------------- Buttons ----------------------
                            dbc.Row(
                                dbc.Col(
                                    [
                                        dbc.Button(
                                            "Save Task",
                                            id={"page": page, "name": "save-task", "type": "button"},
                                            color="primary",
                                            className="me-2",
                                        ),
                                        dbc.Button(
                                            "Start Task",
                                            id={"page": page, "name": "start-task", "type": "button"},
                                            type="button",
                                            color="secondary",
                                            outline=True,
                                            title="Start now or use the start time above",
                                            className="me-2",
                                        ),
                                        dbc.Button(
                                            "Clear Task",
                                            id={"page": page, "name": "clear-task", "type": "button"},
                                            color="secondary",
                                            className="me-2",
                                        ),
                                    ],
                                    width=12,
                                ),
                                className="mb-3",
                            ),

                            dbc.FormText(
                                "To start now, leave the time and duration fields blank."
                            ),
                            # ---------------------- Toast ----------------------
                            create_toast(page, "save-task", "Log Time", icon="success"),
                        ]
                    ),
                    width=12,
                )
            ),
        ],
        fluid=True,
        className="p-0 log-time-page",
    )

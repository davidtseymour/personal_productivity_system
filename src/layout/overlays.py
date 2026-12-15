from dash import dcc, html
import dash_bootstrap_components as dbc

from src.layout.common_components import create_toast


def task_confirmation(action: str, message: str, prefix: str = "") -> dbc.Modal:
    label = action.capitalize()
    return dbc.Modal(
        [
            dbc.ModalHeader(f"{label} task?"),
            dbc.ModalBody(message),
            dbc.ModalFooter([
                dbc.Button("Cancel", id=f"{prefix}cancel-{action}", color="secondary", outline=True),
                dbc.Button(label, id=f"{prefix}confirm-{action}", color="danger"),
            ]),
        ],
        id=f"{prefix}{action}-confirm-modal",
        is_open=False,
        centered=True,
    )


def generate_delete_modal() -> html.Div:
    return html.Div([
        dcc.Store(id="pending-delete-task-id"),
        task_confirmation("delete", "This action cannot be undone."),
    ])


def generate_discard_modal() -> html.Div:
    return html.Div([
        dcc.Store(id="pending-discard-token"),
        task_confirmation("discard", "This will stop the timer without saving the time you’ve logged."),
    ])


def generate_edit_task_offcanvas() -> html.Div:
    page = "edit-modal"

    return html.Div(
        [
            create_toast(page, "edit-task", "Edit Task", icon="success"),
            dcc.Store(id="edit-task-id"),
            dcc.Store(id="edit-modal-task-data"),
            dbc.Modal(
                [
                    dbc.ModalBody(
                        [
                            html.Div(id="edit-task-form"),
                            html.Div(
                                [
                                    dbc.Button(
                                        "Cancel",
                                        id={"page": page, "name": "cancel", "type": "button"},
                                        color="secondary",
                                        className="me-2",
                                    ),
                                    dbc.Button(
                                        "Save Task",
                                        id={"page": page, "name": "save-task", "type": "button"},
                                        color="primary",
                                    ),
                                ],
                                className="d-flex justify-content-end",
                            ),
                        ]
                    ),
                ],
                id="edit-task-modal",
                is_open=False,
                size="xl",
                scrollable=True,
                centered=True,
            ),
        ]
    )


def generate_edit_settings_offcanvas() -> html.Div:
    page = "settings-modal"

    return html.Div(
        [
            create_toast(page, "settings-update", "Edit Task", icon="success"),
            dcc.Store(id="settings-modal-mode"),
            dcc.Store(id="settings-categories-drafts", data=[]),
            dcc.Store(id="settings-categories-edits", data={}),
            dcc.Store(id="settings-metrics-drafts", data=[]),
            dcc.Store(id="settings-metrics-edits", data={}),
            dcc.Store(id="settings-metrics-order", data=[]),
            dbc.Modal(
                [
                    dbc.ModalBody(
                        [
                            html.Div(id="settings-modal-form"),
                            html.Div(
                                [
                                    dbc.Button(
                                        "Cancel",
                                        id={"page": page, "name": "cancel", "type": "button"},
                                        color="secondary",
                                        className="me-2",
                                    ),
                                    dbc.Button(
                                        "Save",
                                        id={"page": page, "name": "save-task", "type": "button"},
                                        color="primary",
                                    ),
                                ],
                                className="d-flex justify-content-end",
                            ),
                        ]
                    ),
                ],
                id="edit-setting-modal",
                is_open=False,
                size="xl",
                scrollable=True,
                centered=True,
            ),
        ]
    )

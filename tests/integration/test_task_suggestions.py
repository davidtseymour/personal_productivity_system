import re
import unittest
from pathlib import Path
from unittest.mock import patch

from dash import Dash, html
from sqlalchemy import create_engine

from src.callbacks.pages.log_time import register_log_time_callbacks
from src.layout.pages.log_time import create_task_inputs
from src.logic.pages.log_time import rank_task_suggestions


class TestTaskSuggestions(unittest.TestCase):
    def test_activity_script_loaded_before_renderer_for_both_forms(self):
        assets = Path(__file__).resolve().parents[2] / "assets"
        app = Dash(__name__, assets_folder=str(assets))
        app.layout = html.Div()
        register_log_time_callbacks(app)
        client = app.server.test_client()
        index = client.get("/").get_data(as_text=True)
        script = re.search(r'src="([^"]*/assets/task_suggestions[.]js[^"]*)"', index)
        self.assertIsNotNone(script)
        self.assertLess(script.start(), index.index('id="_dash-renderer"'))
        with client.get(script.group(1)) as response:
            self.assertEqual(response.status_code, 200)
        dependencies = client.get("/_dash-dependencies").get_json()
        callbacks = {d["output"]: d["clientside_function"] for d in dependencies}
        for page in ("log-time", "edit-modal"):
            self.assertEqual(
                callbacks[f"{page}-activity-suggestions.children"],
                {"namespace": "taskSuggestions", "function_name": "activities"},
            )

    def test_category_callback_scopes_and_ranks_history(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as conn:
            conn.exec_driver_sql("""
                CREATE TABLE task_data (task_id INTEGER PRIMARY KEY, user_id TEXT,
                    category_id INTEGER, subcategory TEXT, activity TEXT)
            """)
            conn.exec_driver_sql("""
                INSERT INTO task_data (user_id, category_id, subcategory, activity) VALUES
                ('u', 1, 'Code', 'Review'), ('u', 1, 'Code', 'Review'),
                ('u', 1, ' code ', ' review '), ('u', 1, 'Code', 'Design'),
                ('u', 1, 'Admin', 'Email'), ('u', 1, 'Meetings', NULL),
                ('u', 1, ' ', 'Skip'), ('u', 2, 'Other', 'Skip'),
                ('other', 1, 'Private', 'Skip')
            """)

        app = Dash(__name__)
        register_log_time_callbacks(app)
        with patch("src.layout.pages.log_time.get_category_layout", return_value=[]):
            app.layout = html.Div([
                *create_task_inputs("log-time", "u"),
                *create_task_inputs("edit-modal", "u"),
            ])
        client = app.server.test_client()
        self.assertEqual(client.get("/_dash-layout").status_code, 200)
        for page in ("log-time", "edit-modal"):
            key = next(k for k in app.callback_map if f"{page}-subcategory-suggestions" in k)
            callback = app.callback_map[key]["callback"].__wrapped__
            with patch("src.data_access.db.load_sql_engine", return_value=engine) as load:
                self.assertEqual(callback("", "u"), ([], {}))
                self.assertEqual(callback(1, None), ([], {}))
                load.assert_not_called()
                options, activities = callback(1, "u")
            self.assertEqual([o.value for o in options], ["Code", "Meetings", "Admin"])
            self.assertEqual(activities, {"code": ["review", "Design"], "admin": ["Email"]})

    def test_limits_and_activity_tie_breaks(self):
        rows = [
            dict(subcategory="Work", activity=str(i), uses=1, latest_id=i)
            for i in range(12)
        ]
        _, activities = rank_task_suggestions(rows)
        self.assertEqual(activities["work"], [str(i) for i in range(11, 1, -1)])
        labels, _ = rank_task_suggestions([dict(row, subcategory=row["activity"]) for row in rows])
        self.assertEqual(len(labels), 10)
        self.assertEqual(rank_task_suggestions([]), ([], {}))

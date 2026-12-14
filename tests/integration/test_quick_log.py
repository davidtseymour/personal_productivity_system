import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from dash import Dash
from sqlalchemy import create_engine

from src.callbacks.pages.log_time import register_log_time_callbacks
from src.data_access.db import load_quick_log_tasks
from src.layout.pages.log_time import create_task_form


class TestQuickLog(unittest.TestCase):
    def setUp(self):
        self.app = Dash(__name__)
        register_log_time_callbacks(self.app)
        with patch("src.layout.pages.log_time.get_category_layout", return_value=[]):
            self.app.layout = create_task_form("u")
        self.client = self.app.server.test_client()

    def history(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE user_categories (user_id, category_id, category_name, is_active)")
            conn.exec_driver_sql("""
                INSERT INTO user_categories VALUES
                ('u', 1, 'Work', TRUE), ('u', 2, 'Archived', FALSE), ('other', 3, 'Private', TRUE)
            """)
            conn.exec_driver_sql("""
                CREATE TABLE task_data (task_id INTEGER PRIMARY KEY, user_id, category_id, subcategory, activity)
            """)
            conn.exec_driver_sql("""
                INSERT INTO task_data (user_id, category_id, subcategory, activity) VALUES
                ('u', 1, 'Code', 'Review'), ('u', 1, ' code ', ' review '),
                ('u', 1, 'Admin', 'A'), ('u', 1, 'Admin', 'B'), ('u', 1, 'Admin', 'C'),
                ('u', 1, 'Admin', 'D'), ('u', 1, 'Admin', 'E'), ('u', 2, 'Old', 'F'),
                ('other', 3, 'Private', 'G'), ('u', 1, ' ', 'H'), ('u', 1, 'Skip', NULL)
            """)
            conn.exec_driver_sql("ALTER TABLE task_data ADD COLUMN created_at TEXT")
            conn.exec_driver_sql("UPDATE task_data SET created_at = CURRENT_TIMESTAMP")
        return engine

    def test_ranking_and_empty_history(self):
        engine = self.history()
        key = next(k for k in self.app.callback_map if "quick-log-buttons" in k)
        refresh = self.app.callback_map[key]["callback"].__wrapped__
        with patch("src.data_access.db.load_sql_engine", return_value=engine):
            self.assertEqual(refresh("empty", None), ([], []))
            children, tasks = refresh("u", None)
        self.assertEqual([t["activity"] for t in tasks], ["review", "E", "D", "C", "B"])
        self.assertEqual(tasks[0]["subcategory"], "code")
        self.assertTrue(all(b.color == "secondary" and b.outline for b in children[1].children))
        self.assertEqual([b.type for b in children[1].children], ["button"] * 5)

    def test_weighting_and_six_calendar_month_cutoff(self):
        engine = self.history()
        now = datetime(2026, 8, 31, 12, tzinfo=timezone.utc)
        with engine.begin() as conn:
            conn.exec_driver_sql("DELETE FROM task_data")
            for activity, age, count in [
                ("expired", 185, 20), ("cutoff", 184, 1), ("older", 91, 4),
                ("quarter", 90, 3), ("month", 30, 2), ("week", 7, 1),
                ("future", -1, 10),
            ]:
                created = (now - timedelta(days=age)).isoformat(sep=" ")
                conn.exec_driver_sql(
                    "INSERT INTO task_data (user_id, category_id, subcategory, activity, created_at) "
                    "VALUES ('u', 1, 'Code', ?, ?)", [(activity, created)] * count,
                )
        with patch("src.data_access.db.load_sql_engine", return_value=engine):
            tasks = load_quick_log_tasks("u", now=now)
        self.assertEqual([t["activity"] for t in tasks], ["month", "quarter", "week", "older", "cutoff"])

    def test_click_only_fills_three_fields(self):
        key, callback = next(
            (k, v) for k, v in self.app.callback_map.items() if v["state"] and v["state"][0]["id"] == "quick-log-tasks"
        )
        tasks = [
            dict(category_id=1, subcategory="Code", activity="Review"),
            dict(category_id=2, subcategory="Fitness", activity="Run"),
        ]
        buttons = [
            dict(id={"index": i, "page": "log-time", "type": "quick-log"}, property="n_clicks", value=0)
            for i in range(2)
        ]
        payload = {
            "output": key,
            "outputs": [dict(id=o.component_id, property=o.component_property) for o in callback["output"]],
            "inputs": [buttons],
            "state": [dict(id="quick-log-tasks", property="data", value=tasks)],
            "changedPropIds": [json.dumps(buttons[1]["id"], separators=(",", ":")) + ".n_clicks"],
        }
        endpoint = "/_dash-update-component"
        self.assertEqual(self.client.post(endpoint, json=payload).status_code, 204)
        buttons[1]["value"] = 1
        with patch("src.callbacks.pages.log_time.insert_task") as insert:
            result = self.client.post(endpoint, json=payload)
            insert.assert_not_called()
        self.assertEqual(result.status_code, 200)
        fields = {json.loads(k)["name"]: v["value"] for k, v in result.json["response"].items()}
        self.assertEqual(fields, {"task-category": 2, "task-subcategory": "Fitness", "task-activity": "Run"})

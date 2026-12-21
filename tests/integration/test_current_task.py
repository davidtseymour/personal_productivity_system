import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from dash import Dash
from dash.exceptions import PreventUpdate
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import StaticPool

from src.callbacks.current_task import register_current_task_callbacks
from src.callbacks.navigation import register_navigation_callbacks, render_recent_task
from src.data_access.db import load_recent_task_data, load_task_db
from src.helpers.task_adapters import task_row_to_form_initial
from src.data_access.current_task import finish_current_task, load_current_task, start_current_task, update_current_task


def timer_test_engine():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE users (user_id TEXT PRIMARY KEY)")
        conn.exec_driver_sql("CREATE TABLE user_categories (user_id, category_id, category_name, is_active)")
        conn.exec_driver_sql("INSERT INTO user_categories VALUES ('u', 1, 'Work', TRUE), ('v', 2, 'Home', TRUE)")
        conn.exec_driver_sql("""
            CREATE TABLE task_data (task_id INTEGER PRIMARY KEY, date, user_id, category_id,
                subcategory, activity, notes, start_at, end_at, duration_min, created_at DEFAULT CURRENT_TIMESTAMP)
        """)
    return engine


class TestCurrentTask(unittest.TestCase):
    def setUp(self):
        self.engine = timer_test_engine()
        self.addCleanup(self.engine.dispose)
        self.enterContext(patch("src.data_access.current_task.load_sql_engine", return_value=self.engine))
        self.started = datetime(2026, 5, 1, 23, 50)
        self.end = self.started + timedelta(minutes=25)

    def start(self):
        start_current_task("u", 1, "Code", "Review", "Notes", self.started)
        return load_current_task("u")["token"]

    def test_recent_tasks_with_missing_times(self):
        self.enterContext(patch("src.data_access.db.load_sql_engine", return_value=self.engine))
        with self.engine.begin() as conn:
            conn.exec_driver_sql("""
                INSERT INTO task_data (user_id, category_id, date, start_at, end_at, duration_min) VALUES
                ('u', 1, '2026-05-02', NULL, NULL, 85),
                ('u', 1, '2026-05-03', '2026-05-03 09:00:00', '2026-05-03 09:30:00', 30),
                ('u', 1, '2026-05-01', '2026-05-01 10:00:00', NULL, NULL)
            """)
        recent = load_recent_task_data("u")
        self.assertEqual(recent.task_id.tolist(), [2, 1, 3])
        items = render_recent_task(recent).children
        self.assertIn("09:00 AM – 09:30 AM", str(items[0]))
        self.assertIn("1h 25m", str(items[1]))
        self.assertIn("Time unavailable", str(items[2]))
        initial = task_row_to_form_initial(load_task_db(1, "u"))
        for field in ("start", "end"):
            self.assertEqual(initial[field + "_date"], "2026-05-02")
            self.assertEqual(initial[field + "_time"], "")
        self.assertEqual((initial["duration_hours"], initial["duration_minutes"]), ("1", "25"))

    def test_play_recent_task_creates_a_separate_timer_for_the_owner(self):
        self.enterContext(patch("src.data_access.db.load_sql_engine", return_value=self.engine))
        finish_current_task("u", self.start(), self.end)
        app = Dash(__name__)
        register_navigation_callbacks(app)
        key = next(k for k in app.callback_map if "last-update-timer.data" in k)
        play = app.callback_map[key]["callback"].__wrapped__
        button = {"page": "nav", "type": "play-task", "task_id": 1}
        with patch("src.callbacks.navigation.ctx") as ctx:
            ctx.triggered_id = button
            ctx.inputs_list = [[{"id": button, "value": 0}]]
            with self.assertRaises(PreventUpdate):
                play([0], "u")
            ctx.inputs_list[0][0]["value"] = 1
            self.assertEqual(play([1], "v")[2], "warning")
            self.assertIsNone(load_current_task("v"))
            before = datetime.now()
            self.assertEqual(play([1], "u")[0]["event_type"], "start")
            timer = load_current_task("u")
            self.assertGreaterEqual(timer["started_epoch"], before.timestamp())
            self.assertEqual((timer["category_id"], timer["subcategory"], timer["activity"]), (1, "Code", "Review"))
            self.assertIsNone(timer["notes"])
            self.assertEqual(play([1], "u")[2], "warning")
            self.assertEqual(load_current_task("u")["token"], timer["token"])
        with self.engine.connect() as conn:
            self.assertEqual(conn.execute(text("SELECT notes FROM task_data")).scalars().all(), ["Notes"])

    def test_clock_advances_without_reloading_task_and_stops_when_idle(self):
        app = Dash(__name__)
        register_current_task_callbacks(app)
        clock = app.callback_map["current-task-elapsed.children"]
        self.assertIn({"id": "current-task-clock", "property": "n_intervals"}, clock["inputs"])
        tick = clock["callback"].__wrapped__
        key = next(k for k in app.callback_map if "current-task-clock.disabled" in k)
        refresh = app.callback_map[key]["callback"].__wrapped__
        self.start()
        task, _, _, disabled = refresh("u", None, None, None)
        self.assertFalse(disabled)
        epoch = task["started_epoch"]
        with patch("src.callbacks.current_task.time", side_effect=[epoch, epoch + 1, epoch + 3661]), \
                patch("src.callbacks.current_task.load_current_task") as load:
            self.assertEqual(tick(0, task), "00:00:00")
            self.assertEqual(tick(1, task), "00:00:01")
            self.assertEqual(tick(2, task), "01:01:01")
            load.assert_not_called()
        finish_current_task("u", task["token"], self.end, discard=True)
        task, _, _, disabled = refresh("u", None, None, None)
        self.assertTrue(disabled)
        self.assertEqual(tick(3, task), "")

    def test_edit_keeps_exact_start_and_stop_saves_changes(self):
        self.started = self.started.replace(second=42, microsecond=123456)
        token = self.start()
        with self.engine.begin() as conn:
            conn.exec_driver_sql("INSERT INTO user_categories VALUES ('u', 3, 'Study', TRUE)")
        update_current_task("u", token, 3, " Reading ", " Chapter 1 ", "New notes")
        active = load_current_task("u")
        self.assertEqual(active["token"], token)
        self.assertEqual(active["started_epoch"], self.started.timestamp())
        self.assertEqual(active["category_name"], "Study")
        with self.engine.connect() as conn:
            self.assertEqual(conn.scalar(text("SELECT count(*) FROM task_data")), 0)
        corrected = self.started - timedelta(minutes=10)
        update_current_task("u", token, 3, "Reading", "Chapter 1", "New notes", corrected)
        self.assertEqual(load_current_task("u")["started_epoch"], corrected.timestamp())
        finish_current_task("u", token, corrected + timedelta(minutes=30))
        with self.engine.connect() as conn:
            row = conn.execute(text(
                "SELECT category_id, subcategory, activity, notes, duration_min FROM task_data"
            )).one()
        self.assertEqual(tuple(row), (3, "Reading", "Chapter 1", "New notes", 30))

    def test_rejected_edits_leave_timer_unchanged(self):
        token = self.start()
        original = load_current_task("u")
        for user, key, category in [("v", token, 2), ("u", token, 2), ("u", "stale", 1)]:
            with self.assertRaises(ValueError):
                update_current_task(user, key, category, "Test", "Change", None)
        with self.assertRaises(ValueError):
            update_current_task("u", token, 1, "Test", " ", None)
        with self.assertRaises(ValueError):
            update_current_task("u", token, 1, "Test", "Change", None, datetime.now() + timedelta(days=1))
        self.assertEqual(load_current_task("u"), original)

    def test_one_per_user_and_stale_actions(self):
        token = self.start()
        with self.assertRaises(ValueError):
            self.start()
        with self.assertRaises(ValueError):
            start_current_task("v", 1, "Code", "Review", "", self.started)
        start_current_task("v", 2, "House", "Clean", "", self.started)
        with self.assertRaises(ValueError):
            finish_current_task("v", token, self.end)
        finish_current_task("u", token, self.end, discard=True)
        replacement = self.start()
        with self.assertRaises(ValueError):
            finish_current_task("u", token, self.end)
        self.assertEqual(load_current_task("u")["token"], replacement)
        self.assertEqual(load_current_task("v")["activity"], "Clean")
        with self.engine.connect() as conn:
            self.assertEqual(conn.scalar(text("SELECT count(*) FROM task_data")), 0)

    def test_overnight_save_and_rollback(self):
        token = self.start()
        with self.assertRaises(ValueError):
            finish_current_task("u", token, self.started)
        with self.engine.begin() as conn:
            conn.exec_driver_sql("CREATE TRIGGER fail BEFORE INSERT ON task_data BEGIN SELECT RAISE(ABORT, 'error'); END")
        with self.assertRaises(IntegrityError):
            finish_current_task("u", token, self.end)
        self.assertEqual(load_current_task("u")["token"], token)
        with self.engine.begin() as conn:
            conn.exec_driver_sql("DROP TRIGGER fail")
        finish_current_task("u", token, self.end)
        self.assertIsNone(load_current_task("u"))
        with self.engine.connect() as conn:
            row = conn.execute(text("SELECT date, duration_min, notes, activity FROM task_data")).one()
            self.assertEqual(tuple(row), ("2026-05-01", 25, "Notes", "Review"))

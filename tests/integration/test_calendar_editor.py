import unittest
from datetime import datetime
from unittest.mock import patch

import pandas as pd
from dash import Dash, no_update
from sqlalchemy import text
from sqlalchemy.exc import NoResultFound

from src.callbacks.pages.calendar import register_calendar_callbacks
from src.data_access.current_task import load_current_task, start_current_task
from src.data_access.db import change_task_times, delete_task_sql, insert_task, load_task_db, update_task
from src.helpers.general import determine_missing_times
from src.logic.pages.calendar import calendar_times, changed_times, selected_times
from tests.integration.test_current_task import timer_test_engine


class TestCalendarEditor(unittest.TestCase):
    def setUp(self):
        self.engine = timer_test_engine()
        self.addCleanup(self.engine.dispose)
        with self.engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE task_data ADD COLUMN updated_at TEXT")
            conn.exec_driver_sql("ALTER TABLE user_categories ADD COLUMN sort_order INTEGER DEFAULT 1")
        for module in ("db", "current_task"):
            self.enterContext(patch(f"src.data_access.{module}.load_sql_engine", return_value=self.engine))
        app = Dash(__name__)
        register_calendar_callbacks(app)
        self.submit = next(
            v["callback"].__wrapped__ for k, v in app.callback_map.items() if "calendar-message.children" in k
        )
        self.change = next(
            v["callback"].__wrapped__ for k, v in app.callback_map.items() if "calendar-pending.data" in k
        )
        self.navigate = next(
            v["callback"].__wrapped__ for k, v in app.callback_map.items() if "calendar-month.value" in k
        )
        self.ctx = self.enterContext(patch("src.callbacks.pages.calendar.ctx"))

    def save(self, start, end, task_id=None, warning=None, activity="Testing"):
        self.ctx.triggered_id = "calendar-save"
        return self.submit(1, None, None, False, task_id, warning, "u", "2026-01-01", start,
                           "2026-01-01", end, "", "", 1, "Code", activity, "Notes")

    def count(self):
        with self.engine.connect() as conn:
            return conn.scalar(text("SELECT COUNT(*) FROM task_data"))

    def test_task_writes_require_a_complete_ordered_range(self):
        self.save("09:00", "10:00")
        task = load_task_db(1, "u")
        start, end = task["start_at"], task["end_at"]
        for a, b in [(None, None), (start, None), (pd.NaT, end), (end, start), (start, start)]:
            with self.subTest(start=a, end=b):
                row = dict(task, user_id="u", start_at=a, end_at=b)
                with self.assertRaises(ValueError):
                    insert_task(row)
                with self.assertRaises(ValueError):
                    update_task(1, row, "u")
                with self.assertRaises(ValueError):
                    change_task_times("u", task, row)
        self.assertEqual(self.count(), 1)
        self.assertEqual(load_task_db(1, "u"), task)

    def test_duration_needs_one_time_and_can_cross_midnight(self):
        day, following = "2026-01-01", "2026-01-02"
        now = datetime(2026, 1, 3)
        form = dict(start_date=day, end_date=following, start_time="", end_time="", hours="", minutes="30")
        self.assertEqual(determine_missing_times(day, "", following, "", "", "30"), (None, None, None))
        with self.assertRaises(ValueError):
            calendar_times(form, None, now)
        expected = (30, datetime(2026, 1, 1, 23, 45), datetime(2026, 1, 2, 0, 15))
        for start, end in [("23:45", ""), ("", "00:15")]:
            self.assertEqual(determine_missing_times(day, start, following, end, "", "30"), expected)
            times = calendar_times(dict(form, start_time=start, end_time=end), None, now)
            self.assertEqual((times["duration_min"], times["start_at"], times["end_at"]), expected)

    def test_overlap_confirmation_is_bound_to_selected_times(self):
        self.save("09:00", "10:00")
        self.save("10:00", "11:00")
        self.assertEqual(self.count(), 2)
        result = self.save("09:15", "09:45")
        self.assertEqual(result[3], "Save Anyway")
        self.assertIs(result[-1], no_update)
        changed = self.save("09:15", "10:15", warning=result[2])
        self.assertEqual(changed[3], "Save Anyway")
        self.assertEqual(self.count(), 2)
        confirmed = self.save("09:15", "10:15", warning=changed[2])
        self.assertEqual(confirmed[-1]["event_type"], "create")
        self.assertEqual(self.count(), 3)

    def test_edit_excludes_itself_and_cancel_does_not_write(self):
        self.save("09:00", "10:00")
        self.ctx.triggered_id = "calendar-cancel"
        result = self.submit(None, 1, None, False, 1, None, "u")
        self.assertFalse(result[0])
        self.assertEqual(load_task_db(1, "u")["activity"], "Testing")
        result = self.save("09:00", "10:30", task_id=1, activity="Review")
        self.assertEqual(result[-1]["event_type"], "update")
        row = load_task_db(1, "u")
        self.assertEqual((row["activity"], row["duration_min"]), ("Review", 90))
        self.ctx.triggered_id = "calendar-confirm-delete"
        self.submit(None, None, 1, False, 1, None, "u")
        self.assertEqual(self.count(), 0)

    def test_foreign_task_cannot_be_loaded_changed_or_deleted(self):
        self.save("09:00", "10:00")
        with self.assertRaises(NoResultFound):
            load_task_db(1, "v")
        with self.assertRaises(ValueError):
            update_task(1, load_task_db(1, "u"), "v")
        with self.assertRaises(ValueError):
            delete_task_sql(1, "v")
        self.assertEqual(self.count(), 1)

    def test_running_overlap_and_invalid_intervals(self):
        start_current_task("u", 1, "Code", "Running", "", datetime(2026, 1, 1, 9))
        self.assertEqual(self.save("09:00", "10:00")[3], "Save Anyway")
        self.assertIs(self.save("10:00", "09:00")[-1], no_update)
        self.assertIs(self.save("08:00", "09:00", activity=" ")[-1], no_update)
        self.assertEqual(self.count(), 0)

    def test_cross_midnight_and_present_boundary(self):
        now = datetime(2026, 1, 2, 10, 9, 45)
        values = selected_times(dict(day="2026-01-01", start=1425, end=1455), now)
        self.assertEqual((values["end_date"], values["end_time"]), ("2026-01-02", "00:15"))
        values.update(hours="", minutes="")
        times = calendar_times(values, None, now)
        self.assertEqual(times["duration_min"], 30)
        times["start_at"] = times["start_at"].replace(second=42)
        self.assertEqual(calendar_times(values, times, now)["start_at"].second, 42)
        current = selected_times(dict(day="2026-01-02", start=600, end=630), now)
        self.assertEqual(current["end_time"], "10:09")
        with self.assertRaises(ValueError):
            selected_times(dict(day="2026-01-02", start=735, end=765), now)

    def drop(self, action, minute, day="2026-01-01", user="u"):
        self.ctx.triggered_id = "calendar-change"
        row = load_task_db(1, "u")
        change = dict(action=action, task_id=1, minute=minute, day=day,
                      expected=[row["start_at"].isoformat(), row["end_at"].isoformat()])
        return self.change(change, None, None, None, None, None, user)

    def test_move_overnight_and_undo(self):
        self.save("09:00", "10:00")
        result = self.drop("move", 1425, "2026-01-02")
        self.assertFalse(result[2])
        task = load_task_db(1, "u")
        self.assertEqual(task["end_at"], datetime(2026, 1, 3, 0, 45))
        self.assertEqual(task["date"], task["start_at"].date())
        self.assertEqual((task["duration_min"], task["notes"]), (60, "Notes"))
        self.ctx.triggered_id = "calendar-undo"
        restored = self.change(None, 1, None, None, result[1], None, "u")
        self.assertTrue(restored[2])
        self.assertEqual(load_task_db(1, "u")["start_at"], datetime(2026, 1, 1, 9))

    def test_resize_both_edges_rejects_stale_undo_and_foreign_changes(self):
        self.save("09:00", "10:00")
        first = self.drop("start", 555)
        self.assertEqual(load_task_db(1, "u")["duration_min"], 45)
        self.drop("end", 630)
        self.assertTrue(self.drop("end", 660, user="v")[-1])
        self.ctx.triggered_id = "calendar-undo"
        stale = self.change(None, 1, None, None, first[1], None, "u")
        self.assertIn("changed", stale[-1])
        self.assertEqual(load_task_db(1, "u")["duration_min"], 75)

    def test_drop_checks_conflicts_again_on_confirmation(self):
        self.save("09:00", "10:00")
        self.save("11:00", "12:00")
        result = self.drop("move", 630)
        self.assertTrue(result[4])
        self.ctx.triggered_id = "calendar-drop-cancel"
        self.assertFalse(self.change(None, None, None, 1, None, result[3], "u")[4])
        self.assertEqual(load_task_db(1, "u")["start_at"].hour, 9)
        result = self.drop("move", 630)
        self.save("10:00", "11:00")
        self.ctx.triggered_id = "calendar-drop-confirm"
        again = self.change(None, None, 1, None, None, result[3], "u")
        self.assertTrue(again[4])
        final = self.change(None, None, 2, None, None, again[3], "u")
        self.assertEqual(final[0]["event_type"], "update")
        self.assertEqual(load_task_db(1, "u")["start_at"], datetime(2026, 1, 1, 10, 30))

    def test_drop_checks_boundaries_and_preserves_seconds(self):
        now = datetime(2026, 1, 2)
        task = dict(start_at=datetime(2026, 1, 1, 9, 0, 30), end_at=datetime(2026, 1, 1, 10), duration_min=60)
        change = dict(action="move", minute=615, day="2026-01-01",
                      expected=[task["start_at"].isoformat(), task["end_at"].isoformat()])
        self.assertEqual(changed_times(task, change, now)["end_at"], datetime(2026, 1, 1, 11, 14, 30))
        for invalid in [dict(action="start"), dict(minute=616), dict(day="2026-01-02")]:
            with self.assertRaises(ValueError):
                changed_times(task, {**change, **invalid}, now)

    def test_month_and_header_navigation(self):
        self.ctx.triggered_id = "calendar-month"
        self.assertEqual(self.navigate(None, None, "2026-02", "2026-01-26")[0], "2026-02-01")
        self.ctx.triggered_id = "calendar-jump"
        self.assertEqual(self.navigate({"day": "2026-02-02"}, None, None, "2026-01-30"),
                         ("2026-02-02", "2026-02"))

    def start_timer(self, day, clock, warning=None):
        self.ctx.triggered_id = "calendar-save"
        return self.submit(1, None, None, True, None, warning, "u", day, clock,
                           day, "10:00", "1", "30", 1, " Code ", " Testing ", "Notes")

    def test_start_now_ignores_completed_fields_and_prevents_duplicate(self):
        before = datetime.now()
        result = self.start_timer(before.date().isoformat(), "")
        self.assertEqual(result[-1]["event_type"], "start")
        timer = load_current_task("u")
        self.assertGreaterEqual(timer["started_epoch"], before.timestamp())
        self.assertEqual((timer["activity"], timer["notes"]), ("Testing", "Notes"))
        self.assertIs(self.start_timer("2026-01-01", "09:00")[-1], no_update)
        self.assertEqual(load_current_task("u")["token"], timer["token"])
        self.assertEqual(self.count(), 0)

    def test_backdated_timer_requires_confirmation_for_same_start(self):
        self.save("09:00", "10:00")
        result = self.start_timer("2026-01-01", "09:30")
        self.assertEqual(result[3], "Start Anyway")
        changed = self.start_timer("2026-01-01", "09:45", result[2])
        self.assertIsNone(load_current_task("u"))
        confirmed = self.start_timer("2026-01-01", "09:45", changed[2])
        self.assertEqual(confirmed[-1]["date"], "2026-01-01")
        self.assertEqual(load_current_task("u")["started_epoch"], datetime(2026, 1, 1, 9, 45).timestamp())
        self.assertEqual(self.count(), 1)

    def test_timer_rejects_future_and_missing_historical_time(self):
        for day, clock in [("2099-01-01", "11:00"), ("2026-01-01", "")]:
            result = self.start_timer(day, clock)
            self.assertEqual(result[3], "Start Task")
            self.assertIs(result[-1], no_update)
        self.assertIsNone(load_current_task("u"))

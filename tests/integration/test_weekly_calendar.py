import unittest
from datetime import date, datetime, timedelta
from unittest.mock import patch

from dash import Dash
import pandas as pd
from sqlalchemy import create_engine

from src.callbacks.pages.calendar import register_calendar_callbacks
from src.data_access.db import load_calendar_tasks
from src.layout.shared_components.week_calendar import day_segments, week_calendar
from src.logic.pages.calendar import week_start


class TestWeeklyCalendar(unittest.TestCase):
    def test_presets_and_custom_navigation_cross_year(self):
        today = date(2026, 1, 1)
        self.assertEqual(week_start("this-week", today), date(2025, 12, 29))
        self.assertEqual(week_start("last-week", today), date(2025, 12, 22))
        self.assertEqual(week_start("last-seven", today), date(2025, 12, 25))
        custom = date(2025, 12, 31)
        following = week_start("next-week", today, custom)
        self.assertEqual(following, date(2026, 1, 7))
        self.assertEqual(week_start("prev-week", today, following), custom)
        self.assertEqual(week_start("this-week", date(2026, 1, 4)), date(2025, 12, 29))

    def test_query_boundaries_and_overnight_segments(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE user_categories (category_id, user_id, category_name)")
            conn.exec_driver_sql("CREATE TABLE task_data (task_id, user_id, start_at, end_at, category_id, subcategory, activity)")
            conn.exec_driver_sql("""
                INSERT INTO task_data (task_id, user_id, start_at, end_at) VALUES
                (1, 'u', '2026-05-17 23:00:00', '2026-05-18 00:00:00'),
                (2, 'u', '2026-05-17 23:30:00', '2026-05-18 00:30:00'),
                (3, 'u', '2026-05-24 23:00:00', '2026-05-25 01:00:00'),
                (4, 'u', '2026-05-25 00:00:00', '2026-05-25 01:00:00'),
                (5, 'other', '2026-05-19 10:00:00', '2026-05-19 11:00:00')
            """)
        monday = date(2026, 5, 18)
        with patch("src.data_access.db.load_sql_engine", return_value=engine):
            tasks = load_calendar_tasks("u", monday, monday + timedelta(days=7))
        self.assertEqual(list(tasks.task_id), [2, 3])
        self.assertEqual(list(day_segments(tasks, monday).display_duration_min), [30])
        self.assertEqual(list(day_segments(tasks, date(2026, 5, 24)).display_duration_min), [60])

    def test_overlap_only_narrows_connected_blocks(self):
        day = date(2026, 5, 18)
        tasks = pd.DataFrame([
            dict(task_id=i, category="Work", subcategory="Test", activity="A",
                 start_at=datetime(2026, 5, 18, a), end_at=datetime(2026, 5, 18, b))
            for i, (a, b) in enumerate([(8, 10), (9, 11), (11, 12)])
        ])
        segments = day_segments(tasks, day)
        self.assertEqual(list(segments.lanes), [2, 2, 1])
        self.assertEqual(list(segments.track), [0, 1, 0])

    def test_empty_week_has_seven_days(self):
        view = week_calendar(date.today(), pd.DataFrame(), {}, datetime.now())
        grid = view.children[0].children[0]
        self.assertEqual(len([c for c in grid.children if "week-day" in c.className]), 7)

    def test_now_marker_with_no_running_task(self):
        app = Dash(__name__)
        register_calendar_callbacks(app)
        key = next(k for k in app.callback_map if "weekly-range" in k)
        load = app.callback_map[key]["callback"].__wrapped__
        module = "src.callbacks.pages.calendar"
        with patch(module + ".load_current_task", return_value=None), \
                patch(module + ".load_category_palette", return_value={}), \
                patch(module + ".load_calendar_tasks", return_value=pd.DataFrame()):
            for offset in (0, -7):
                start = date.today() + timedelta(days=offset)
                _, _, disabled = load(start.isoformat(), "u", None, None)
                self.assertEqual(disabled, offset != 0)
                now = datetime.combine(date.today(), datetime.min.time()) + timedelta(hours=12)
                grid = week_calendar(start, pd.DataFrame(), {}, now).children[0].children[0]
                markers = [b for c in grid.children if "week-day" in c.className
                           for b in c.children if b.className == "week-now"]
                self.assertEqual(len(markers), int(offset == 0))
                if markers:
                    self.assertEqual(markers[0].style["top"], "50.0%")
                    self.assertIsNone(markers[0].children)

    def test_live_task_updates_without_reloading_history(self):
        app = Dash(__name__)
        register_calendar_callbacks(app)
        key = next(k for k in app.callback_map if "weekly-range" in k)
        load = app.callback_map[key]["callback"].__wrapped__
        render = app.callback_map["weekly-calendar.children"]["callback"].__wrapped__
        module = "src.callbacks.pages.calendar"
        running = dict(started_epoch=datetime.now().timestamp() - 300, activity="Write",
                       category_id=1, category_name="Work", subcategory="Docs")
        with patch(module + ".load_current_task", return_value=running), \
                patch(module + ".load_category_palette", return_value={"Work": "#123456"}), \
                patch(module + ".load_calendar_tasks", return_value=pd.DataFrame()) as query:
            _, data, disabled = load(date.today().isoformat(), "u", None, None)
            self.assertFalse(disabled)
            for tick in [0, 1]:
                grid = render(data, tick).children[0].children[0]
                self.assertTrue(any(b.className.endswith("running") for c in grid.children
                                    if "week-day" in c.className for b in c.children))
            query.assert_called_once()

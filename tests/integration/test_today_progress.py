"""Same-time comparisons using synthetic intervals in an isolated database."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from dash import Dash

from src.callbacks.pages.home import register_home_callbacks
from src.data_access.current_task import start_current_task
from src.data_access.screen_budget import home_settings, save_settings
from src.layout.pages.today_progress import progress_card
from src.logic.pages.today_progress import load_progress, progress_rows
from tests.integration.test_current_task import timer_test_engine


NOW = datetime(2026, 5, 29, 12, 30)


class TodayProgress(unittest.TestCase):
    def test_average_order_with_fixed_summary_and_bottom_rows(self):
        today = NOW.date()
        entries = [(today, "A", 60), (today, "B", 120), (today, "Screen", 180), (today, "Sleep", 480)]
        rows, _ = progress_rows([], NOW, metrics=entries)
        self.assertEqual([r.name for r in rows], ["Productivity", "B", "A", "Screen", "Sleep"])

        for days_ago in (1, 2):
            day = today - timedelta(days=days_ago)
            entries.extend([(day, "A", 30), (day, "B", 30), (day, "C", 90), (day, "Sleep", 480)])
        rows, _ = progress_rows([], NOW, metrics=entries)
        self.assertEqual([r.name for r in rows], ["Productivity", "C", "B", "A", "Screen", "Sleep"])

    def test_weekend_ranking_uses_the_selected_reference_days(self):
        saturday = NOW + timedelta(days=1)
        intervals = []
        for offset in range(1, 29):
            end = saturday - timedelta(days=offset)
            weekend = end.weekday() >= 5
            intervals.extend([
                ("A", end - timedelta(hours=1 if weekend else 5), end),
                ("B", end - timedelta(hours=3 if weekend else 1), end),
                ("A", end + timedelta(hours=1), end + timedelta(hours=6)),
            ])

        app = Dash(__name__)
        register_home_callbacks(app)
        refresh = next(v["callback"].__wrapped__ for k, v in app.callback_map.items() if "progress-body.children" in k)
        with patch("src.callbacks.pages.home.load_progress") as load, \
             patch("src.callbacks.pages.home.fetch_user_categories_sort_order_rows", return_value=[]):
            load.side_effect = lambda user, now, **options: progress_rows(intervals, saturday, **options)
            with patch("src.callbacks.pages.home.datetime") as clock:
                clock.now.return_value = saturday
                caption, table = refresh("today", 0, None, "u", "u")
            rows = table.children.children[1].children
            names = [row.children[0].children.children for row in rows]
            self.assertEqual(names, ["Productivity", "B", "A"])
            self.assertIn("8 prior weekend days", caption.children)
            self.assertEqual(rows[1].children[3].children, "3.00")

            caption, table = refresh("week", 0, None, "u", "u")
            self.assertIn("4 prior weeks", caption.children)
            self.assertIn("This week", str(table))

    def test_week_to_date_clips_the_final_day_and_counts_full_earlier_days(self):
        now = datetime(2026, 5, 27, 12)  # Wednesday
        intervals, metrics = [], []
        for offset in range(6):
            cutoff = now - timedelta(weeks=offset)
            monday = cutoff - timedelta(days=2)
            intervals.extend([
                ("A", monday + timedelta(hours=6), monday + timedelta(hours=8)),
                ("B", cutoff - timedelta(hours=1), cutoff + timedelta(hours=3)),
                ("Later", cutoff + timedelta(days=1), cutoff + timedelta(days=1, hours=3)),
            ])
            metrics.extend([(monday.date(), "A", 60), (cutoff.date(), "B", 120),
                            (cutoff.date(), "Sleep", 480)])
        rows, count = progress_rows(intervals, now, metrics=metrics, weekly=True)
        self.assertEqual(count, 4)
        self.assertEqual([(r.name, r.today, r.average) for r in rows], [
            ("Productivity", 6, 5), ("A", 3, 3), ("B", 3, 2), ("Sleep", 8, 8),
        ])

    def test_week_boundaries_and_empty_weeks(self):
        monday = datetime(2026, 6, 1)
        overnight = [("A", monday - timedelta(hours=1), monday + timedelta(hours=2))]
        rows, count = progress_rows(overnight, monday + timedelta(hours=1), weekly=True)
        self.assertEqual((rows[0].today, rows[0].average, count), (1, None, 0))
        sunday = monday + timedelta(days=6, hours=12)
        metrics = [(monday.date() - timedelta(weeks=n), "B", n * 60) for n in (1, 2, 4, 5)]
        rows, count = progress_rows([], sunday, metrics=metrics, weekly=True)
        self.assertEqual(count, 3)
        self.assertAlmostEqual(rows[0].average, 7 / 3)

    def test_completed_and_partial_tasks_use_same_cutoff(self):
        intervals = [
            ("A", NOW - timedelta(hours=2), NOW + timedelta(hours=1)),
            ("B", NOW - timedelta(hours=1), NOW),
            ("Sleep", NOW - timedelta(hours=4), NOW - timedelta(hours=3)),
            ("Screen", NOW - timedelta(hours=3), NOW),
            ("A", NOW - timedelta(days=1, hours=2), NOW - timedelta(days=1)),
            ("A", NOW - timedelta(days=7, hours=1), NOW - timedelta(days=7) + timedelta(hours=3)),
            ("A", NOW - timedelta(days=28) + timedelta(hours=1), NOW - timedelta(days=28) + timedelta(hours=3)),
            ("A", NOW - timedelta(days=29, hours=5), NOW - timedelta(days=29)),
        ]
        rows, count = progress_rows(intervals, NOW)
        self.assertEqual(count, 3)
        self.assertEqual((rows[0].today, rows[0].average), (3, 1))
        self.assertEqual({r.name: r.today for r in rows[1:]}, {"A": 2, "B": 1, "Sleep": 1, "Screen": 3})

    def test_matching_uses_all_weekdays_or_both_weekend_days(self):
        for offset in range(7):
            now = NOW + timedelta(days=offset)
            weekend = now.weekday() >= 5
            intervals = []
            for days_ago in range(30):
                end = now - timedelta(days=days_ago)
                hours = 2 if end.weekday() >= 5 else 1
                intervals.append(("A", end - timedelta(hours=hours), end))
            rows, count = progress_rows(intervals, now)
            self.assertEqual(count, 8 if weekend else 20)
            self.assertEqual(rows[0].average, 2 if weekend else 1)
            self.assertEqual(rows[0].today, rows[0].average)

    def test_progress_has_only_the_view_toggle(self):
        card = progress_card("u")
        self.assertNotIn("progress-period", str(card))
        self.assertIn("Week to date", str(card))

    def test_midnight_and_insufficient_history(self):
        midnight = NOW.replace(hour=0, minute=0)
        rows, count = progress_rows([("A", midnight - timedelta(hours=3), midnight + timedelta(hours=2))], NOW)
        self.assertEqual(count, 1)
        self.assertEqual(rows[0].today, 2)
        self.assertIsNone(rows[0].average)
        rows, count = progress_rows([], NOW)
        self.assertEqual((count, rows[0].today, rows[0].average), (0, 0, None))

    def test_metrics_use_elapsed_day_fraction_only_for_prior_days(self):
        today = NOW.date()  # Friday
        metrics = [
            (today, "A", 60), (today, "Screen", 90), (today, "Sleep", 120),
            (today - timedelta(days=1), "Sleep", 420),
            (today - timedelta(days=2), "Sleep", 540),
            (today - timedelta(days=1), "A", 120),
            (today - timedelta(days=2), "A", 240),
            (today - timedelta(days=2), "Screen", 60),
            (today - timedelta(days=6), "A", 480),  # weekend
            (today - timedelta(days=29), "A", 480),
        ]
        for hour in (0, 6, 12, 18):
            now = NOW.replace(hour=hour, minute=0)
            rows, count = progress_rows([], now, metrics)
            self.assertEqual(count, 2)
            self.assertEqual(rows[0].today, 1)
            self.assertEqual(rows[0].average, 3 * hour / 24)
            sleep = next(r for r in rows if r.name == "Sleep")
            self.assertEqual((sleep.today, sleep.average), (2, 8))
            screen = next(r for r in rows if r.name == "Screen")
            self.assertEqual(screen.today, 1.5)
            self.assertEqual(screen.average, 0.5 * hour / 24)

    def test_overnight_sleep_counts_once_on_wake_date(self):
        now = datetime(2026, 5, 30, 7)  # Saturday
        nights = []
        for days_ago, hours in [(0, 8), (6, 9), (7, 7), (1, 5)]:
            wake = now - timedelta(days=days_ago)
            nights.append(("Sleep", wake - timedelta(hours=hours), wake))
        rows, count = progress_rows(nights, now)
        self.assertEqual(count, 2)
        self.assertEqual((rows[0].today, rows[0].average), (0, 0))
        self.assertEqual((rows[1].today, rows[1].average), (8, 8))

    def test_timer_user_scope_and_visibility_preference(self):
        engine = timer_test_engine()
        self.addCleanup(engine.dispose)
        for module in ("db", "current_task"):
            self.enterContext(patch(f"src.data_access.{module}.load_sql_engine", return_value=engine))
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE metric_definitions (user_id, metric_key, category_id, to_minutes_factor)")
            conn.exec_driver_sql("CREATE TABLE daily_metric_values (user_id, metric_key, date, value_num)")
            conn.exec_driver_sql("""
                INSERT INTO metric_definitions VALUES ('u','a',1,2), ('u','b',1,NULL), ('v','a',2,10)
            """)
            conn.exec_driver_sql("""
                INSERT INTO daily_metric_values VALUES ('u','a','2026-05-29',15), ('u','b','2026-05-29',500),
                   ('v','a','2026-05-29',40), ('u','a','2026-05-28',30), ('u','a','2026-05-27',30)
            """)
            conn.exec_driver_sql("""
                INSERT INTO task_data (user_id, category_id, duration_min, start_at, end_at)
                VALUES ('u',1,20,NULL,NULL), ('v',2,60,'2026-05-29 09:00','2026-05-29 10:00'),
                       ('u',1,60,'2026-05-29 09:00','2026-05-29 10:00')
            """)
            conn.exec_driver_sql("INSERT INTO user_categories VALUES ('u', 3, 'Sleep', TRUE)")
            conn.exec_driver_sql("""
                INSERT INTO task_data (user_id, date, category_id, duration_min)
                VALUES ('u','2026-05-29',3,480), ('u','2026-05-28',3,420), ('u','2026-05-27',3,540)
            """)
        start_current_task("u", 1, "A", "B", "", NOW - timedelta(minutes=15))
        rows, count = load_progress("u", NOW)
        self.assertEqual((rows[0].today, count), (1.75, 2))
        self.assertAlmostEqual(rows[0].average, 12.5 / 24)
        sleep = next(r for r in rows if r.name == "Sleep")
        self.assertEqual((sleep.today, sleep.average), (8, 8))
        with engine.begin() as conn:
            conn.exec_driver_sql("""
                INSERT INTO task_data (user_id, category_id, date, duration_min)
                VALUES ('u',1,'2026-05-28',60), ('u',1,'2026-05-29',90),
                       ('u',1,'2026-04-27',120), ('u',1,'2026-05-08',180),
                       ('u',1,'2026-05-11',60)
            """)
        weekly, count = load_progress("u", NOW, weekly=True)
        self.assertEqual(count, 2)
        self.assertEqual((weekly[0].today, weekly[0].average), (4.75, 1.5))
        settings = home_settings("u", [], NOW.date())
        self.assertIn("progress", settings["cards"])
        settings["cards"].remove("progress")
        save_settings("u", settings, [])
        self.assertNotIn("progress", home_settings("u", [], NOW.date())["cards"])

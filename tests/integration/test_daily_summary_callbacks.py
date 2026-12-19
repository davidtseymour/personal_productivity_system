import json
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import patch

from dash import Dash, html
from dash.exceptions import PreventUpdate

from src.callbacks.pages.daily_summary import _should_skip_last_update, register_daily_summary_callbacks
from src.layout.pages.daily_summary import create_daily_summary_page
from tests.integration.test_current_task import timer_test_engine


class TestDailySummaryCallbacks(unittest.TestCase):
    def test_skip_last_update_when_date_does_not_match_selected_day(self) -> None:
        should_skip = _should_skip_last_update(
            last_update={"event_type": "create", "date": "2026-05-16", "user_id": "u1"},
            selected_date="2026-05-17",
            user_id="u1",
            triggered_id="last-update",
        )
        self.assertTrue(should_skip)

    def test_skip_last_update_when_user_does_not_match(self) -> None:
        should_skip = _should_skip_last_update(
            last_update={"event_type": "create", "date": "2026-05-17", "user_id": "u2"},
            selected_date="2026-05-17",
            user_id="u1",
            triggered_id="last-update",
        )
        self.assertTrue(should_skip)

    def test_do_not_skip_when_trigger_is_not_last_update(self) -> None:
        should_skip = _should_skip_last_update(
            last_update={"event_type": "create", "date": "2026-05-16", "user_id": "u1"},
            selected_date="2026-05-17",
            user_id="u1",
            triggered_id={"page": "daily-summary", "name": "date", "type": "date-input"},
        )
        self.assertFalse(should_skip)

    def test_do_not_skip_when_event_has_no_date(self) -> None:
        should_skip = _should_skip_last_update(
            last_update={"event_type": "update", "user_id": "u1"},
            selected_date="2026-05-17",
            user_id="u1",
            triggered_id="last-update",
        )
        self.assertFalse(should_skip)


class TestDailySummaryRanking(unittest.TestCase):
    def setUp(self):
        self.engine = engine = timer_test_engine()
        self.addCleanup(engine.dispose)
        with engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE user_categories ADD COLUMN sort_order INTEGER DEFAULT 1")
            conn.exec_driver_sql("INSERT INTO user_categories VALUES ('u',3,'Exercise',1,2),('u',4,'Sleep',1,3)")
            conn.exec_driver_sql("CREATE TABLE metric_definitions (metric_key,user_id,category_id,subcategory,to_minutes_factor)")
            conn.exec_driver_sql("CREATE TABLE daily_metric_values (metric_key,user_id,date,value_num)")
            conn.exec_driver_sql("INSERT INTO metric_definitions VALUES ('reading','u',1,'Reading',10)")
            conn.exec_driver_sql("INSERT INTO daily_metric_values VALUES ('reading','u','2026-05-17',3)")
            conn.exec_driver_sql("""
                INSERT INTO task_data (date,user_id,category_id,subcategory,activity,start_at,end_at,duration_min)
                VALUES ('2026-05-17','u',1,'Coding','Review','2026-05-17 09:00','2026-05-17 10:00',60),
                       ('2026-05-17','u',3,'Running','Run','2026-05-17 07:00','2026-05-17 07:30',30),
                       ('2026-05-17','u',4,'Sleep','Sleep','2026-05-17 00:00','2026-05-17 06:00',360)
            """)
        for module in ("db", "settings", "current_task"):
            self.enterContext(patch(f"src.data_access.{module}.load_sql_engine", return_value=engine))
        self.ctx = self.enterContext(patch("src.callbacks.pages.daily_summary.ctx"))
        app = Dash(__name__)
        register_daily_summary_callbacks(app)
        self.date_store = app.callback_map["daily-summary-date.data"]
        self.render = next(v["callback"].__wrapped__ for k, v in app.callback_map.items() if "daily-ranking" in k)

    def test_global_updates_cannot_trigger_date_store_off_page(self):
        trigger, = self.date_store["inputs"]
        self.assertEqual(json.loads(trigger["id"]), {"page": "daily-summary", "name": ["ALL"], "type": "date-input"})
        self.assertEqual(trigger["property"], "value")
        remember = self.date_store["callback"].__wrapped__
        self.assertEqual(remember(["2026-05-17"], "u"), {"date": "2026-05-17", "user": "u"})

    def test_unmounted_date_picker_does_not_refresh_or_overwrite_saved_date(self):
        remember = self.date_store["callback"].__wrapped__
        for values in ([], [None], [""]):
            with self.assertRaises(PreventUpdate):
                remember(values, "u")
            with self.assertRaises(PreventUpdate):
                self.render(values, "u", {"user_id": "u"})

    def test_daily_totals_and_visible_subcategories(self):
        table, timeline, paused = self.render(["2026-05-17"], "u", None)
        self.assertEqual(table.children[0].children[1].children, "2h 0m")
        work, exercise = table.children[1].children
        self.assertEqual(work.children[0].children[2].children, "75.0%")
        self.assertEqual(work.children[0].children[-1].children, "1h 30m")
        self.assertEqual(exercise.children[0].children[-1].children, "30m")
        self.assertEqual([(item.children[0].children, item.children[-1].children)
                          for item in work.children[1].children], [("Coding", "1h 0m"), ("Reading", "30m")])
        self.assertEqual(exercise.children[1].children[0].children[0].children, "Running")
        self.assertTrue(paused)
        blocks = timeline.children[0].children.children[1].children
        self.assertEqual(len(blocks), 3)
        # The midnight Sleep entry expands the default 06:00–22:00 window to 00:00–22:00.
        self.assertAlmostEqual(float(blocks[-1].style["left"].rstrip("%")), 100 * 9 / 22)
        self.assertIn("Review", blocks[-1].title)

    def test_first_render_includes_the_report_and_complete_figure(self):
        page = create_daily_summary_page("u", "2026-05-17")
        ranking, timeline = page.children[-1].children
        self.assertEqual(ranking.children.children[0].children[1].children, "2h 0m")
        self.assertEqual(timeline["day-timeline"].children.className, "day-view")
        self.assertIn("calendar-editor", timeline)
        self.assertIn("calendar-undo", timeline)
        self.assertIn("calendar-add", timeline)

    def test_editable_timeline_uses_padded_window_and_absolute_edit_times(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql("""
                INSERT INTO task_data (date,user_id,category_id,subcategory,activity,start_at,end_at,duration_min)
                VALUES ('2026-05-19','u',1,'Coding','Early','2026-05-19 05:00','2026-05-19 06:00',60),
                       ('2026-05-19','u',1,'Coding','Late','2026-05-19 22:00','2026-05-19 23:00',60)
            """)
        _, view, _ = self.render(["2026-05-19"], "u", None)
        strip = view.children[0].children.children[1]
        self.assertEqual(getattr(strip, "data-first"), 270)
        self.assertEqual(getattr(strip, "data-last"), 1410)
        early, late = strip.children
        self.assertAlmostEqual(float(early.style["left"].rstrip("%")), 100 * 30 / 1140)
        self.assertAlmostEqual(float(late.style["width"].rstrip("%")), 100 * 60 / 1140)
        self.assertEqual(getattr(early, "data-start-minute"), 300)
        self.assertEqual(getattr(late, "data-end-minute"), 1380)

    def test_overlap_and_overnight_blocks_keep_full_edit_times(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql("""
                INSERT INTO task_data (date,user_id,category_id,subcategory,activity,start_at,end_at,duration_min)
                VALUES ('2026-05-16','u',1,'Coding','Late','2026-05-16 23:30','2026-05-17 00:30',60)
            """)
        _, view, _ = self.render(["2026-05-17"], "u", None)
        strip = view.children[0].children.children[1]
        self.assertEqual(strip.style["--tracks"], 2)
        late = next(block for block in strip.children if "Late" in block.title)
        self.assertEqual(getattr(late, "data-start-minute"), -30)
        self.assertEqual(getattr(late, "data-end-minute"), 30)
        self.assertEqual(late.style["left"], "0.0%")
        self.assertIsNone(late.children[3])
        self.assertEqual(getattr(late.children[4], "data-edge"), "end")

    def test_current_time_without_running_task_respects_selected_day_and_window(self):
        day = date(2026, 5, 20)
        with patch("src.layout.pages.daily_summary.datetime") as clock:
            for now, expected in [
                (datetime(2026, 5, 20, 14), "50.000000%"),
                (datetime(2026, 5, 20, 14, 15), "51.562500%"),
                (datetime(2026, 5, 20, 5, 59), None),
                (datetime(2026, 5, 20, 22, 1), None),
                (datetime(2026, 5, 21, 14), None),
            ]:
                clock.now.return_value = now
                _, view, paused = self.render([day.isoformat()], "u", None)
                strip = view.children[0].children.children[1]
                markers = [item for item in strip.children if item.className == "day-now"]
                self.assertEqual(paused, now.date() != day)
                self.assertEqual([m.style["left"] for m in markers], [expected] if expected else [])
                self.assertIn("No timed tasks", str(view))

    def test_running_block_is_editable_but_has_no_resize_handles(self):
        task = dict(category_id=1, category_name="Work", subcategory="Coding", activity="Draft",
                    started_epoch=(datetime.now() - timedelta(minutes=20)).timestamp())
        with patch("src.layout.pages.daily_summary.load_current_task", return_value=task):
            _, view, paused = self.render([date.today().isoformat()], "u", None)
        self.assertFalse(paused)
        blocks = view.children[0].children.children[1].children
        running = next(b for b in blocks if "running" in b.className)
        self.assertEqual(getattr(running, "data-task"), "-1")
        self.assertEqual(running.children[-2:], [None, None])

    def test_date_is_the_only_filter(self):
        page = create_daily_summary_page("u", "2026-05-17")
        self.assertNotIn("daily-category", page)
        self.assertEqual(page.children[-1].children[0].id, "daily-ranking")
        report, *_ = self.render(["2026-05-17"], "u", None)
        for group in report.children[1].children:
            self.assertIsInstance(group.children[0].children[0], html.Span)
            for row in group.children[1].children:
                self.assertIsInstance(row.children[0], html.Span)

    def test_breakdown_is_scoped_by_category_user_and_selected_date(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql("""
                INSERT INTO task_data (date,user_id,category_id,subcategory,duration_min) VALUES
                ('2026-04-17','u',1,'Reading',99), ('2026-05-16','u',1,'Reading',10),
                ('2026-05-17','u',1,'Reading',15), ('2026-05-17','u',3,'Reading',20),
                ('2026-05-18','u',1,'Reading',99), ('2026-05-17','v',1,'Reading',99)
            """)
        report, *_ = self.render(["2026-05-17"], "u", None)
        readings = {group.children[0].children[0].children: item.children[-1].children
                    for group in report.children[1].children for item in group.children[1].children
                    if item.children[0].children == "Reading"}
        self.assertEqual(readings, {"Work": "45m", "Exercise": "20m"})

    def test_empty_day_clears_timeline(self):
        message, timeline, paused = self.render(["2026-05-20"], "u", None)
        self.assertEqual(message.children, "No entries for this day.")
        strip = timeline.children[0].children.children[1]
        self.assertEqual(strip.children, [])
        self.assertEqual(getattr(strip, "data-first"), 360)
        self.assertEqual(getattr(strip, "data-last"), 1320)
        self.assertEqual(getattr(strip, "data-date"), "2026-05-20")
        self.assertTrue(paused)


if __name__ == "__main__":
    unittest.main()

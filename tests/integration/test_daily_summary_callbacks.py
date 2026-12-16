import json
import unittest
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
        for module in ("db", "settings"):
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
        table, timeline = self.render(["2026-05-17"], "u", None)
        self.assertEqual(table.children[0].children[1].children, "2h 0m")
        work, exercise = table.children[1].children
        self.assertEqual(work.children[0].children[2].children, "75.0%")
        self.assertEqual(work.children[0].children[-1].children, "1h 30m")
        self.assertEqual(exercise.children[0].children[-1].children, "30m")
        self.assertEqual([(item.children[0].children, item.children[-1].children)
                          for item in work.children[1].children], [("Coding", "1h 0m"), ("Reading", "30m")])
        self.assertEqual(exercise.children[1].children[0].children[0].children, "Running")
        self.assertFalse(timeline.layout.legend.itemclick)
        self.assertFalse(timeline.layout.legend.itemdoubleclick)

    def test_first_render_includes_the_report_and_complete_figure(self):
        page = create_daily_summary_page("u", "2026-05-17")
        ranking, timeline = page.children[-1].children
        self.assertEqual(ranking.children.children[0].children[1].children, "2h 0m")
        figure = timeline.children[1].children.figure
        self.assertTrue(figure.data)
        self.assertIsNotNone(figure.layout.height)

    def test_date_is_the_only_filter(self):
        page = create_daily_summary_page("u", "2026-05-17")
        self.assertNotIn("daily-category", page)
        self.assertEqual(page.children[-1].children[0].id, "daily-ranking")
        report, *_ = self.render(["2026-05-17"], "u", None)
        for group in report.children[1].children:
            self.assertIsInstance(group.children[0].children[0], html.Span)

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
        message, timeline = self.render(["2026-05-20"], "u", None)
        self.assertEqual(message.children, "No entries for this day.")
        self.assertFalse(timeline.data)
        self.assertEqual(timeline.layout.height, 60)


if __name__ == "__main__":
    unittest.main()

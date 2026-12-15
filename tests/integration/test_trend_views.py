import unittest
from unittest.mock import patch

from dash import Dash, dcc

from src.callbacks.layout import register_layout_callbacks
from src.callbacks.pages.patterns_trends import register_trends_callbacks
from src.layout.navigation import create_left_navigation
from src.logic.pages.patterns_trends import BUTTON_TO_DAYS, plot_cat_from_store
from src.logic.pages.trend_views import summary_rows
from tests.integration.test_current_task import timer_test_engine


class TestTrendViews(unittest.TestCase):
    def setUp(self):
        engine = timer_test_engine()
        self.addCleanup(engine.dispose)
        self.enterContext(patch("src.data_access.db.load_sql_engine", return_value=engine))
        self.enterContext(patch("src.data_access.settings.load_sql_engine", return_value=engine))
        with engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE user_categories ADD COLUMN sort_order INTEGER DEFAULT 0")
            conn.exec_driver_sql("""
                INSERT INTO task_data (user_id, category_id, date, subcategory, duration_min) VALUES
                ('u', 1, '2025-12-21', 'Outside', 900),
                ('u', 1, '2025-12-22', 'Planning', 90),
                ('u', 1, '2025-12-29', 'Review', 120),
                ('u', 1, '2026-01-04', 'Review', 60),
                ('u', 1, '2026-01-05', 'Outside', 900),
                ('v', 2, '2026-01-04', 'Other', 900)
            """)
            conn.exec_driver_sql("""
                CREATE TABLE metric_definitions (metric_key, user_id, category_id, subcategory, to_minutes_factor)
            """)
            conn.exec_driver_sql("CREATE TABLE daily_metric_values (metric_key, user_id, date, value_num)")
            conn.exec_driver_sql("INSERT INTO metric_definitions VALUES ('m', 'u', 1, NULL, 15)")
            conn.exec_driver_sql("""
                INSERT INTO daily_metric_values VALUES ('m', 'u', '2026-01-04', 2), ('m', 'u', '2026-01-05', 9)
            """)

        app = Dash(__name__)
        register_layout_callbacks(app)
        register_trends_callbacks(app)
        self.history = next(v["callback"].__wrapped__ for k, v in app.callback_map.items() if "trend-chart.figure" in k)
        self.route = app.callback_map["page-content.children"]["callback"].__wrapped__
        self.summary = app.callback_map["trend-summary.children"]["callback"].__wrapped__

    def test_only_ranked_report_is_in_navigation(self):
        with patch("src.layout.navigation.get_users", return_value={}):
            links = [getattr(c, "href", "") for c in create_left_navigation()._traverse()]
        self.assertEqual([link for link in links if link.startswith("/patterns_trends")], ["/patterns_trends"])
        for path in ("/patterns_trends/history", "/patterns_trends/split"):
            self.assertIn("404", self.route(path, "u").children.children)

    def test_ranked_history_and_periods(self):
        page = self.route("/patterns_trends", "u")
        graph = next(c for c in page._traverse() if isinstance(c, dcc.Graph))
        self.assertEqual([trace.name for trace in graph.figure.data], ["Work"])
        periods = next(c for c in page._traverse() if getattr(c, "id", None) == "trend-period")
        self.assertEqual({o["value"] for o in periods.options}, {str(v) for v in BUTTON_TO_DAYS.values()})
        source = page.children[0].data
        for category in ("all", "1"):
            self.assertTrue(self.summary("-1", category, source))
        self.assertIn("No entries", self.summary("-1", "missing", source).children)

    def test_category_and_subcategory_values_match_both_original_charts(self):
        page = self.route("/patterns_trends", "u")
        source = page.children[0].data
        store, names, colors = source["summary"], source["names"], source["colors"]
        self.assertEqual(store["-1"]["days_present"], 5)
        self.assertEqual(store["-1"]["by_category_hours"], {"1": 37.25})
        for category in (None, "1"):
            rows = summary_rows(store["-1"], names, category, colors)
            original = plot_cat_from_store(store, names, "-1", category, colors=colors)
            self.assertEqual([row.name for row in rows], list(original.data[0].x))
            self.assertEqual([row.total for row in rows], list(original.data[0].y))
            self.assertEqual([row.weekly for row in rows], list(original.data[1].y))

    def test_ranked_shares_and_totals(self):
        page = self.route("/patterns_trends/ranked", "u")
        table = self.summary("-1", "all", page.children[0].data)
        self.assertEqual(table.children[1].children[0].children[1].children, "100.0%")
        self.assertEqual(table.children[2].children.children[2].children, "37.25 h")

    def test_shared_selection_is_user_specific(self):
        saved = {"user": "u", "category": "1", "period": "14"}
        for user, expected in [("u", "1"), ("v", "all")]:
            page = self.route("/patterns_trends", user, saved)
            selected = next(c for c in page._traverse() if getattr(c, "id", None) == "trend-category")
            self.assertEqual(selected.value, expected)

    def test_main_page_and_ranked_alias_highlight_and_reset(self):
        for path in ("/patterns_trends", "/patterns_trends/ranked"):
            source = self.route(path, "u").children[0].data
            table = self.summary("-1", "all", source)
            button = table.children[1].children[0].children[0].children[0]
            self.assertEqual(button.id, {"type": "trend-focus", "category": "1"})
            source.update(names={"1": "Work", "3": "Reading"}, series=["Work", "Reading"])
            for selected, expected in [("1", [1, .16]), ("all", [1, 1])]:
                patch, hidden, _ = self.history(selected, source)
                self.assertEqual(hidden, selected == "all")
                ops = patch.to_plotly_json()["operations"]
                self.assertEqual([op["params"]["value"] for op in ops if op["location"][-1] == "opacity"], expected)

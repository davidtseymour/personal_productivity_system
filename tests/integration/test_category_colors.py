import unittest
from datetime import date, datetime
from unittest.mock import patch

import pandas as pd
from sqlalchemy import create_engine

from src.data_access.settings import persist_category_settings_changes
from src.layout.pages.settings import edit_categories_content
from src.layout.shared_components.week_calendar import week_calendar
from src.logic.pages.category_colors import PLOTLY_COLORWAY, load_category_palette, tint_hex_color
from src.logic.pages.daily_summary import make_stacked_subcategory_fig
from src.logic.pages.daily_summary_timeline import build_timeline_figure
from src.logic.pages.patterns_trends import plot_cat_from_store, plot_ts


class TestCategoryColors(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        self.enterContext(patch("src.data_access.settings.load_sql_engine", return_value=self.engine))
        with self.engine.begin() as conn:
            conn.connection.create_function("btrim", 1, str.strip, deterministic=True)
            conn.connection.create_function("now", 0, lambda: datetime.now().isoformat())
            conn.exec_driver_sql("""
                CREATE TABLE user_categories (category_id INTEGER PRIMARY KEY, user_id TEXT,
                    category_name TEXT, is_active BOOLEAN, sort_order INTEGER, updated_at TEXT)
            """)
            conn.exec_driver_sql("""
                CREATE UNIQUE INDEX category_name ON user_categories (user_id, lower(btrim(category_name)))
            """)
            conn.exec_driver_sql("""
                INSERT INTO user_categories VALUES
                (1, 'u', 'Work', TRUE, 1, NULL), (2, 'u', 'Home', TRUE, 2, NULL),
                (3, 'v', 'Work', TRUE, 1, NULL), (4, 'u', 'Old', FALSE, 0, NULL)
            """)

    def save(self, colors, edits=None, drafts=None):
        persist_category_settings_changes(user_id="u", category_edits=edits, category_drafts=drafts, colors=colors)

    def test_saved_and_draft_pickers_offer_the_original_palette(self):
        self.save({"1": "#123456"})
        content = edit_categories_content("u", draft_rows=[{"row_id": "draft"}])
        nodes = [node for root in content for node in [root, *root._traverse()]]
        presets = next(node for node in nodes if getattr(node, "id", None) == "category-color-presets")
        self.assertEqual([option.value for option in presets.children], PLOTLY_COLORWAY)
        pickers = [node for node in nodes if getattr(node, "type", None) == "color"]
        self.assertEqual(len(pickers), 4)
        self.assertTrue(all(picker.list == presets.id for picker in pickers))
        self.assertEqual(next(p.value for p in pickers if p.id["key"] == "1"), "#123456")

    def test_existing_database_and_user_scoping(self):
        self.assertEqual(load_category_palette("u")["Work"], PLOTLY_COLORWAY[0])
        self.save({"1": "#ab1234", "3": "#000000"})
        self.save({}, edits={"1": dict(category_name="Study", is_staged=True)})
        colors = load_category_palette("u")
        self.assertEqual(colors["Study"], "#AB1234")
        self.assertEqual(colors["Home"], PLOTLY_COLORWAY[1])
        self.assertEqual(load_category_palette("v")["Work"], PLOTLY_COLORWAY[0])

    def test_draft_and_invalid_color_rollback(self):
        self.save({"draft": "#220099"}, drafts=[dict(row_id="draft", category_name="Reading", is_staged=True)])
        self.assertEqual(load_category_palette("u")["Reading"], "#220099")
        with self.assertRaises(ValueError):
            self.save({"1": "#222222", "2": "invalid"})
        self.assertEqual(load_category_palette("u")["Work"], PLOTLY_COLORWAY[0])

    def test_saved_color_reaches_calendar_and_charts(self):
        self.save({"1": "#123456"})
        colors = load_category_palette("u")
        day = date(2026, 1, 1)
        rows = pd.DataFrame([dict(task_id=1, category_id=1, category="Work", subcategory="Coding",
                                  activity="Review", total_minutes=60, start_at=datetime(2026, 1, 1, 9),
                                  end_at=datetime(2026, 1, 1, 10))])
        timeline = build_timeline_figure(rows, day, category_colors=colors)
        self.assertEqual(timeline.data[0].marker.color, tint_hex_color("#123456", .18))
        grid = week_calendar(day, rows, colors, datetime(2026, 1, 1, 12)).children[0].children[0]
        first_day = next(c for c in grid.children if "week-day" in c.className)
        self.assertEqual(first_day.children[0].style["--category"], timeline.data[0].marker.color)
        self.assertEqual(make_stacked_subcategory_fig(rows, colors).data[0].marker.color[0], "#123456")
        series = pd.DataFrame({"date": [day], 1: [60]})
        self.assertEqual(plot_ts(series, {1: "Work"}, colors=colors).data[0].line.color, "#123456")
        store = {"1": {"days_present": 1, "by_category_hours": {"1": 1}}}
        for trace in plot_cat_from_store(store, {"1": "Work"}, "1", colors=colors).data:
            self.assertEqual(trace.marker.color[0], "#123456")

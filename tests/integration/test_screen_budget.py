"""Screen budget and Home tests use synthetic tasks, dates and metric readings."""

import unittest
from datetime import date, timedelta
from fractions import Fraction
from unittest.mock import patch

from src.data_access.screen_budget import home_settings, load_budget, save_settings
from src.layout.pages.home import budget_summary, home_cards, metric_specs, settings_fields, visible_cards
from src.logic.pages.patterns_trends import time_series, trend_start
from src.logic.screen_budget import calculate_budget, default_settings, logged_usage, validate_settings
from tests.integration.test_current_task import timer_test_engine


FIRST = date(2026, 1, 1)
SECOND = FIRST + timedelta(days=1)
THIRD = SECOND + timedelta(days=1)
CATEGORIES = [
    {"category_id": 1, "category_name": "Work"},
    {"category_id": 3, "category_name": "Screen"},
    {"category_id": 4, "category_name": "Sleep"},
]


class BudgetMath(unittest.TestCase):
    def setUp(self):
        self.settings = default_settings(CATEGORIES, FIRST)

    def budget(self, today, productive, usage):
        metrics = {day: [dict(category_id=3, subcategory="Source A", minutes=value)]
                   for day, value in usage.items()}
        return calculate_budget(self.settings, today, productive, {}, metrics)

    def test_daily_net_before_cap_and_carryover(self):
        days = self.budget(THIRD, {FIRST: 2399, SECOND: 120}, {FIRST: 0, SECOND: 10, THIRD: 15})
        self.assertEqual([d.balance for d in days], [Fraction(2399, 4), 600, 585])
        self.settings.update(opening=600)
        day = self.budget(FIRST, {FIRST: 60}, {FIRST: 15})[0]
        self.assertEqual(day.balance, 600)

    def test_debt_only_warns(self):
        days = self.budget(SECOND, {}, {FIRST: 180, SECOND: 500})
        self.assertEqual([d.balance for d in days], [-180, -680])
        self.assertIn("debt warning", str(budget_summary(days[:1], self.settings)))
        self.assertIn("debt warning", str(budget_summary(days, self.settings)))

    def test_unlogged_usage_carries_credit_forward(self):
        days = self.budget(THIRD, {SECOND: 60}, {FIRST: 20})
        self.assertEqual([d.balance for d in days], [-20, -5, -5])
        self.assertEqual(days[1].earned, 15)
        self.assertEqual(days[1].used, 0)
        self.assertEqual(days[2].used, 0)
        summary = str(budget_summary(days, self.settings))
        self.assertNotIn("Pending", summary)
        self.assertIn("0m", summary)
        self.assertNotIn("Missing screen time", summary)

    def test_settings_validation(self):
        for change in (dict(start=None), dict(ratio=0), dict(opening=601), dict(warning=1),
                       dict(cap=-5), dict(screen=[1]), dict(productive=[2]), dict(ratio=float("nan"))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_settings(self.settings | change, CATEGORIES)

    def test_all_screen_sources_and_overlapping_sessions(self):
        def task(name, start, end):
            return dict(category_id=3, subcategory=name, start_at=f"{FIRST} {start}", end_at=f"{FIRST} {end}")

        tasks = [task("Source A", "09:00", "09:45"), task("Source B", "10:00", "11:00"),
                 task("Source C", "10:30", "11:30"), task("Source D", "10:45", "10:55")]
        metrics = [dict(category_id=3, subcategory=" source a ", minutes=50),
                   dict(category_id=3, subcategory="Source E", minutes=20),
                   dict(category_id=3, subcategory="Source F", minutes=15)]
        self.assertEqual(logged_usage(tasks, metrics), 175)
        # The source a session is covered by the metric and overlaps another timed source.
        self.assertEqual(logged_usage(tasks + [task("Source B", "09:30", "10:00")], metrics), 190)
        self.assertEqual(logged_usage(tasks[:1], [metrics[0] | {"minutes": 0}]), 45)
        self.assertEqual(logged_usage([], [metrics[0] | {"minutes": None}]), 0)
        self.assertEqual(logged_usage([], [metrics[0] | {"minutes": 0}]), 0)


class BudgetStorage(unittest.TestCase):
    def setUp(self):
        self.engine = timer_test_engine()
        self.addCleanup(self.engine.dispose)
        self.enterContext(patch("src.data_access.db.load_sql_engine", return_value=self.engine))
        with self.engine.begin() as conn:
            for sql in [
                "ALTER TABLE user_categories ADD COLUMN sort_order INTEGER",
                "INSERT INTO user_categories VALUES ('u',3,'Screen',TRUE,2), ('u',4,'Sleep',TRUE,3)",
                "CREATE TABLE metric_definitions (user_id, metric_key, category_id, subcategory, to_minutes_factor)",
                "CREATE TABLE daily_metric_values (user_id, metric_key, date, value_num)",
                """INSERT INTO metric_definitions VALUES ('u','source_a',3,'Source A',1), ('u','count_a',1,'Count A',0.01),
                                                      ('v','source_a',3,'Source A',5)""",
                "ALTER TABLE metric_definitions ADD COLUMN display_name TEXT",
                "ALTER TABLE metric_definitions ADD COLUMN is_duration BOOLEAN DEFAULT FALSE",
                "ALTER TABLE metric_definitions ADD COLUMN unit TEXT",
                "ALTER TABLE metric_definitions ADD COLUMN sort_order INTEGER DEFAULT 3",
                "ALTER TABLE metric_definitions ADD COLUMN value_type TEXT",
                """INSERT INTO metric_definitions (user_id, metric_key, display_name, unit, sort_order)
                   VALUES ('u','rhr','Metric A','bpm',1), ('u','sleep_score','Metric B','score',2)""",
                """INSERT INTO daily_metric_values VALUES ('u','source_a','2026-01-01',30),
                   ('u','count_a','2026-01-01',2000), ('v','source_a','2026-01-01',999)""",
                """INSERT INTO task_data (user_id, date, category_id, subcategory, duration_min, start_at, end_at)
                   VALUES ('u','2025-12-31',1,'Before start',1000,NULL,NULL),
                          ('u','2026-01-01',1,'A',60,'2026-01-01 09:00','2026-01-01 10:00'),
                          ('u','2026-01-01',1,'B',60,'2026-01-01 09:00','2026-01-01 10:00'),
                          ('u','2026-01-01',4,'Excluded',60,NULL,NULL),
                          ('u','2026-01-01',3,'Source A',30,NULL,NULL),
                          ('u','2026-01-02',3,'Source B',15,NULL,NULL)""",
            ]:
                conn.exec_driver_sql(sql)
        self.settings = home_settings("u", CATEGORIES, FIRST)

    def balances(self):
        return [d.balance for d in load_budget("u", self.settings, SECOND)]

    def test_edits_replay_overlapping_productive_time_and_metrics(self):
        self.assertEqual(home_settings("u", CATEGORIES, SECOND)["start"], FIRST.isoformat())
        self.assertEqual(self.balances(), [5, -10])
        with self.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE task_data SET duration_min=100 WHERE subcategory='A'")
        self.assertEqual(self.balances(), [15, 0])
        with self.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE daily_metric_values SET value_num=40 WHERE user_id='u' AND metric_key='source_a'")
        self.assertEqual(self.balances(), [5, -10])

    def test_late_screen_entry_recalculates_carryover(self):
        def balances():
            return [day.balance for day in load_budget("u", self.settings, THIRD)]

        with self.engine.begin() as conn:
            conn.exec_driver_sql("DELETE FROM task_data WHERE date='2026-01-02'")
        self.assertEqual(balances(), [5, 5, 5])
        with self.engine.begin() as conn:
            conn.exec_driver_sql("INSERT INTO daily_metric_values VALUES ('u','source_a','2026-01-02',12)")
        self.assertEqual(balances(), [5, -7, -7])

    def test_reconfigure_and_save(self):
        self.settings.update(ratio=2, opening=5, productive=[4], cap=8)
        save_settings("u", self.settings, CATEGORIES)
        self.settings = home_settings("u", CATEGORIES, SECOND)
        self.assertEqual(self.balances(), [5, -10])
        self.settings.update(start=SECOND.isoformat(), opening=8)
        self.assertEqual(self.balances(), [-7])
        self.settings.update(screen=[])
        self.assertEqual(self.balances(), [8])
        self.settings.update(start=THIRD.isoformat())
        self.assertEqual(self.balances(), [])

    def test_budget_only_uses_logs_and_preserves_old_manual_totals(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE screen_daily_totals (user_id, date, minutes)")
            conn.exec_driver_sql("INSERT INTO screen_daily_totals VALUES ('u', '2026-01-01', 100)")
        self.assertEqual(self.balances(), [5, -10])
        with self.engine.connect() as conn:
            self.assertEqual(conn.exec_driver_sql("SELECT minutes FROM screen_daily_totals").scalar(), 100)
        card = home_cards("u", self.settings, SECOND)[0]
        self.assertNotIn("Total minutes", str(card))
        self.assertNotIn("Save total", str(card))

    def test_home_health_cards_preserve_existing_preferences(self):
        legacy = self.settings | {"cards": ["links"]}
        self.assertEqual(visible_cards(legacy), ["productivity", "metric:rhr", "metric:sleep_score"])
        with self.engine.begin() as conn:
            conn.exec_driver_sql("""
                INSERT INTO daily_metric_values VALUES ('u','rhr','2026-01-01',60),
                    ('u','sleep_score','2026-01-01',81), ('u','sleep_score','2026-01-02',0)
            """)
        original = home_cards("u", legacy, THIRD)
        self.assertEqual(len(original), 3)
        self.assertIn("60.0 bpm", str(original[1]))
        self.assertIn("81.0", str(original[2]))
        save_settings("u", legacy | {"cards": ["sleep_score"], "health_period": "7"}, CATEGORIES)
        saved = home_settings("u", CATEGORIES, THIRD)
        cards = home_cards("u", saved, THIRD)
        self.assertEqual(len(cards), 1)
        self.assertIn("Metric B", str(cards[0]))
        self.assertIn("7 days", str(cards[0]))
        with patch("src.layout.pages.home.metric_series") as fetch:
            home_cards("u", saved | {"cards": []}, THIRD)
            fetch.assert_not_called()

    def test_productivity_score_uses_summary_hours_independent_of_budget(self):
        legacy = self.settings | {"cards": [], "health_period": "28", "productive": []}
        # Two overlapping hours plus 20 minutes from a converted count. Sleep and Screen are excluded.
        empty, = home_cards("u", legacy, FIRST - timedelta(days=1))
        self.assertIn("No readings", str(empty))
        score, = home_cards("u", legacy, SECOND)
        self.assertIn("Productivity score", str(score))
        self.assertEqual(score.children.children[1].children[0].children, "9.50 h")
        history, = home_cards("u", legacy, THIRD)
        value, label = history.children.children[1].children
        self.assertEqual(value.children, "6.33 h")
        self.assertEqual(label.children, "Period average")
        series = time_series("u", "-1", THIRD)
        self.assertEqual(series.productivity.tolist(), [1000 / 60, 140 / 60, 0])
        self.assertAlmostEqual(series.productivity_average.iloc[-1], 1140 / 180)
        week = time_series("u", "7", THIRD)
        self.assertEqual(len(week), 7)
        self.assertEqual(week.productivity.isna().sum(), 4)
        save_settings("u", legacy, CATEGORIES)
        saved = home_settings("u", CATEGORIES, THIRD)
        self.assertNotIn("productivity", visible_cards(saved))

    def test_home_chart_period_buttons(self):
        self.assertEqual(trend_start("1m", date(2024, 3, 31)), date(2024, 2, 29))
        self.assertEqual(trend_start("1y", date(2025, 1, 1)), date(2024, 1, 1))
        settings = self.settings | {"cards": ["productivity", "rhr", "sleep_score"], "health_period": "14"}
        cards = home_cards("u", settings, THIRD)
        self.assertEqual(len(cards), 3)
        for card in cards:
            buttons = [item for item in card._traverse() if isinstance(getattr(item, "id", None), dict)]
            self.assertEqual([b.children for b in buttons], ["7D", "14D", "1M", "1Y"])
            self.assertEqual([b.children for b in buttons if "active" in b.className], ["14D"])

    def test_custom_metric_selection_units_and_user_scope(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql("""
                INSERT INTO metric_definitions (user_id, metric_key, display_name, unit, is_duration)
                VALUES ('u', 'budget', 'Custom count', 'items', FALSE),
                       ('u', 'budget_average', 'Custom duration', 'minutes', TRUE),
                       ('v', 'other', 'Private metric', 'items', FALSE)
            """)
            conn.exec_driver_sql("""
                INSERT INTO daily_metric_values VALUES
                ('u','budget','2026-01-01',0), ('u','budget','2026-01-02',8),
                ('u','budget_average','2026-01-02',90), ('v','budget','2026-01-01',120)
            """)
        specs = metric_specs("u")
        choices = settings_fields(self.settings, CATEGORIES, specs)[1]
        self.assertIn({"label": "Custom count", "value": "metric:budget"}, choices.options)
        self.assertNotIn("Private metric", str(choices))
        self.assertNotIn("metric:budget", choices.value)
        selected = ["metric:budget", "metric:budget_average", "metric:removed"]
        save_settings("u", self.settings | {"cards": selected, "health_period": "7"}, CATEGORIES)
        saved = home_settings("u", CATEGORIES, THIRD)
        count, duration = home_cards("u", saved, THIRD)
        self.assertIn("4.0 items", str(count))
        self.assertIn("1.50 h", str(duration))
        with self.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE metric_definitions SET display_name='Updated count' WHERE metric_key='budget'")
        self.assertIn("Updated count", str(home_cards("u", saved, THIRD)))

    def test_category_cards_follow_saved_ids_colors_and_daily_totals(self):
        categories = [c | {"is_active": True, "color": "#123456"} for c in CATEGORIES]
        categories.append({"category_id": 7, "category_name": "Archived", "is_active": False})
        fields = settings_fields(self.settings, categories, {})
        choices = next(field for field in fields if getattr(field, "id", None) == "home-category_cards")
        self.assertEqual([o["value"] for o in choices.options], [1, 3, 4, 7])
        self.assertEqual(choices.value, [])
        settings = self.settings | {"cards": [], "category_cards": [1, 3, 4, 7], "health_period": "7"}
        with self.assertRaises(ValueError):
            save_settings("u", settings | {"category_cards": [2]}, categories)
        save_settings("u", settings, categories)
        saved = home_settings("u", categories, THIRD)
        categories[0]["category_name"] = "Renamed"
        cards = home_cards("u", saved, THIRD, categories=categories)
        self.assertEqual(len(cards), 4)
        self.assertIn("Renamed", str(cards[0]))
        self.assertIn("No readings", str(cards[3]))
        self.assertEqual(cards[0].children.children[-1].figure.data[0].line.color, "#123456")
        daily = time_series("u", "7", THIRD, saved["category_cards"])
        self.assertEqual(daily.category_1.dropna().tolist(), [1000 / 60, 140 / 60, 0])
        self.assertEqual(daily.category_3.dropna().tolist(), [0, 1, 0.25])
        self.assertEqual(daily.category_4.dropna().tolist(), [0, 1, 0])
        self.assertEqual(daily.category_4.isna().sum(), 4)
        self.assertEqual(daily.category_4_average.iloc[-1], 1 / 3)

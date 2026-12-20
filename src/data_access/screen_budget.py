import json
from collections import defaultdict
from datetime import date
from functools import lru_cache

from sqlalchemy import bindparam, text

from src.data_access import db
from src.logic.screen_budget import calculate_budget, default_settings, validate_settings


@lru_cache(maxsize=1)
def create_home_tables(engine):
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS home_settings (
                user_id UUID PRIMARY KEY REFERENCES users(user_id),
                preferences TEXT NOT NULL
            )
        """))


def home_settings(user_id, categories, today):
    engine = db.load_sql_engine()
    create_home_tables(engine)
    with engine.begin() as conn:
        query = text("SELECT preferences FROM home_settings WHERE user_id = :user")
        params = {"user": user_id}
        saved = conn.execute(query, params).scalar()
        if saved is None:
            # Anchor the default date on first visit, even if Customize is never opened.
            params["prefs"] = json.dumps(default_settings(categories, today))
            conn.execute(text("""
                INSERT INTO home_settings (user_id, preferences) VALUES (:user, :prefs)
                ON CONFLICT (user_id) DO NOTHING
            """), params)
            saved = conn.execute(query, params).scalar_one()
    settings = json.loads(saved)
    if settings.get("cards_version", 0) < 2 and "progress" not in settings["cards"]:
        settings["cards"].append("progress")
    return settings


def save_settings(user_id, settings, categories):
    validate_settings(settings, categories)
    with db.load_sql_engine().begin() as conn:
        conn.execute(text("UPDATE home_settings SET preferences = :prefs WHERE user_id = :user"),
                     {"user": user_id, "prefs": json.dumps(settings | {"cards_version": 2})})


def load_budget(user_id, settings, today):
    start = date.fromisoformat(settings["start"])
    if start > today:
        return []
    summary = db.load_weekly_summary_minutes_by_day(user_id, start, (today - start).days + 1)
    productive = defaultdict(int)
    for row in summary.fillna({"total_minutes": 0}).itertuples():
        if row.category_id in settings["productive"]:
            productive[date.fromisoformat(str(row.date)[:10])] += round(float(row.total_minutes))

    params = {"user": user_id, "start": start, "end": today, "ids": settings["screen"]}
    tasks, metrics = defaultdict(list), defaultdict(list)
    with db.load_sql_engine().connect() as conn:
        def grouped(query, groups):
            sql = text(query).bindparams(bindparam("ids", expanding=True))
            for row in conn.execute(sql, params).mappings():
                groups[date.fromisoformat(str(row["date"]))].append(row)

        grouped("""
            SELECT date, category_id, subcategory, start_at, end_at, duration_min
            FROM task_data WHERE user_id = :user AND date BETWEEN :start AND :end
              AND category_id IN :ids
        """, tasks)
        grouped("""
            SELECT v.date, m.category_id, m.subcategory, v.value_num * m.to_minutes_factor AS minutes
            FROM daily_metric_values v JOIN metric_definitions m
              ON m.user_id = v.user_id AND m.metric_key = v.metric_key
            WHERE v.user_id = :user AND v.date BETWEEN :start AND :end
              AND m.category_id IN :ids AND m.to_minutes_factor IS NOT NULL
        """, metrics)
    return calculate_budget(settings, today, productive, tasks, metrics)

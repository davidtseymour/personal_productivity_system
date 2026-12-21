from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
import os
from typing import Any

from dateutil.relativedelta import relativedelta
from dotenv import load_dotenv
import pandas as pd
from sqlalchemy import Connection, Date, DateTime, Engine, bindparam, create_engine, text

load_dotenv()


@lru_cache(maxsize=1)
def load_sql_engine()->Engine:
    # Cacched load of the database from .env
    user = os.getenv('DB_USER')
    password = os.getenv('DB_PASSWORD')
    host = os.getenv('DB_HOST')
    port = os.getenv('DB_PORT', '5432')
    database = os.getenv('DB_NAME')

    engine = create_engine(
        f'postgresql://{user}:{password}@{host}:{port}/{database}',
        pool_pre_ping=True,
        pool_recycle=1800,
    )
    return engine



def fetch_user_categories_rows(user_id: str) -> list[dict[str, Any]]: #Main source of truth
    engine = load_sql_engine()
    sql = text("""
        SELECT category_id, category_name
        FROM user_categories
        WHERE user_id = :user_id
          AND is_active = TRUE
        ORDER BY sort_order, category_name
    """)
    with engine.connect() as conn:
        return conn.execute(sql, {"user_id": user_id}).mappings().all()

def load_category_id_to_name(user_id: str) -> dict[int, str]:
    rows = fetch_user_categories_rows(user_id)
    return {int(r["category_id"]): str(r["category_name"]) for r in rows}

def get_category_from_id(user_id: str, category_id: int) -> str | None:
    """
    Return the category name for a given active category_id owned by the user.
    Returns None if the category_id is not found (e.g., invalid, inactive, or not owned).
    """
    try:
        cid = int(category_id)
    except (TypeError, ValueError):
        return None

    rows = fetch_user_categories_rows(user_id)
    for r in rows:
        if int(r["category_id"]) == cid:
            return str(r["category_name"])
    return None





# Category-level time summaries for view trends
# These queries return (date, category, total_minutes) and are
# combined in pandas to produce unified daily category totals.

def load_category_list(user_id: str) -> list[dict[str, Any]]:
    engine = load_sql_engine()
    sql = text("""
              SELECT category_id, category_name
              FROM user_categories
              WHERE user_id = :user_id
                AND is_active = TRUE
              ORDER BY sort_order, category_name
              """)
    with engine.connect() as conn:
        rows = conn.execute(sql, {"user_id": user_id}).mappings().all()

    return [{"label": r["category_name"], "value": r["category_id"]} for r in rows]

def load_tasks_base_for_view_trend(user_id: str) -> pd.DataFrame:
    engine = load_sql_engine()
    sql = text("""
        SELECT
          date,
          category_id,
          subcategory,
          SUM(duration_min) AS total_minutes
        FROM task_data
        WHERE user_id = :user_id
          AND category_id IS NOT NULL
        GROUP BY date, category_id, subcategory
        ORDER BY date, category_id, subcategory;
    """)
    return pd.read_sql(sql, engine, params={"user_id": user_id})


def load_daily_metrics_base_for_view_trend(user_id: str) -> pd.DataFrame:
    engine = load_sql_engine()
    sql = text("""
        SELECT
            dmv.date,
            md.category_id,
            md.subcategory,
            SUM(dmv.value_num * md.to_minutes_factor) AS total_minutes
        FROM daily_metric_values dmv
        JOIN metric_definitions md
          ON dmv.metric_key = md.metric_key
         AND md.user_id = dmv.user_id
        WHERE dmv.user_id = :user_id
          AND md.category_id IS NOT NULL
          AND md.to_minutes_factor IS NOT NULL
        GROUP BY dmv.date, md.category_id, md.subcategory
        ORDER BY dmv.date, md.category_id, md.subcategory
    """)
    return pd.read_sql(sql, engine, params={"user_id": user_id})

# Weekly summary task tables

def load_calendar_tasks(user_id: str, start: date, end: date) -> pd.DataFrame:
    """Include tasks crossing either boundary of the half-open calendar window."""
    query = text("""
        SELECT t.task_id, t.category_id, c.category_name AS category,
               t.subcategory, t.activity, t.start_at, t.end_at
        FROM task_data t
        LEFT JOIN user_categories c ON c.user_id = t.user_id AND c.category_id = t.category_id
        WHERE t.user_id = :user_id AND t.start_at < :end AND t.end_at > :start
        ORDER BY t.start_at, t.task_id
    """)
    return pd.read_sql(query, load_sql_engine(), params={
        "user_id": user_id,
        "start": datetime.combine(start, datetime.min.time()),
        "end": datetime.combine(end, datetime.min.time()),
    })


def load_progress_metrics(user_id: str, start: date, end: date) -> pd.DataFrame:
    """Daily time credits by category in the half-open progress window."""
    query = text("""
        SELECT v.date, c.category_name AS category, SUM(v.value_num * m.to_minutes_factor) AS minutes, FALSE AS untimed
        FROM daily_metric_values v
        JOIN metric_definitions m ON m.user_id = v.user_id AND m.metric_key = v.metric_key
        JOIN user_categories c ON c.user_id = m.user_id AND c.category_id = m.category_id
        WHERE v.user_id = :user_id AND v.date >= :start AND v.date < :end
          AND m.to_minutes_factor IS NOT NULL AND v.value_num IS NOT NULL
        GROUP BY v.date, c.category_name
        UNION ALL
        SELECT t.date, c.category_name, SUM(t.duration_min), TRUE AS untimed
        FROM task_data t
        JOIN user_categories c ON c.user_id = t.user_id AND c.category_id = t.category_id
        WHERE t.user_id = :user_id AND t.date >= :start AND t.date < :end
          AND t.duration_min IS NOT NULL
          AND (t.start_at IS NULL OR t.end_at IS NULL)
        GROUP BY t.date, c.category_name
    """)
    return pd.read_sql(query, load_sql_engine(), params={"user_id": user_id, "start": start, "end": end})


def load_weekly_summary_table_dailies(
    user_id: str,
    selected_start_date: date | None = None,
    days: int = 7,
) -> pd.DataFrame:
    engine = load_sql_engine()
    start_date = selected_start_date or (date.today() - timedelta(days=7))
    end_date = start_date + timedelta(days=days)

    sql = text("""
        SELECT 
            dmv.date,
            md.display_name,
            dmv.value_num
        FROM daily_metric_values dmv
        JOIN metric_definitions md
          ON md.metric_key = dmv.metric_key
         AND md.user_id = dmv.user_id
        WHERE dmv.user_id = :user_id
          AND dmv.date >= :start_date
          AND dmv.date < :end_date
          AND md.is_duration = FALSE
        ORDER BY dmv.date, md.sort_order, md.display_name
    """)

    return pd.read_sql(
        sql,
        engine,
        params={"user_id": user_id, "start_date": start_date, "end_date": end_date},
    )


# New functions

def load_task_base_for_daily_summary(
    user_id: str,
    summary_date: date | str | None = None,
) -> pd.DataFrame:
    engine = load_sql_engine()
    summary_date = summary_date or date.today()
    sql = text("""
        SELECT
            category_id,
            subcategory,
            SUM(duration_min) AS total_minutes
        FROM task_data
        WHERE user_id = :user_id
          AND date = :summary_date
          AND subcategory IS NOT NULL
          AND category_id IS NOT NULL
        GROUP BY category_id, subcategory
        ORDER BY category_id, subcategory
    """)
    return pd.read_sql(sql, engine, params={"user_id": user_id, "summary_date": summary_date})

def load_metrics_base_for_daily_summary(
    user_id: str,
    summary_date: date | str | None = None,
) -> pd.DataFrame:
    engine = load_sql_engine()
    summary_date = summary_date or date.today()
    sql = text("""
               SELECT md.category_id,
                      md.subcategory,
                      SUM(dmv.value_num * md.to_minutes_factor) AS total_minutes
               FROM daily_metric_values dmv
                        JOIN metric_definitions md
                             ON dmv.metric_key = md.metric_key
                                 AND md.user_id = dmv.user_id
               WHERE dmv.user_id = :user_id
                 AND dmv.date = :summary_date
                 AND md.subcategory IS NOT NULL
                 AND md.to_minutes_factor IS NOT NULL
                 AND md.category_id IS NOT NULL
               GROUP BY md.category_id, md.subcategory
               ORDER BY md.category_id, md.subcategory
               """)
    return pd.read_sql(sql, engine, params={"user_id": user_id, "summary_date": summary_date})


def load_recent_task_data(user_id: str, n: int = 5) -> pd.DataFrame:
    engine = load_sql_engine()
    query = text("""
        SELECT
            td.task_id,
            td.start_at,
            td.end_at,
            td.duration_min,
            uc.category_name AS category,
            td.subcategory,
            td.activity
        FROM task_data td
        LEFT JOIN user_categories uc
          ON uc.user_id = td.user_id
         AND uc.category_id = td.category_id
        WHERE td.user_id = :user_id
        ORDER BY td.date DESC NULLS LAST, td.start_at DESC NULLS LAST, td.task_id DESC
        LIMIT :n
    """)
    return pd.read_sql(query, con=engine, params={"user_id": user_id, "n": int(n)},
                       parse_dates=["start_at", "end_at"])


def load_quick_log_tasks(user_id: str, *, now: datetime | None = None) -> list[dict[str, Any]]:
    """Rank active task combinations, retaining the latest spelling of each pair."""
    now = now or datetime.now(timezone.utc)
    params = {
        "user_id": user_id,
        "now": now,
        "cutoff": now - relativedelta(months=6),
        "week": now - timedelta(days=7),
        "month": now - timedelta(days=30),
        "quarter": now - timedelta(days=90),
    }
    sql = text("""
        WITH ranked AS (
            SELECT t.category_id, c.category_name, t.task_id, t.created_at,
                   TRIM(t.subcategory) AS subcategory, TRIM(t.activity) AS activity,
                   SUM(CASE
                       WHEN t.created_at >= :week THEN 5
                       WHEN t.created_at >= :month THEN 3
                       WHEN t.created_at >= :quarter THEN 2
                       ELSE 1
                   END) OVER combination AS score,
                   ROW_NUMBER() OVER (combination ORDER BY t.created_at DESC, t.task_id DESC) AS position_in_group
            FROM task_data t
            JOIN user_categories c ON c.category_id = t.category_id AND c.user_id = t.user_id
            WHERE t.user_id = :user_id AND c.is_active = TRUE
              AND t.created_at BETWEEN :cutoff AND :now
              AND TRIM(t.subcategory) <> '' AND TRIM(t.activity) <> ''
            WINDOW combination AS (
                PARTITION BY t.category_id, LOWER(TRIM(t.subcategory)), LOWER(TRIM(t.activity))
            )
        )
        SELECT category_id, category_name, subcategory, activity
        FROM ranked
        WHERE position_in_group = 1
        ORDER BY score DESC, created_at DESC, task_id DESC
        LIMIT 8
    """)
    with load_sql_engine().connect() as conn:
        return [dict(row) for row in conn.execute(sql, params).mappings()]


def load_task_suggestion_counts(user_id: str, category_id: int) -> list[dict[str, Any]]:
    """Return one row per distinct label pair, without loading notes or individual tasks."""
    sql = text("""
        SELECT TRIM(subcategory) AS subcategory, TRIM(activity) AS activity,
               COUNT(*) AS uses, MAX(task_id) AS latest_id
        FROM task_data
        WHERE user_id = :user_id AND category_id = :category_id
          AND TRIM(subcategory) <> ''
        GROUP BY TRIM(subcategory), TRIM(activity)
    """)
    with load_sql_engine().connect() as conn:
        rows = conn.execute(sql, {"user_id": user_id, "category_id": category_id})
        return [dict(row) for row in rows.mappings()]


def load_tasks_for_day(user_id: str, selected_date: date | str) -> pd.DataFrame:
    engine = load_sql_engine()
    query = text(
        """
        SELECT
            td.task_id,
            td.category_id,
            td.start_at,
            td.end_at,
            td.duration_min,
            uc.category_name AS category,
            td.subcategory,
            td.activity,
            td.notes
        FROM task_data td
        LEFT JOIN user_categories uc
          ON uc.user_id = td.user_id
         AND uc.category_id = td.category_id
        WHERE td.user_id = :user_id
          AND td.date = :selected_date
        ORDER BY td.start_at NULLS LAST, td.task_id
        """
    )
    return pd.read_sql(
        query,
        con=engine,
        params={"user_id": user_id, "selected_date": selected_date},
    )


def load_tasks_for_date_range(
    user_id: str,
    start_date: date | str,
    end_date: date | str,
) -> pd.DataFrame:
    engine = load_sql_engine()
    query = text(
        """
        SELECT
            td.task_id,
            td.date,
            td.category_id,
            td.start_at,
            td.end_at,
            td.duration_min,
            uc.category_name AS category,
            td.subcategory,
            td.activity,
            td.notes
        FROM task_data td
        LEFT JOIN user_categories uc
          ON uc.user_id = td.user_id
         AND uc.category_id = td.category_id
        WHERE td.user_id = :user_id
          AND td.date >= :start_date
          AND td.date <= :end_date
        ORDER BY td.date DESC, td.start_at DESC NULLS LAST, td.task_id DESC
        """
    )
    return pd.read_sql(
        query,
        con=engine,
        params={"user_id": user_id, "start_date": start_date, "end_date": end_date},
    )


def _require_task_range(row: dict[str, Any]) -> None:
    # Dash stores serialize datetimes as ISO strings.
    start, end = row.get("start_at"), row.get("end_at")
    if isinstance(start, str):
        start = datetime.fromisoformat(start)
    if isinstance(end, str):
        end = datetime.fromisoformat(end)
    if pd.isna(start) or pd.isna(end) or end <= start:
        raise ValueError("Completed tasks require a start time and a later end time.")


_INSERT_TASK = text("""
    INSERT INTO task_data (
        date, subcategory, activity,
        start_at, end_at, duration_min, notes, user_id, category_id
    )
    VALUES (
        :date, :subcategory, :activity,
        :start_at, :end_at, :duration_min, :notes, :user_id, :category_id
    )
""")


def insert_task(row_dict: dict[str, Any], *, connection: Connection | None = None) -> None:
    _require_task_range(row_dict)
    if connection is not None:
        connection.execute(_INSERT_TASK, row_dict)
        return
    with load_sql_engine().begin() as conn:
        conn.execute(_INSERT_TASK, row_dict)


def update_task(task_id: int, row_dict: dict[str, Any], user_id: str) -> None:
    _require_task_range(row_dict)
    engine = load_sql_engine()
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                UPDATE task_data
                SET
                    date = :date,
                    category_id = :category_id,
                    subcategory = :subcategory,
                    activity = :activity,
                    start_at = :start_at,
                    end_at = :end_at,
                    duration_min = :duration_min,
                    notes = :notes,
                    updated_at = CURRENT_TIMESTAMP
                WHERE task_id = :task_id AND user_id = :user_id
            """),
            {
                **row_dict,
                "task_id": task_id, "user_id": user_id,
            },
        )
        if not result.rowcount:
            raise ValueError("This task is no longer available.")


def change_task_times(user_id: str, task: dict[str, Any], times: dict[str, Any]) -> None:
    """A drag must not overwrite notes, labels, or another tab's timing changes."""
    _require_task_range(times)
    with load_sql_engine().begin() as conn:
        result = conn.execute(text("""
            UPDATE task_data
            SET date = :date, start_at = :start_at, end_at = :end_at,
                duration_min = :duration_min, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = :user_id AND task_id = :task_id
              AND start_at = :old_start AND end_at = :old_end
        """), {
            **times, "user_id": user_id, "task_id": task["task_id"],
            "old_start": task["start_at"], "old_end": task["end_at"],
        })
        if result.rowcount != 1:
            raise ValueError("This task has changed. Refresh the calendar before adjusting it.")


def bulk_update_tasks(
    user_id: str,
    task_ids: list[int],
    updates: dict[str, Any],
) -> int:
    """
    Apply partial updates to many tasks owned by a user.

    Supported update keys:
      - category_id
      - subcategory
      - activity

    Returns the number of rows updated.
    """
    normalized_ids: list[int] = []
    for raw_task_id in task_ids or []:
        try:
            normalized_ids.append(int(raw_task_id))
        except (TypeError, ValueError):
            continue

    if not normalized_ids:
        return 0

    set_clauses: list[str] = []
    params: dict[str, Any] = {
        "user_id": user_id,
        "task_ids": normalized_ids,
    }

    if "category_id" in updates:
        params["category_id"] = updates.get("category_id")
        set_clauses.append("category_id = :category_id")
    if "subcategory" in updates:
        params["subcategory"] = updates.get("subcategory")
        set_clauses.append("subcategory = :subcategory")
    if "activity" in updates:
        params["activity"] = updates.get("activity")
        set_clauses.append("activity = :activity")

    if not set_clauses:
        return 0

    set_sql = ",\n                    ".join(set_clauses + ["updated_at = NOW()"])
    sql = text(
        f"""
            UPDATE task_data
            SET
                    {set_sql}
            WHERE user_id = :user_id
              AND task_id = ANY(:task_ids)
        """
    )

    engine = load_sql_engine()
    with engine.begin() as conn:
        result = conn.execute(sql, params)

    return int(result.rowcount or 0)

def load_task_db(task_id: int, user_id: str) -> dict:
    engine = load_sql_engine()

    with engine.begin() as conn:
        result = conn.execute(
            text("""
                SELECT
                    task_id,
                    date,
                    category_id,
                    subcategory,
                    activity,
                    start_at,
                    end_at,
                    duration_min,
                    notes
                FROM task_data
                WHERE task_id = :task_id AND user_id = :user_id
            """).columns(date=Date(), start_at=DateTime(), end_at=DateTime()),
            {"task_id": task_id, "user_id": user_id},
        ).mappings().one()

    return dict(result)

def update_daily_metrics(records: list[dict[str, Any]]) -> None:
    """
    records: list[dict] with keys:
      - user_id
      - date
      - metric_key
      - value_num
    """
    if not records:
        return

    engine = load_sql_engine()

    UPSERT_SQL = """
        INSERT INTO daily_metric_values (user_id, date, metric_key, value_num, updated_at)
        VALUES (:user_id, :date, :metric_key, :value_num, CURRENT_TIMESTAMP)
        ON CONFLICT (user_id, date, metric_key) DO UPDATE
        SET value_num = EXCLUDED.value_num,
            updated_at = CURRENT_TIMESTAMP;
    """

    with engine.begin() as conn:
        conn.execute(text(UPSERT_SQL), records)


def delete_daily_metrics_for_keys(
    user_id: str,
    metric_date: date | str,
    metric_keys: list[str] | None,
) -> None:
    """
    Deletes daily_metric_values rows for the given user/date/metric key set.
    """
    keys = [str(k) for k in (metric_keys or []) if k not in (None, "")]
    if not keys:
        return

    engine = load_sql_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                DELETE FROM daily_metric_values
                WHERE user_id = :user_id
                  AND date = :metric_date
                  AND metric_key = ANY(:metric_keys)
                """
            ),
            {
                "user_id": user_id,
                "metric_date": metric_date,
                "metric_keys": keys,
            },
        )

def get_daily_metrics_definitions(user_id: str) -> list[dict[str, Any]]:
    sql = """
        SELECT metric_key, display_name, is_duration, value_type, unit
        FROM metric_definitions
        WHERE user_id = :user_id
        ORDER BY sort_order, display_name
    """
    engine = load_sql_engine()
    with engine.connect() as conn:
        rows = conn.execute(
            text(sql),
            {
                "user_id": user_id,
            },
        ).mappings().fetchall()

    return rows

def get_daily_metrics_for_date(metric_date: date | str, user_id: str) -> dict[str, Any]:
    sql = """
    SELECT
      dmv.metric_key,
      dmv.value_num
    FROM daily_metric_values dmv
    JOIN metric_definitions md
      ON dmv.metric_key = md.metric_key
    WHERE dmv.date = :metric_date
      AND dmv.user_id = :user_id
    ORDER BY md.sort_order;
    """

    engine = load_sql_engine()

    with engine.connect() as conn:
        rows = conn.execute(
            text(sql),
            {
                "metric_date": metric_date,
                "user_id": user_id,
            },
        ).mappings().fetchall()

    return {row["metric_key"]: row["value_num"] for row in rows}

def delete_task_sql(task_id: int, user_id: str) -> None:
    with load_sql_engine().begin() as conn:
        result = conn.execute(
            text("DELETE FROM task_data WHERE task_id = :task_id AND user_id = :user_id"),
            {"task_id": task_id, "user_id": user_id},
        )
        if not result.rowcount:
            raise ValueError("This task is no longer available.")


def overlapping_tasks(
    user_id: str, start: datetime, end: datetime, task_id: int | None,
) -> list[dict[str, Any]]:
    """Touching endpoints are allowed. Exclude the entry being edited."""
    query = text("""
        SELECT task_id, activity FROM task_data
        WHERE user_id = :user_id AND task_id <> :exclude
          AND start_at < :end AND end_at > :start
        ORDER BY task_id
    """)
    with load_sql_engine().connect() as conn:
        rows = conn.execute(query, {"user_id": user_id, "exclude": task_id or -1, "start": start, "end": end})
        return [dict(row) for row in rows.mappings()]


def get_user_id(username: str) -> str:
    engine = load_sql_engine()
    sql = """
        SELECT user_id
        FROM users
        WHERE username = :username
          AND is_active = TRUE
    """
    with engine.begin() as conn:
        return str(conn.execute(
            text(sql),
            {"username": username}
        ).scalar_one())


def get_users() -> dict[str, str]:
    engine = load_sql_engine()

    sql = """
          SELECT user_id, \
                 display_name
          FROM users
          WHERE is_active = TRUE
          ORDER BY display_name \
          """

    with engine.connect() as conn:
        rows = conn.execute(
            text(sql),
        ).mappings().fetchall()

    return {str(row["user_id"]): row["display_name"] for row in rows}

def get_first_user_id() -> str | None:
    users = get_users()
    return next(iter(users), None)


def load_today_summary_minutes(user_id: str, selected_date: date | str) -> pd.DataFrame:
    engine = load_sql_engine()
    sql = text("""
        WITH task_totals AS (
            SELECT td.category_id, SUM(td.duration_min) AS minutes
            FROM task_data td
            WHERE td.user_id = :user_id
              AND td.category_id IS NOT NULL
              AND td.date = :selected_date
            GROUP BY td.category_id
        ),
        metric_totals AS (
            SELECT md.category_id, SUM(dmv.value_num * md.to_minutes_factor) AS minutes
            FROM daily_metric_values dmv
            JOIN metric_definitions md
              ON md.metric_key = dmv.metric_key
             AND md.user_id = dmv.user_id
            WHERE dmv.user_id = :user_id
              AND md.category_id IS NOT NULL
              AND md.to_minutes_factor IS NOT NULL
              AND dmv.date = :selected_date
            GROUP BY md.category_id
        ),
        combined AS (
            SELECT category_id, minutes FROM task_totals
            UNION ALL
            SELECT category_id, minutes FROM metric_totals
        )
        SELECT
            c.category_id,
            uc.category_name,
            uc.sort_order,
            SUM(c.minutes) AS total_minutes
        FROM combined c
        LEFT JOIN user_categories uc
          ON uc.user_id = :user_id
         AND uc.category_id = c.category_id
        GROUP BY c.category_id, uc.category_name, uc.sort_order
        ORDER BY uc.sort_order NULLS LAST, uc.category_name, c.category_id
    """)
    return pd.read_sql(sql, engine, params={"user_id": user_id, "selected_date": selected_date})


def load_weekly_summary_minutes_by_day(
    user_id: str,
    selected_start_date: date | None = None,
    days: int = 7,
) -> pd.DataFrame:
    start_date = selected_start_date or (date.today() - timedelta(days=7))
    end_date = start_date + timedelta(days=days)

    engine = load_sql_engine()
    sql = text("""
        WITH task_totals AS (
            SELECT td.date, td.category_id, SUM(td.duration_min) AS minutes
            FROM task_data td
            WHERE td.user_id = :user_id
              AND td.category_id IS NOT NULL
              AND td.date >= :start_date
              AND td.date <  :end_date
            GROUP BY td.date, td.category_id
        ),
        metric_totals AS (
            SELECT dmv.date, md.category_id, SUM(dmv.value_num * md.to_minutes_factor) AS minutes
            FROM daily_metric_values dmv
            JOIN metric_definitions md
              ON md.metric_key = dmv.metric_key
             AND md.user_id = dmv.user_id
            WHERE dmv.user_id = :user_id
              AND md.category_id IS NOT NULL
              AND md.to_minutes_factor IS NOT NULL
              AND dmv.date >= :start_date
              AND dmv.date <  :end_date
            GROUP BY dmv.date, md.category_id
        ),
        combined AS (
            SELECT date, category_id, minutes FROM task_totals
            UNION ALL
            SELECT date, category_id, minutes FROM metric_totals
        )
        SELECT
            c.date,
            c.category_id,
            uc.category_name,
            uc.sort_order,
            SUM(c.minutes) AS total_minutes
        FROM combined c
        LEFT JOIN user_categories uc
          ON uc.user_id = :user_id
         AND uc.category_id = c.category_id
        GROUP BY c.date, c.category_id, uc.category_name, uc.sort_order
        ORDER BY c.date, uc.sort_order NULLS LAST, uc.category_name, c.category_id
    """)
    return pd.read_sql(
        sql, engine,
        params={"user_id": user_id, "start_date": start_date, "end_date": end_date},
    )


def load_metric_trends(user_id: str, start: date, end: date, keys: list[str]) -> pd.DataFrame:
    sql = text("""
        SELECT date, metric_key, value_num
        FROM daily_metric_values
        WHERE user_id = :user_id AND date >= :start AND date < :end
          AND metric_key IN :keys AND value_num IS NOT NULL
        ORDER BY date
    """).bindparams(bindparam("keys", expanding=True))
    return pd.read_sql(sql, load_sql_engine(), params={
        "user_id": user_id, "start": start, "end": end, "keys": keys,
    })

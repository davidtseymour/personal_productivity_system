from datetime import datetime
from functools import lru_cache
from typing import Any
from uuid import uuid4

from sqlalchemy import Engine, text

from src.data_access.db import insert_task, load_sql_engine


@lru_cache(maxsize=1)
def create_current_tasks_table(engine: Engine) -> None:
    """Also upgrade existing installations on first use."""
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS current_tasks (
                user_id UUID PRIMARY KEY REFERENCES users(user_id),
                token TEXT NOT NULL,
                category_id BIGINT NOT NULL REFERENCES user_categories(category_id),
                subcategory TEXT NOT NULL,
                activity TEXT NOT NULL,
                notes TEXT,
                started_epoch DOUBLE PRECISION NOT NULL
            )
        """))


def current_engine() -> Engine:
    engine = load_sql_engine()
    create_current_tasks_table(engine)
    return engine


def load_current_task(user_id: str) -> dict[str, Any] | None:
    with current_engine().connect() as conn:
        row = conn.execute(text("""
            SELECT t.token, t.started_epoch, t.activity, t.subcategory, t.category_id, t.notes, c.category_name
            FROM current_tasks t JOIN user_categories c
              ON c.category_id = t.category_id AND c.user_id = t.user_id
            WHERE t.user_id = :user_id
        """), {"user_id": user_id}).mappings().first()
    return dict(row) if row else None


def start_current_task(
    user_id: str, category_id: int, subcategory: str, activity: str,
    notes: str | None, start_at: datetime,
) -> None:
    with current_engine().begin() as conn:
        result = conn.execute(text("""
            INSERT INTO current_tasks
                (user_id, token, category_id, subcategory, activity, notes, started_epoch)
            SELECT user_id, :token, category_id, :subcategory, :activity, :notes, :started
            FROM user_categories
            WHERE user_id = :user_id AND category_id = :category_id AND is_active = TRUE
            ON CONFLICT (user_id) DO NOTHING
        """), {
            "user_id": user_id, "token": uuid4().hex, "category_id": category_id,
            "subcategory": subcategory, "activity": activity, "notes": notes,
            "started": start_at.timestamp(),
        })
        if not result.rowcount:
            raise ValueError("Check the active category and stop any running task first.")


def update_current_task(
    user_id: str, token: str, category_id: int, subcategory: str, activity: str,
    notes: str | None, start_at: datetime | None = None,
) -> None:
    """Update the displayed timer in place, keeping its precise start unless explicitly edited."""
    if not category_id or not (subcategory or "").strip() or not (activity or "").strip():
        raise ValueError("Choose a category and enter a subcategory and activity.")
    if start_at and start_at > datetime.now():
        raise ValueError("The start time cannot be in the future.")
    with current_engine().begin() as conn:
        result = conn.execute(text("""
            UPDATE current_tasks
            SET category_id = :category_id, subcategory = :subcategory,
                activity = :activity, notes = :notes,
                started_epoch = COALESCE(:started, started_epoch)
            WHERE user_id = :user_id AND token = :token
              AND EXISTS (
                  SELECT 1 FROM user_categories
                  WHERE category_id = :category_id AND user_id = :user_id AND is_active = TRUE
              )
        """), {
            "category_id": category_id, "subcategory": subcategory.strip(), "activity": activity.strip(),
            "notes": notes, "started": start_at.timestamp() if start_at else None,
            "user_id": user_id, "token": token,
        })
        if not result.rowcount:
            raise ValueError("The task or category is no longer available. Refresh the sidebar.")


def finish_current_task(
    user_id: str, token: str, end_at: datetime, *, discard: bool = False,
) -> datetime | None:
    """Consume only the displayed timer. A stale tab cannot stop its replacement."""
    with current_engine().begin() as conn:
        row = conn.execute(text("""
            DELETE FROM current_tasks WHERE user_id = :user_id AND token = :token
            RETURNING category_id, subcategory, activity, notes, started_epoch
        """), {"user_id": user_id, "token": token}).mappings().first()
        if not row:
            raise ValueError("The current task has already changed. Check the sidebar.")
        if discard:
            return None
        started = datetime.fromtimestamp(row["started_epoch"])
        if end_at <= started:
            raise ValueError("The end time must be after the start time.")
        elapsed = end_at.timestamp() - row["started_epoch"]
        insert_task({
            **row, "user_id": user_id, "date": started.date(), "start_at": started,
            "end_at": end_at, "duration_min": max(1, int(elapsed / 60 + 0.5)),
        }, connection=conn)
        return started

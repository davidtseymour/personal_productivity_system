import pandas as pd


def task_row_to_form_initial(row: dict) -> dict:
    start_at = row["start_at"]
    end_at = row["end_at"]
    duration_min = int(row["duration_min"]) if pd.notna(row["duration_min"]) else None
    task_date = row.get("date")
    date_label = task_date.isoformat() if pd.notna(task_date) else ""

    return {
        "start_date": start_at.strftime("%Y-%m-%d") if pd.notna(start_at) else date_label,
        "start_time": start_at.strftime("%H:%M") if pd.notna(start_at) else "",
        "end_date": end_at.strftime("%Y-%m-%d") if pd.notna(end_at) else date_label,
        "end_time": end_at.strftime("%H:%M") if pd.notna(end_at) else "",
        "duration_hours": str(duration_min // 60) if duration_min is not None else "",
        "duration_minutes": f"{duration_min % 60:02d}" if duration_min is not None else "",
        "category_id": row["category_id"],
        "subcategory": row.get("subcategory") or "",
        "activity": row.get("activity") or "",
        "notes": row.get("notes") or "",
    }

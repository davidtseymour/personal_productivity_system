from datetime import date

import pandas as pd

from src.data_access.db import (
    load_category_id_to_name,
    load_metrics_base_for_daily_summary,
    load_task_base_for_daily_summary,
)


def get_subcategory_df_for_date(user_id: str, summary_date: str | date) -> pd.DataFrame:
    task_summary = load_task_base_for_daily_summary(user_id, summary_date=summary_date)
    daily_summary = load_metrics_base_for_daily_summary(user_id, summary_date=summary_date)

    # category_dict: {"19": "School", "20": "Activities", ...}
    category_dict = load_category_id_to_name(user_id)
    cat_map = {str(k): v for k, v in category_dict.items()}

    # Normalize types
    for df in (task_summary, daily_summary):
        if df is not None and not df.empty:
            df["category_id"] = df["category_id"].astype("string")

    combined = (
        pd.concat([task_summary, daily_summary], ignore_index=True)
        .groupby(["category_id", "subcategory"], as_index=False)["total_minutes"].sum()
    )

    # Attach names for display
    combined["category"] = combined["category_id"].map(cat_map)

    # Drop sleep by name (or by id if you prefer)
    combined = combined[combined["category"] != "Sleep"]

    combined = (
        combined.sort_values(
            ["total_minutes", "category", "subcategory"],
            ascending=[False, True, True],
        )
        .reset_index(drop=True)
    )

    return combined


def get_today_subcategory_df(user_id: str) -> pd.DataFrame:
    return get_subcategory_df_for_date(user_id, date.today())

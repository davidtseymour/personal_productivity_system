from dataclasses import dataclass

from src.logic.pages.patterns_trends import trend_totals


@dataclass(frozen=True)
class TrendRow:
    name: str
    total: float
    weekly: float
    color: str


def summary_rows(horizon, names, category_id, colors):
    days = horizon.get("days_present", 0)
    if not days:
        return []
    totals, category = trend_totals(horizon, names, category_id)
    return [
        TrendRow(name, hours, hours / days * 7, colors.get(category or name, "#636EFA"))
        for name, hours in totals.items()
    ]

from dash import html
import dash_bootstrap_components as dbc

from src.logic.pages.category_colors import category_palette


def progress_card(user_id, today):
    matching = "Weekends only" if today.weekday() >= 5 else "Weekdays only"
    return dbc.Card(dbc.CardBody([
        html.Div([
            html.H6([html.I(className="bi bi-bar-chart-line me-2"), "Today’s Progress"], className="mb-0"),
            dbc.Select(id="progress-period", value="matched", size="sm", persistence=user_id,
                       persistence_type="memory", style={"width": "auto"},
                       options=[{"label": matching, "value": "matched"},
                                {"label": "Last 28 days", "value": "all"}]),
        ], className="d-flex align-items-center justify-content-between flex-wrap gap-1"),
        html.Div(id="progress-body", className="progress-body", children="Loading progress…"),
    ], className="d-flex flex-column pb-2"), className="today-progress-card")


def progress_body(rows, count, now, categories):
    colors = category_palette(categories)
    peak = max(max(row.today, row.average or 0) for row in rows) or 1
    body = []
    for index, row in enumerate(rows):
        color = colors.get(row.name, "#16816c") if index else "#16816c"
        bars = [html.Span(className="progress-actual",
                          style={"width": f"{row.today / peak:.2%}", "background": color})]
        average = difference = "—"
        if row.average is not None:
            average = f"{row.average:.2f}"
            delta = round(row.today - row.average, 2)
            difference = f"{delta:+.2f}" if delta else "0.00"
            bars.append(html.Span(className="progress-marker", style={"left": f"{row.average / peak:.2%}"}))
        body.append(html.Tr([
            html.Th(html.Span(row.name, title=row.name), scope="row"),
            html.Td(html.Div(bars, className="progress-track", title="Bar shows today. Marker shows the average.")),
            html.Td(f"{row.today:.2f}"), html.Td(average), html.Td(difference),
        ]))
    sample = f"{count} prior days" if count >= 2 else "Need 2 prior days"
    return [
        html.Div(f"Through {now:%H:%M} · {sample}", className="text-secondary small my-1",
                 title="Sleep counts in full. Other daily metrics are prorated only for past days."),
        html.Div(html.Table([
            html.Thead(html.Tr([html.Th("Hours", colSpan=2), html.Th("Today"), html.Th("Avg"), html.Th("Diff")])),
            html.Tbody(body),
        ], className="progress-comparison"), className="progress-scroll"),
    ]

from dash import html
import dash_bootstrap_components as dbc

from src.logic.pages.category_colors import category_palette


def progress_card(user_id):
    return dbc.Card(dbc.CardBody([
        html.Div([
            html.H6([html.I(className="bi bi-bar-chart-line me-2"), "Progress"], className="mb-0"),
            dbc.RadioItems(
                id="progress-view", value="today", persistence=user_id, persistence_type="local",
                options=[{"label": "Today", "value": "today"}, {"label": "Week to date", "value": "week"}],
                className="trend-period", inputClassName="btn-check",
                labelClassName="btn btn-sm btn-outline-primary", labelCheckedClassName="active",
            ),
        ], className="d-flex align-items-center justify-content-between flex-wrap gap-1"),
        html.Div(id="progress-caption", className="text-secondary small my-1"),
        html.Div(id="progress-body", className="progress-body", children="Loading progress…"),
    ], className="d-flex flex-column pb-2"), className="today-progress-card")


def progress_body(rows, count, now, categories, weekly=False):
    column = "This week" if weekly else "Today"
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
            html.Td(html.Div(bars, className="progress-track", title=f"Bar shows {column.lower()}. Marker shows the average.")),
            html.Td(f"{row.today:.2f}"), html.Td(average), html.Td(difference),
        ]))
    unit = "weeks" if weekly else ("weekend days" if now.weekday() >= 5 else "weekdays")
    sample = f"{count} prior {unit}" if count >= 2 else f"Need 2 prior {unit}"
    through = f"Mon – {now:%a %H:%M}" if weekly and now.weekday() else f"Through {now:%H:%M}"
    caption = html.Span(f"{through} · {sample}",
                        title="Sleep counts in full. Only the last day’s historical metrics are prorated.")
    table = html.Div(html.Table([
        html.Thead(html.Tr([html.Th("Hours", colSpan=2), html.Th(column), html.Th("Avg"), html.Th("Diff")])),
        html.Tbody(body),
    ], className="progress-comparison"), className="progress-scroll")
    return caption, table

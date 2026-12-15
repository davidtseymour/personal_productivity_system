from dash import dcc, html

from src.logic.pages.trend_views import summary_rows


def _bar(row, peak):
    return html.Div(html.Div(style={"width": f"{100 * row.total / peak:.3f}%", "background": row.color}),
                    className="trend-bar")


def _ranking(rows, dimension, names):
    total = sum(row.total for row in rows)
    peak = max(row.total for row in rows) or 1
    headings = [dimension, "Share", "Total", "Avg / week"]
    keys = {name.strip(): str(key) for key, name in names.items()}
    body = []
    for row in rows:
        label = html.Span(row.name, title=row.name)
        if dimension == "Category":
            label = html.Button(
                [html.Span(row.name), html.I(className="bi bi-chevron-right ms-1")],
                id={"type": "trend-focus", "category": keys[row.name]}, n_clicks=0,
                className="trend-focus", title=f"Show {row.name} subcategories and highlight the trend",
            )
        cells = [html.Th([label, _bar(row, peak)], scope="row")]
        cells.append(html.Td(f"{row.total / total:.1%}" if total else "–"))
        cells.extend([html.Td(f"{row.total:,.2f} h"), html.Td(f"{row.weekly:,.2f} h")])
        body.append(html.Tr(cells))
    footer = html.Tfoot(html.Tr([
        html.Th("Total shown", scope="row"), html.Td(""),
        html.Td(f"{total:,.2f} h"), html.Td(f"{sum(row.weekly for row in rows):,.2f} h"),
    ]))
    return html.Table([
        html.Thead(html.Tr([html.Th(label, scope="col") for label in headings])),
        html.Tbody(body),
        footer,
    ], className="trend-ranks")


def render_summary(horizon, names, category_id, colors):
    rows = summary_rows(horizon, names, category_id, colors)
    if not rows:
        return html.Div("No entries for this selection.", className="text-muted py-4")
    dimension = "Category" if category_id is None else "Subcategory"
    return _ranking(rows, dimension, names)


def trend_panels(figure):
    figure.update_layout(
        margin=dict(l=42, r=12, t=10, b=30), xaxis_title=None, yaxis_title=None,
        legend=dict(orientation="h", yanchor="top", y=-.14, x=0, font_size=11),
        hovermode="x unified", hoverlabel_namelength=-1,
    )
    figure.update_yaxes(ticksuffix="h", gridcolor="#edf0f4")
    figure.update_traces(hovertemplate="%{y:.2f} h", line_width=2)
    graph = html.Section([
        html.Button("All categories", id="trend-clear", className="btn btn-link btn-sm float-end p-0",
                    hidden=True),
        html.H6("Average daily time", className="mb-0"),
        html.Small("All categories · Smoothed 7-day average", className="trend-note", id="trend-chart-note"),
        dcc.Graph(id="trend-chart",
                  figure=figure, responsive=True, config={"displayModeBar": False},
                  style={"height": "20rem"}),
    ], className="trend-history")
    summary = html.Section(id="trend-summary", className="trend-summary")
    return html.Div([summary, graph], className="trend-panels")

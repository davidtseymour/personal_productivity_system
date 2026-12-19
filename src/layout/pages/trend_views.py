import plotly.graph_objects as go
from dash import dcc, html

from src.logic.pages.patterns_trends import smooth_average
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


HEALTH_PERIODS = [
    {"label": label, "value": value} for label, value in [
        ("7 days", "7"), ("14 days", "14"), ("28 days", "28"),
        ("Last year", "365"), ("All time", "-1"),
    ]
]


def health_charts(data, visible=None, *, smoothed_only=False):
    charts = []
    for key, title, unit, color in [
        ("rhr", "Resting heart rate", " bpm", "#2264ad"),
        ("sleep_score", "Sleep score", "", "#7653af"),
    ]:
        if visible is not None and key not in visible:
            continue
        charts.append(metric_chart(data, key, title, unit, color, smoothed_only=smoothed_only))
    return charts


def metric_chart(data, key, title, unit, color, daily_format="g", average_format=".1f", *, smoothed_only=False):
    heading = html.H6(title, className="mb-1")
    if key not in data or data[key].dropna().empty:
        return html.Section([heading, html.Small("No readings for this period.", className="text-muted")])
    readings = data[key].dropna()
    figure = go.Figure()
    if not smoothed_only:
        figure.add_scatter(
            x=data.index, y=data[key], name="Daily", mode="markers+lines",
            line=dict(width=1, color=color), marker=dict(size=5), opacity=.5,
            hovertemplate="%{y:" + daily_format + "}" + unit, connectgaps=False,
        )
    average = data[f"{key}_average"]
    if smoothed_only:
        average = smooth_average(average)
    if average.notna().any():
        figure.add_scatter(
            x=data.index, y=average, name="Smoothed 7-day average" if smoothed_only else "7-day average",
            mode="lines+markers",
            line=dict(width=2.5, color=color), marker=dict(size=3),
            hovertemplate="%{y:" + average_format + "}" + unit, connectgaps=False,
        )
    if smoothed_only:
        # Keep isolated averages visible without dotting the line.
        isolated = average.shift().isna() & average.shift(-1).isna()
        figure.update_traces(marker_size=isolated.astype(int).mul(5).tolist())
        figure.update_layout(showlegend=False)
    figure.update_layout(
        template="plotly_white", hovermode="x unified", hoverlabel_namelength=-1,
        margin=dict(l=34, r=12, t=12, b=28),
        legend=dict(orientation="h", y=-.18, font_size=11),
        xaxis=dict(showgrid=False, hoverformat="%b %d, %Y"),
        yaxis=dict(gridcolor="#edf0f4", zeroline=False),
    )
    graph = dcc.Graph(figure=figure, responsive=True, config={"displayModeBar": False}, className="metric-chart")
    if smoothed_only and not figure.data:
        graph = html.Small("More readings needed for a 7-day average.", className="text-muted")
    period_average = f"{readings.mean():{average_format}}{unit}"
    if smoothed_only:
        value = period_average
        caption = "Period average"
    else:
        value = f"{readings.iloc[-1]:{daily_format}}{unit}"
        caption = f"{readings.index[-1]:%b %d, %Y} · Period average {period_average}"
    return html.Section([
        heading,
        html.Div([
            html.Strong(value, className="me-2"),
            html.Small(caption, className="trend-note"),
        ]),
        graph,
    ])

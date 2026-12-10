"""Схема и графики в памяти. Изображения на диск не сохраняются."""

import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from analysis import cluster_daily, cluster_events
from model import CLUSTERS

PALETTE = ["#7850A0", "#C17C32", "#387FA0", "#BC567A", "#54826D"]


def style(figure, height=360):
    figure.update_layout(template="plotly_white", height=height,
                         margin=dict(l=25, r=20, t=55, b=35),
                         legend=dict(orientation="h", y=1.14, font=dict(color="#202020")),
                         font=dict(color="#202020"),
                         paper_bgcolor="white", plot_bgcolor="white")
    return figure


def network_figure(snapshot, events):
    rows = snapshot.set_index("cluster").loc[list(CLUSTERS)]
    cross = events[events.event == "Из другого кластера"]
    routes = list(cross.groupby(["other", "cluster"]).size().items())
    warehouse_y = 1.65 + 0.3 * len(routes)
    seller_y = warehouse_y + 1.55
    fig = go.Figure()

    def arrow(x1, y1, x2, y2, color, width=1):
        fig.add_annotation(x=x2, y=y2, ax=x1, ay=y1, xref="x", yref="y",
                           axref="x", ayref="y", text="", showarrow=True,
                           arrowhead=2, arrowwidth=width, arrowcolor=color)

    def box(x0, x1, y0, y1, fill, border="#D9DDE5"):
        fig.add_shape(type="rect", x0=x0, x1=x1, y0=y0, y1=y1,
                      fillcolor=fill, line=dict(color=border, width=1))

    box(-0.45, 4.45, seller_y - 0.25, seller_y + 0.25, "#F3EFF8")
    fig.add_annotation(x=2, y=seller_y, text="<b>Продавец: прогноз и отправка партий</b>", showarrow=False)
    for i, name in enumerate(CLUSTERS):
        row = rows.loc[name]
        if row.in_transit > 0:
            arrow(i, seller_y - 0.27, i, warehouse_y + 0.51, "#7850A0", 2)
            fig.add_annotation(x=i+0.07, y=warehouse_y+0.84, xanchor="left", showarrow=False,
                               text=f"{int(row.in_transit)} шт. в пути", font=dict(size=11))
        box(i-0.41, i+0.41, warehouse_y-0.5, warehouse_y+0.5,
            "#FFF0EE" if row.stock == 0 else "#F5F3FA")
        fig.add_annotation(x=i, y=warehouse_y, showarrow=False,
                           text=(f"<b>{name}</b><br>На складе: {int(row.stock)} шт."
                                 f"<br>В пути: {int(row.in_transit)} шт."
                                 f"<br>К возврату: {int(row.pending_returns)} шт."))
        arrow(i, warehouse_y-0.51, i, 0.34, "#B5BEC9")
        box(i-0.41, i+0.41, -0.3, 0.32, "#F8F9FB")
        fig.add_annotation(x=i, y=0, showarrow=False,
                           text=f"<b>Покупатели</b><br>кластера {i+1}")
    for lane, ((source, destination), count) in enumerate(routes):
        x1, x2 = CLUSTERS.index(source), CLUSTERS.index(destination)
        y = warehouse_y - 0.78 - lane * 0.3
        fig.add_shape(type="line", x0=x1, y0=warehouse_y-0.51, x1=x1, y1=y,
                      line=dict(color="#C67B15", width=2))
        fig.add_shape(type="line", x0=x1, y0=y, x1=x2, y1=y,
                      line=dict(color="#C67B15", width=2))
        arrow(x2, y, x2, 0.34, "#C67B15", 2)
        fig.add_annotation(x=(x1+x2)/2, y=y+0.1, showarrow=False,
                           text=f"Со склада {x1+1} покупателям кластера {x2+1}: {count} шт.",
                           font=dict(size=11, color="#8A510A"), bgcolor="rgba(255,255,255,0.9)")
    fig.update_layout(height=390+len(routes)*32, showlegend=False,
                      margin=dict(l=5, r=5, t=5, b=5),
                      xaxis=dict(range=[-0.48,4.48], visible=False, fixedrange=True),
                      yaxis=dict(range=[-0.45,seller_y+0.4], visible=False, fixedrange=True),
                      paper_bgcolor="white", plot_bgcolor="white", font=dict(color="#252A34", size=11))
    return fig


def inventory_figure(snapshots, smooth=False):
    frame = snapshots.sort_values(["cluster", "day"]).copy()
    if smooth:
        frame["stock"] = frame.groupby("cluster").stock.transform(lambda x: x.rolling(7, min_periods=1).mean())
    fig = px.line(frame, x="day", y="stock", color="cluster", color_discrete_sequence=PALETTE,
                  labels=dict(day="Модельное время, сутки", stock="Запас, шт.", cluster="Кластер"))
    return style(fig)


def profit_figure(totals):
    return style(px.line(totals, x="day", y="profit", color_discrete_sequence=["#15803D"],
                         labels=dict(day="Модельное время, сутки", profit="Накопленная прибыль, ₽")))


def cluster_figure(result, cluster, day=None):
    frame = cluster_daily(result, cluster)
    if day is not None:
        frame = frame[frame.day <= day]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.16,
                        subplot_titles=("Остаток и прибытия поставок", "Заказы за сутки"))
    fig.add_trace(go.Scatter(x=frame.day, y=frame.stock, name="На складе, шт.",
                             line=dict(color=PALETTE[0])), row=1, col=1)
    events = cluster_events(result, cluster)
    events = events[(events.event == "Прибытие партии") & (events.time < frame.day.max())]
    if not events.empty:
        fig.add_trace(go.Scatter(x=events.time, y=events.quantity, mode="markers", name="Прибыло, шт.",
                                 marker=dict(symbol="triangle-up", size=10, color="#C17C32"),
                                 hovertemplate="Сутки %{x:.2f}<br>Прибыло %{y} шт.<extra></extra>"), row=1, col=1)
    # Красные метки обозначают дни с потерями, не подменяют точное время дефицита.
    lost_days = frame[(frame.daily_lost > 0) | (frame.stock == 0)]
    fig.add_trace(go.Scatter(x=lost_days.day, y=lost_days.stock, mode="markers",
                             name="Нулевой остаток / потеря заказов", marker=dict(color="#B34450", size=7)), row=1, col=1)
    for column, name, color in [("daily_demand", "Все заказы", PALETTE[2]),
                                 ("daily_served", "Обслужено", PALETTE[4]),
                                 ("daily_lost", "Потеряно", "#BC567A")]:
        fig.add_trace(go.Bar(x=frame.day, y=frame[column], name=name, marker_color=color), row=2, col=1)
    fig.update_yaxes(title_text="Штуки", row=1, col=1)
    fig.update_yaxes(title_text="Заказы", row=2, col=1)
    fig.update_xaxes(title_text="Модельные сутки", row=2, col=1)
    fig.update_layout(barmode="group")
    return style(fig, 570)


def compare_figure(left, right, day, cluster=None):
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.15,
                        subplot_titles=("Доступный запас", "Накопленная прибыль всей сети"))
    for label, result, stock_color, profit_color in [("A", left, "#1565C0", "#15803D"),
                                                       ("B", right, "#D32F2F", "#C17C32")]:
        if cluster:
            stock = cluster_daily(result, cluster)[["day", "stock"]]
        else:
            stock = result["snapshots"].groupby("day", as_index=False).stock.sum()
        stock = stock[stock.day <= day]
        totals = result["totals"].query("day <= @day")
        fig.add_trace(go.Scatter(x=stock.day, y=stock.stock, name=f"Запас в прогоне {label}", line=dict(color=stock_color, width=3)), row=1, col=1)
        fig.add_trace(go.Scatter(x=totals.day, y=totals.profit, name=f"{label}: прибыль", line=dict(color=profit_color, width=2.3, dash="dash" if label == "B" else "solid")), row=2, col=1)
    fig.update_yaxes(title_text="Штуки", row=1, col=1)
    fig.update_yaxes(title_text="Рубли", row=2, col=1)
    fig.update_xaxes(title_text="Модельные сутки", row=2, col=1)
    fig.update_annotations(font=dict(color="#202020"))
    return style(fig, 570)


def experiment_figure(stats, metric, kind):
    fig = go.Figure()
    labels = {"profit": "Средняя прибыль, ₽", "service": "Среднее обслуживание, %",
              "lost": "Среднее число потерянных заказов", "average_stock": "Средний запас, шт."}
    for i, (method, rows) in enumerate(stats.groupby("method", sort=False)):
        rows = rows.sort_values("value")
        factor = 100 if metric == "service" else 1
        y = rows[f"{metric}_mean"] * factor
        error = (rows[f"{metric}_high"] - rows[f"{metric}_mean"]) * factor
        x = [method] if kind == "methods" else rows.value
        fig.add_trace(go.Scatter(x=x, y=y, name=method, mode="markers" if kind == "methods" else "lines+markers",
                                 error_y=dict(type="data", array=error), line=dict(color=PALETTE[int(method[1:]) % len(PALETTE)])))
    fig.update_yaxes(title_text=labels[metric])
    fig.update_xaxes(title_text={"methods":"Метод", "safety":"Страховой запас, шт.",
                                "demand":"Множитель текущего спроса", "lead":"Множитель текущих сроков"}[kind])
    return style(fig, 400)

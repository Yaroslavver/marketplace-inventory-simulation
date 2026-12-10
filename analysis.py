"""Таблицы и объяснения одного прогона без зависимости от Streamlit."""

import pandas as pd


def cluster_daily(result, cluster):
    """Счётчики модели накопленные; для графика получаем приращения за сутки."""
    frame = result["snapshots"].loc[result["snapshots"]["cluster"] == cluster].copy()
    frame = frame.sort_values("day").reset_index(drop=True)
    for column in ("demand", "served", "lost", "sent", "returned", "cross_in"):
        frame[f"daily_{column}"] = frame[column].diff().fillna(frame[column]).astype(int)
    return frame


def cluster_events(result, cluster, day=None):
    events = result["events"]
    # Включены заказы покупателей кластера и его отгрузки в другие регионы.
    mask = (events["cluster"] == cluster) | (events["other"] == cluster)
    if day is not None:
        mask &= events["time"] < day
    return events.loc[mask].copy()


def day_explanation(result, cluster, day):
    row = cluster_daily(result, cluster).query("day == @day").iloc[0]
    if day == 0:
        return f"{cluster}: начальный запас {int(row.stock)} шт. Заказы ещё не поступали."
    events = cluster_events(result, cluster)
    events = events[(events.time >= day - 1) & (events.time < day)]
    arrivals = int(events.loc[events.event == "Прибытие партии", "quantity"].sum())
    cross = int(row.daily_cross_in)
    status = "Товара на складе нет." if row.stock == 0 else f"На складе осталось {int(row.stock)} шт."
    return (f"{cluster}, интервал [{day - 1}; {day}) суток. {status} "
            f"Поступило заказов: {int(row.daily_demand)}; обслужено: {int(row.daily_served)}, "
            f"из них со складов других кластеров: {cross}; потеряно: {int(row.daily_lost)}. "
            f"Прибыло с поставками: {arrivals} шт.; вернулось: {int(row.daily_returned)} шт. "
            f"Сейчас в пути: {int(row.in_transit)} шт.")


def metrics_at(result, day):
    total = result["totals"].query("day == @day").iloc[0]
    snapshot = result["snapshots"].query("day == @day")
    return {
        "Прибыль, ₽": float(total.profit),
        "Обслужено заказов": int(total.served),
        "Потеряно заказов": int(total.lost),
        "Обслуживание, %": float(total.service * 100) if total.demand else float("nan"),
        "На складах, шт.": int(snapshot.stock.sum()),
        "Сейчас в пути, шт.": int(snapshot.in_transit.sum()),
    }


def comparison_table(left, right, day):
    table = pd.DataFrame({"Прогон A": metrics_at(left, day), "Прогон B": metrics_at(right, day)})
    table["Разница B − A"] = table["Прогон B"] - table["Прогон A"]
    return table.rename_axis("Показатель").reset_index()

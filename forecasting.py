"""Четыре простых варианта прогноза. На входе только прошлая история."""

import numpy as np


METHODS = {
    "M0": "M0 — текущая практика: 12 → 30 дней",
    "M1": "M1 — среднее за 28 дней",
    "M2": "M2 — сглаживание и день недели",
    "M3": "M3 — метод Кростона",
}


def forecast_daily(history, method, next_day=0, horizon=7):
    """Вернуть прогноз среднего количества заказов в сутки."""
    values = np.asarray(history, dtype=float)
    if len(values) == 0:
        return 0.0

    if method in ("M0", "M1"):
        return float(values[-28:].mean())

    if method == "M2":
        # Простое экспоненциальное сглаживание с небольшим весом дня недели.
        window = values[-56:]
        level = float(window[0])
        for value in window[1:]:
            level = 0.25 * value + 0.75 * level
        weekdays = (np.arange(len(values)) - len(values) + next_day) % 7
        week = []
        mean = float(window.mean())
        for weekday in range(7):
            sample = window[weekdays[-56:] == weekday]
            factor = float(sample.mean()) / mean if len(sample) and mean > 0 else 1.0
            week.append(0.5 + 0.5 * factor)
        future_weights = [week[(next_day + offset) % 7] for offset in range(max(1, horizon))]
        return max(0.0, level * float(np.mean(future_weights)))

    if method == "M3":
        positive = np.flatnonzero(values > 0)
        if len(positive) == 0:
            return 0.0
        first = int(positive[0])
        size = float(values[first])
        interval = float(first + 1)
        previous = first
        for index in positive[1:]:
            size = 0.2 * values[index] + 0.8 * size
            interval = 0.2 * (index - previous) + 0.8 * interval
            previous = int(index)
        return float(size / interval)

    raise ValueError(f"Неизвестный метод: {method}")

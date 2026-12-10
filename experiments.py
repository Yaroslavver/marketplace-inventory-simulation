"""Повторные прогоны: таблица наблюдений и статистика по независимым seed."""

from dataclasses import replace

import pandas as pd
from scipy.stats import t

from forecasting import METHODS
from model import Config, simulate


KINDS = {
    "methods": "Сравнение методов",
    "safety": "Подбор страхового запаса",
    "demand": "Изменение спроса",
    "lead": "Изменение сроков поставки",
}
METRICS = ("profit", "service", "lost", "average_stock", "cross_orders")


def experiment_config(base, kind, value):
    if kind == "methods":
        return replace(base)
    if kind == "safety":
        return replace(base, safety_stock=int(value))
    if kind == "demand":
        return replace(base, demand_rates=tuple(rate * value for rate in base.demand_rates))
    if kind == "lead":
        return replace(base, lead_min=base.lead_min * value,
                       lead_mode=base.lead_mode * value, lead_max=base.lead_max * value)
    raise ValueError("Неизвестный тип эксперимента.")


def run_experiment(base, kind, methods, values, repeats=30, progress=None):
    base.validate()
    if kind not in KINDS or not methods or any(m not in METHODS for m in methods):
        raise ValueError("Выберите тип эксперимента и известные методы.")
    if len(set(methods)) != len(methods):
        raise ValueError("Методы не должны повторяться.")
    if not isinstance(repeats, int) or not 2 <= repeats <= 100:
        raise ValueError("Нужно от 2 до 100 повторений.")
    if not base.replenishment and kind in ("methods", "safety", "lead"):
        raise ValueError("Включите пополнение: без него методы и параметры поставок не меняют решения.")
    if kind == "safety" and "M0" in methods:
        raise ValueError("Страховой запас не используется в M0. Выберите M1–M3.")
    values = [0] if kind == "methods" else list(values)
    if not values or len(set(values)) != len(values):
        raise ValueError("Нужны неповторяющиеся значения параметра.")
    for value in values:
        if kind == "safety" and (value < 0 or int(value) != value):
            raise ValueError("Запас задаётся целыми неотрицательными числами.")
        cfg = experiment_config(base, kind, value)
        cfg.validate()
    total = len(methods) * len(values) * repeats
    if total > 2000:
        raise ValueError("За одну серию допускается не более 2000 прогонов.")
    records = []
    for value in values:
        variant = experiment_config(base, kind, value)
        for repeat in range(repeats):
            # Один seed во всех вариантах повторения; новый seed в следующем.
            for method in methods:
                cfg = replace(variant, seed=base.seed + repeat, method=method)
                summary = simulate(cfg)["summary"]
                records.append({**summary, "value": value, "seed": cfg.seed, "repeat": repeat + 1})
                if progress:
                    progress(len(records), total)
    return pd.DataFrame(records)


def aggregate_runs(raw, service_target=0.95):
    """Двусторонний 95% t-интервал среднего, а не диапазон отдельных исходов."""
    records = []
    for (method, value), group in raw.groupby(["method", "value"], sort=False):
        n = len(group)
        row = {"method": method, "value": value, "runs": n,
               "target_share": float((group.service >= service_target).mean()),
               "no_demand_runs": int((group.demand == 0).sum())}
        for metric in METRICS:
            mean = float(group[metric].mean())
            sd = float(group[metric].std(ddof=1))
            half_width = float(t.ppf(0.975, n - 1)) * sd / n**0.5
            row.update({f"{metric}_mean": mean, f"{metric}_std": sd,
                        f"{metric}_low": mean - half_width, f"{metric}_high": mean + half_width})
        records.append(row)
    return pd.DataFrame(records)

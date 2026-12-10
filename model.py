"""Дискретно-событийная модель одного товара в пяти кластерах.

Здесь нет Streamlit и отрисовки. Модель можно запускать отдельно и тестировать.
Все исходные параметры пока демонстрационные, а не реальные тарифы OZON.
"""

from dataclasses import dataclass
from datetime import date, timedelta
import math

import numpy as np
import pandas as pd
import simpy

from forecasting import METHODS, forecast_daily


CLUSTERS = tuple(f"Кластер {i}" for i in range(1, 6))
MONTH_WEIGHTS = (1.0, 0.9, 0.8, 0.8, 0.9, 1.0, 1.0, 1.1, 1.2, 1.3, 1.6, 3.0)


@dataclass
class Config:
    days: int = 365
    seed: int = 42
    method: str = "M1"
    demand_rates: tuple = (2.0, 1.4, 1.0, 0.8, 0.6)
    initial_stock: tuple = (30, 21, 15, 12, 9)
    seasonal: bool = True
    replenishment: bool = True
    review_days: int = 7
    safety_stock: int = 15
    lead_min: float = 10.0
    lead_mode: float = 12.0
    lead_max: float = 20.0
    cross_probability: float = 0.7
    buyout_probability: float = 0.95
    return_min: float = 3.0
    return_max: float = 10.0
    price: float = 1000.0
    unit_cost: float = 400.0
    commission: float = 0.15
    delivery_cost: float = 100.0
    cross_extra_cost: float = 80.0
    return_cost: float = 50.0
    supply_cost: float = 15.0
    storage_cost: float = 0.5

    def validate(self):
        if not isinstance(self.days, int) or self.days < 1:
            raise ValueError("Период должен быть положительным целым числом.")
        if not isinstance(self.seed, int) or self.seed < 0:
            raise ValueError("Seed должен быть неотрицательным целым числом.")
        if self.method not in METHODS:
            raise ValueError("Неизвестный метод прогнозирования.")
        if len(self.demand_rates) != 5 or len(self.initial_stock) != 5:
            raise ValueError("Нужно задать пять кластеров.")
        if any(not math.isfinite(x) or x < 0 for x in self.demand_rates):
            raise ValueError("Интенсивность спроса не может быть отрицательной.")
        if any(not isinstance(x, (int, np.integer)) or x < 0 for x in self.initial_stock):
            raise ValueError("Начальные запасы — целые неотрицательные числа.")
        if self.review_days < 1 or not isinstance(self.review_days, int):
            raise ValueError("Интервал планирования должен быть целым и не меньше суток.")
        if not 0 < self.lead_min <= self.lead_mode <= self.lead_max:
            raise ValueError("Проверьте минимальный, наиболее вероятный и максимальный сроки.")
        if not 0 < self.return_min <= self.return_max:
            raise ValueError("Проверьте сроки возврата.")
        for value in (self.cross_probability, self.buyout_probability, self.commission):
            if not 0 <= value <= 1:
                raise ValueError("Вероятности и доли должны находиться от 0 до 1.")
        if not isinstance(self.safety_stock, (int, np.integer)) or self.safety_stock < 0:
            raise ValueError("Страховой запас — целое неотрицательное количество штук.")
        for value in (self.price, self.unit_cost, self.delivery_cost,
                      self.cross_extra_cost, self.return_cost, self.supply_cost, self.storage_cost):
            if not math.isfinite(value) or value < 0:
                raise ValueError("Запас и денежные параметры не могут быть отрицательными.")

    @property
    def mean_lead(self):
        return (self.lead_min + self.lead_mode + self.lead_max) / 3


def daily_rate(config, cluster, day):
    current_date = date(2026, 1, 1) + timedelta(days=day)
    season = MONTH_WEIGHTS[current_date.month - 1] if config.seasonal else 1.0
    weekday = 1.15 if current_date.weekday() in (5, 6) else 0.94
    return config.demand_rates[cluster] * season * weekday


def make_scenario(config):
    """Случайность заранее задаётся независимо от выбранного метода.

    Раздельные генераторы и привязка срока поставки к дню планирования
    сохраняют одинаковые внешние условия при сравнении методов.
    """
    seed = np.random.SeedSequence(config.seed)
    demand_rng, outcome_rng, lead_rng, history_rng = [
        np.random.default_rng(part) for part in seed.spawn(4)
    ]
    orders = []
    for day in range(config.days):
        for cluster in range(5):
            count = demand_rng.poisson(daily_rate(config, cluster, day))
            for moment in demand_rng.uniform(day, day + 1, count):
                orders.append({
                    "time": float(moment), "cluster": cluster,
                    "cross_draw": float(outcome_rng.random()),
                    "buyout_draw": float(outcome_rng.random()),
                    "return_delay": float(outcome_rng.uniform(config.return_min, config.return_max)),
                })
    orders.sort(key=lambda order: order["time"])
    lead_times = {}
    for day in range(0, config.days, config.review_days):
        for cluster in range(5):
            lead_times[day, cluster] = (
                config.lead_min if config.lead_min == config.lead_max else
                float(lead_rng.triangular(config.lead_min, config.lead_mode, config.lead_max))
            )
    training = [
        [int(history_rng.poisson(daily_rate(config, cluster, day))) for day in range(-28, 0)]
        for cluster in range(5)
    ]
    return {"orders": orders, "lead_times": lead_times, "training": training}


class InventoryModel:
    def __init__(self, config, scenario):
        self.config = config
        self.scenario = scenario
        self.env = simpy.Environment()
        self.stock = list(config.initial_stock)
        self.in_transit = [0] * 5
        self.pending_returns = [0] * 5
        self.forecasts = [0.0] * 5
        self.counts = {name: [0] * 5 for name in (
            "demand", "served", "lost", "sold", "cross_in", "cross_out", "sent", "returned"
        )}
        self.sales_history = np.zeros((config.days, 5), dtype=int)
        self.events = []
        self.snapshots = []
        self.totals = []
        self.storage_area = 0.0
        self.last_stock_change = 0.0
        self.env.process(self.order_flow())
        self.env.process(self.review_flow())
        self.env.process(self.monitor_flow())

    def update_storage(self):
        """Точный интеграл запаса по времени: штуки × сутки."""
        self.storage_area += sum(self.stock) * (self.env.now - self.last_stock_change)
        self.last_stock_change = self.env.now

    def log(self, event, cluster, quantity, description, other=None):
        self.events.append({
            "time": float(self.env.now), "event": event, "cluster": CLUSTERS[cluster],
            "other": CLUSTERS[other] if other is not None else "",
            "quantity": int(quantity), "description": description,
        })

    def order_flow(self):
        for order in self.scenario["orders"]:
            yield self.env.timeout(order["time"] - self.env.now)
            self.handle_order(order)

    def handle_order(self, order):
        requested = order["cluster"]
        self.counts["demand"][requested] += 1
        source = requested
        if self.stock[requested] == 0:
            donor = int(np.argmax(self.stock))
            if self.stock[donor] > 0 and order["cross_draw"] < self.config.cross_probability:
                source = donor
                self.counts["cross_in"][requested] += 1
                self.counts["cross_out"][source] += 1
            else:
                self.counts["lost"][requested] += 1
                self.log("Отказ", requested, 1, "Заказ не обслужен: товара нет или межкластерная доставка недоступна.")
                return

        self.update_storage()
        self.stock[source] -= 1
        self.counts["served"][requested] += 1
        day = int(self.env.now)
        # Продавец видит только обслуженные заказы; потерянный спрос в прогноз не попадает.
        self.sales_history[day, requested] += 1
        cross = source != requested
        event = "Из другого кластера" if cross else "Местный заказ"
        text = f"Заказ для {CLUSTERS[requested]} отгружен из {CLUSTERS[source]}."
        self.log(event, requested, 1, text, other=source if cross else None)
        if order["buyout_draw"] < self.config.buyout_probability:
            self.counts["sold"][source] += 1
        else:
            self.pending_returns[source] += 1
            self.env.process(self.return_flow(source, order["return_delay"]))

    def return_flow(self, cluster, delay):
        yield self.env.timeout(delay)
        self.update_storage()
        self.pending_returns[cluster] -= 1
        self.stock[cluster] += 1
        self.counts["returned"][cluster] += 1
        self.log("Возврат", cluster, 1, "Невыкупленный товар вернулся на склад отгрузки.")

    def review_flow(self):
        while True:
            day = int(self.env.now)
            for cluster in range(5):
                history = self.scenario["training"][cluster] + self.sales_history[:day, cluster].tolist()
                horizon = self.config.mean_lead + self.config.review_days
                prediction = forecast_daily(history, self.config.method, next_day=day, horizon=math.ceil(horizon))
                self.forecasts[cluster] = prediction
                if not self.config.replenishment:
                    continue
                position = self.stock[cluster] + self.in_transit[cluster]
                if self.config.method == "M0":
                    quantity = math.ceil(30 * prediction - position) if position < 12 * prediction else 0
                else:
                    quantity = math.ceil(prediction * horizon + self.config.safety_stock - position)
                quantity = max(0, quantity)
                if quantity:
                    delay = self.scenario["lead_times"][day, cluster]
                    self.in_transit[cluster] += quantity
                    self.counts["sent"][cluster] += quantity
                    self.log("Отправка партии", cluster, quantity,
                             f"Отправлено {quantity} шт.; прибытие на сутки {self.env.now + delay:.1f}.")
                    self.env.process(self.supply_flow(cluster, quantity, delay))
            yield self.env.timeout(self.config.review_days)

    def supply_flow(self, cluster, quantity, delay):
        yield self.env.timeout(delay)
        self.update_storage()
        self.in_transit[cluster] -= quantity
        self.stock[cluster] += quantity
        self.log("Прибытие партии", cluster, quantity, f"Партия из {quantity} шт. принята на склад.")

    def profit(self):
        cfg = self.config
        sold = sum(self.counts["sold"])
        served = sum(self.counts["served"])
        not_bought = served - sold
        area = self.storage_area + sum(self.stock) * (self.env.now - self.last_stock_change)
        return (sold * (cfg.price * (1 - cfg.commission) - cfg.unit_cost)
                - served * cfg.delivery_cost
                - sum(self.counts["cross_out"]) * cfg.cross_extra_cost
                - not_bought * cfg.return_cost
                - sum(self.counts["sent"]) * cfg.supply_cost
                - area * cfg.storage_cost)

    def snapshot(self):
        for cluster, name in enumerate(CLUSTERS):
            self.snapshots.append({
                "day": int(self.env.now), "cluster": name, "stock": self.stock[cluster],
                "in_transit": self.in_transit[cluster], "pending_returns": self.pending_returns[cluster],
                "forecast": self.forecasts[cluster],
                **{key: values[cluster] for key, values in self.counts.items()},
            })
        demand = sum(self.counts["demand"])
        self.totals.append({
            "day": int(self.env.now), "profit": self.profit(), "demand": demand,
            "served": sum(self.counts["served"]), "lost": sum(self.counts["lost"]),
            "service": sum(self.counts["served"]) / demand if demand else 1.0,
        })

    def monitor_flow(self):
        while True:
            yield self.env.timeout(1)
            self.snapshot()

    def run(self):
        self.snapshot()  # Открытие первого дня, ещё до первого планирования.
        self.env.run(until=self.config.days)
        self.update_storage()
        self.snapshot()  # Состояние на границе периода; события с time == days не включаются.
        initial = sum(self.config.initial_stock)
        sent = sum(self.counts["sent"])
        accounted = sum(self.stock) + sum(self.in_transit) + sum(self.pending_returns) + sum(self.counts["sold"])
        balance_error = initial + sent - accounted
        assert balance_error == 0, "Нарушен баланс товара"
        assert min(self.stock + self.in_transit + self.pending_returns) >= 0
        summary = dict(self.totals[-1])
        summary.update({
            "method": self.config.method, "sold": sum(self.counts["sold"]),
            "cross_orders": sum(self.counts["cross_out"]),
            "average_stock": self.storage_area / self.config.days,
            "stock": sum(self.stock), "in_transit": sum(self.in_transit),
            "pending_returns": sum(self.pending_returns), "initial": initial, "sent": sent,
            "balance_error": balance_error,
        })
        return {
            "snapshots": pd.DataFrame(self.snapshots), "totals": pd.DataFrame(self.totals),
            "events": pd.DataFrame(self.events, columns=["time", "event", "cluster", "other", "quantity", "description"]),
            "summary": summary,
        }


def simulate(config):
    config.validate()
    return InventoryModel(config, make_scenario(config)).run()


if __name__ == "__main__":
    result = simulate(Config())
    for key, value in result["summary"].items():
        print(f"{key}: {value}")

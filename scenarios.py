"""Готовые условия. Сценарий меняет параметры, а не подменяет результаты."""

from dataclasses import replace

from model import Config


SCENARIOS = {
    "normal": {
        "name": "Обычная работа", "scale": 1.0, "lead_factor": 1.0,
        "replenishment": True,
        "description": "Базовый спрос, сезонность включена, поставки занимают 10–20 суток.",
    },
    "high": {
        "name": "Повышенный спрос", "scale": 2.0, "lead_factor": 1.0,
        "replenishment": True,
        "description": "Интенсивность спроса вдвое выше базовой на всём периоде; сезонность сохраняется.",
    },
    "no_supply": {
        "name": "Без пополнения", "scale": 1.0, "lead_factor": 1.0,
        "replenishment": False,
        "description": "Новые партии не отправляются. Начальный запас расходуется; возвраты продолжаются.",
    },
    "delay": {
        "name": "Задержки поставок", "scale": 1.0, "lead_factor": 1.75,
        "replenishment": True,
        "description": "Все сроки поставок увеличены в 1,75 раза: 17,5–35 суток, в среднем 24,5.",
    },
}


def apply_scenario(base, name):
    """Оставить seed, метод, период, начальные запасы и экономику общими.

    Спрос и сроки берутся от базовых значений Config, поэтому повторное
    применение сценария не умножает спрос или сроки ещё раз.
    """
    if name == "current":
        return replace(base)
    preset = SCENARIOS[name]
    defaults = Config()
    return replace(
        base,
        demand_rates=tuple(rate * preset["scale"] for rate in defaults.demand_rates),
        lead_min=defaults.lead_min * preset["lead_factor"],
        lead_mode=defaults.lead_mode * preset["lead_factor"],
        lead_max=defaults.lead_max * preset["lead_factor"],
        replenishment=preset["replenishment"], seasonal=True,
    )


def scenario_name(key):
    return "Текущие параметры" if key == "current" else SCENARIOS[key]["name"]

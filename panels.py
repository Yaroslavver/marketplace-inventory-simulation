"""Отдельные экраны сравнения прогонов и повторных экспериментов."""

from dataclasses import replace

import pandas as pd
import streamlit as st

from analysis import comparison_table, day_explanation
from experiments import KINDS, aggregate_runs, run_experiment
from forecasting import METHODS
from model import CLUSTERS
from scenarios import SCENARIOS, apply_scenario, scenario_name
from visuals import compare_figure, experiment_figure, network_figure

PLOT_CONFIG = {"displayModeBar": False}


def describe_config(config):
    return (f"{METHODS[config.method]}; {config.days} суток; seed={config.seed}; "
            f"спрос {', '.join(f'{x:g}' for x in config.demand_rates)} шт./сут. до сезонных поправок; "
            f"поставка {config.lead_min:g}–{config.lead_max:g} суток; "
            f"пополнение {'включено' if config.replenishment else 'выключено'}; "
            f"страховой запас {config.safety_stock} шт.")


def render_comparison(active_config, simulate_cached):
    st.subheader("Сравнение двух прогонов")
    st.write("Здесь можно подробно разобрать два отдельных случая. Для статистического вывода используйте вкладку «Эксперименты».")
    pass  # Подробные пояснения приведены в руководстве.
    choices = ["current", *SCENARIOS]
    with st.form("two_runs"):
        cols = st.columns(2)
        selection = []
        for i, label in enumerate(("A", "B")):
            with cols[i]:
                st.markdown(f"**Прогон {label}**")
                scenario = st.selectbox("Условия", choices, index=0 if i == 0 else 2,
                                        format_func=scenario_name, key=f"pair_scenario_{label}")
                method = st.selectbox("Метод", list(METHODS), index=list(METHODS).index(active_config.method),
                                      format_func=METHODS.get, key=f"pair_method_{label}")
                safety = st.number_input("Страховой запас, шт.", min_value=0, max_value=10000,
                                         value=active_config.safety_stock, step=1, key=f"pair_safety_{label}")
                selection.append((scenario, method, safety))
        submitted = st.form_submit_button("Рассчитать два прогона", type="primary")
    if submitted:
        configs = [replace(apply_scenario(active_config, scenario), method=method, safety_stock=int(safety))
                   for scenario, method, safety in selection]
        with st.spinner("Рассчитываем A и B…"):
            results = [simulate_cached(cfg) for cfg in configs]
        st.session_state.pair = dict(configs=configs, results=results,
                                     names=[scenario_name(x[0]) for x in selection])
        st.session_state.pair_day = active_config.days
        st.session_state.saved_pair_day = active_config.days
    if "pair" not in st.session_state:
        st.info("Выберите условия A и B и нажмите «Рассчитать два прогона».")
        return
    pair = st.session_state.pair
    left, right = pair["results"]
    horizon = pair["configs"][0].days
    pass  # Подробные пояснения приведены в руководстве.
    for i, label in enumerate(("A", "B")):
        st.write(f"**{label}: {pair['names'][i]}.** {describe_config(pair['configs'][i])}")
    if "pair_day" not in st.session_state:
        st.session_state.pair_day = st.session_state.get("saved_pair_day", horizon)
    day = st.slider("Общие модельные сутки A и B", 0, horizon, key="pair_day")
    st.session_state.saved_pair_day = day
    cols = st.columns(2)
    for col, result, label in zip(cols, (left, right), ("A", "B")):
        with col:
            st.markdown(f"**Прогон {label} · состояние на сутки {day}**")
            snapshot = result["snapshots"].query("day == @day")
            events = result["events"]
            events = events[(events.time >= max(0, day-1)) & (events.time < day)]
            st.plotly_chart(network_figure(snapshot, events), width="stretch",
                            config=PLOT_CONFIG, key=f"pair_network_{label}")
    st.dataframe(comparison_table(left, right, day).round(2), hide_index=True, width="stretch")
    cluster = st.selectbox("Запас для сравнения", ["Вся сеть", *CLUSTERS], key="pair_cluster")
    st.plotly_chart(compare_figure(left, right, day, None if cluster == "Вся сеть" else cluster),
                    width="stretch", theme=None, config=PLOT_CONFIG, key="pair_chart")
    if cluster != "Вся сеть":
        st.write("**A.** " + day_explanation(left, cluster, day))
        st.write("**B.** " + day_explanation(right, cluster, day))
    pass  # Подробные пояснения приведены в руководстве.


def parse_values(text):
    try:
        values = [float(part.strip().replace(",", ".")) for part in text.split(";") if part.strip()]
    except ValueError as exc:
        raise ValueError("Укажите числа через точку с запятой, например 0; 5; 10; 15.") from exc
    if not values or any(not pd.notna(x) or abs(x) == float("inf") for x in values):
        raise ValueError("Нужен непустой список конечных чисел.")
    return values


def render_experiments(active_config):
    st.subheader("Серии экспериментов")
    st.write("Одна серия автоматически повторяет выбранные варианты на разных seed. Она не изменяет текущий прогон и сравнение A/B.")
    kind = st.selectbox("Что исследуем", list(KINDS), format_func=KINDS.get, key="experiment_kind")
    with st.form("experiment_form"):
        scenario = st.selectbox("Условия серии", ["current", *SCENARIOS], format_func=scenario_name,
                                key="experiment_scenario")
        allowed = [m for m in METHODS if kind != "safety" or m != "M0"]
        default = allowed if kind == "methods" else [active_config.method if active_config.method in allowed else "M1"]
        methods = st.multiselect("Методы", allowed, default=default, format_func=METHODS.get,
                                 key=f"experiment_methods_{kind}")
        if kind == "methods":
            values_text = "0"
            pass  # Подробные пояснения приведены в руководстве.
        else:
            defaults = {"safety":"0; 5; 10; 15; 20; 30", "demand":"1; 1,5; 2", "lead":"1; 1,5; 2"}
            values_text = st.text_input("Значения через точку с запятой", defaults[kind], key=f"experiment_values_{kind}")
            pass  # Подробные пояснения приведены в руководстве.
        cols = st.columns(3)
        days = cols[0].number_input("Период каждого прогона, суток", 30, 730, active_config.days, step=1)
        repeats = cols[1].number_input("Повторений на вариант", 2, 100, 30, step=1)
        first_seed = cols[2].number_input("Первый seed серии", 0, 1000000, active_config.seed, step=1)
        target = st.number_input("Цель обслуживания, %", 0.0, 100.0, 95.0, step=1.0)
        submitted = st.form_submit_button("Запустить эксперимент", type="primary")
    if submitted:
        try:
            values = [0] if kind == "methods" else parse_values(values_text)
            base = replace(apply_scenario(active_config, scenario), days=int(days), seed=int(first_seed))
            progress = st.progress(0.0, text="Подготовка серии…")
            def advance(done, total):
                progress.progress(done/total, text=f"Выполнено прогонов: {done} из {total}")
            raw = run_experiment(base, kind, methods, values, int(repeats), advance)
            stats = aggregate_runs(raw, target/100)
            st.session_state.experiment = dict(raw=raw, stats=stats, kind=kind, base=base,
                                               target=target, scenario=scenario_name(scenario), repeats=int(repeats))
            progress.empty()
        except ValueError as exc:
            st.error(str(exc))
            if "progress" in locals():
                progress.empty()
    if "experiment" not in st.session_state:
        st.info("Выберите варианты и запустите серию. По умолчанию сравнение четырёх методов — 120 прогонов.")
        return
    data = st.session_state.experiment
    stats, raw, saved_kind = data["stats"], data["raw"], data["kind"]
    st.markdown(f"**Результат: {KINDS[saved_kind]}. Выполнено {len(raw)} прогонов.**")
    pass  # Подробные пояснения приведены в руководстве.
    table = stats[["method", "value", "runs", "profit_mean", "profit_std", "profit_low", "profit_high",
                   "service_mean", "target_share", "lost_mean", "average_stock_mean"]].copy()
    for col in ("service_mean", "target_share"):
        table[col] *= 100
    table.method = table.method.map(METHODS)
    if saved_kind == "methods":
        table = table.drop(columns="value")
    table = table.rename(columns={"method":"Метод", "value":"Значение параметра", "runs":"Прогонов",
        "profit_mean":"Средняя прибыль, ₽", "profit_std":"Разброс прибыли (σ), ₽",
        "profit_low":"Средняя прибыль: 95% ДИ от", "profit_high":"Средняя прибыль: 95% ДИ до",
        "service_mean":"Среднее обслуживание, %", "target_share":f"Прогонов с обслуживанием ≥ {data['target']:g}%, %",
        "lost_mean":"Средние потери заказов", "average_stock_mean":"Средний запас, шт."})
    st.dataframe(table.round(2), hide_index=True, width="stretch")
    metric = st.selectbox("Показатель графика серии", ["profit", "service", "lost", "average_stock"],
                          format_func={"profit":"Прибыль", "service":"Обслуживание", "lost":"Потерянные заказы", "average_stock":"Запас"}.get)
    fig = experiment_figure(stats, metric, saved_kind)
    if metric == "service":
        fig.add_hline(y=data["target"], line_dash="dash", line_color="#B34450",
                      annotation_text=f"Цель {data['target']:g}%")
    st.plotly_chart(fig, width="stretch", config=PLOT_CONFIG, key="experiment_plot")
    pass  # Подробные пояснения приведены в руководстве.
    if (raw.demand == 0).any():
        st.warning("Есть прогоны без спроса: в модели обслуживание для них условно равно 100%. Их нельзя использовать как подтверждение качества поставок.")
    st.markdown("**Результаты отдельных прогонов**")
    st.dataframe(raw[["method", "value", "repeat", "seed", "profit", "demand", "served", "lost", "service", "average_stock"]].rename(columns={
        "method":"Метод", "value":"Параметр", "repeat":"Повторение", "seed":"Seed", "profit":"Прибыль, ₽",
        "demand":"Заказы", "served":"Обслужено", "lost":"Потеряно", "service":"Обслуживание, доля", "average_stock":"Средний запас, шт."}),
        hide_index=True, width="stretch")

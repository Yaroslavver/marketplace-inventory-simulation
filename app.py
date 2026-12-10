"""Запуск из папки проекта: python -m streamlit run app.py"""

from dataclasses import replace

import pandas as pd
import streamlit as st

from analysis import cluster_daily, cluster_events, day_explanation
from forecasting import METHODS
from model import CLUSTERS, Config, simulate
from panels import PLOT_CONFIG, describe_config, render_comparison, render_experiments
from scenarios import SCENARIOS
from visuals import cluster_figure, inventory_figure, network_figure, profit_figure

st.set_page_config(page_title="Поставки OZON", page_icon="📦", layout="wide")
st.title("Поставки одного товара в пять кластеров")


@st.cache_data(show_spinner=False, max_entries=30)
def simulate_cached(config):
    return simulate(config)


def choose_preset():
    key = st.session_state.preset
    if key != "custom":
        preset = SCENARIOS[key]
        st.session_state.scale = preset["scale"]
        st.session_state.lead_factor = preset["lead_factor"]
        st.session_state.replenish = preset["replenishment"]
        st.session_state.seasonal = True


def sidebar_config():
    for key, value in dict(scale=1.0, lead_factor=1.0, replenish=True, seasonal=True).items():
        st.session_state.setdefault(key, value)
    with st.sidebar:
        st.header("Параметры прогона")
        preset_key = st.selectbox("Готовый сценарий", ["custom", *SCENARIOS], key="preset", on_change=choose_preset,
                                  format_func=lambda key: "Свои настройки" if key == "custom" else SCENARIOS[key]["name"])
        if preset_key != "custom":
            pass  # Подробные пояснения приведены в руководстве.
        with st.form("parameters"):
            method = st.selectbox("Прогноз и пополнение", list(METHODS), index=1, format_func=METHODS.get, key="main_method")
            days = st.slider("Период, суток", 30, 730, 365, step=1, key="main_days")
            seed = st.number_input("Seed случайного сценария", 0, 1000000, 42, step=1, key="main_seed")
            scale = st.slider("Множитель спроса", 0.0, 5.0, step=0.1, key="scale")
            initial = st.data_editor(pd.DataFrame({"Кластер": CLUSTERS, "Начальный запас, шт.": Config().initial_stock}),
                                     hide_index=True, disabled=["Кластер"], key="initial_stock_editor",
                                     column_config={"Начальный запас, шт.": st.column_config.NumberColumn(min_value=0, max_value=100000, step=1, required=True)})
            safety = st.number_input("Страховой запас, шт.", 0, 10000, 15, step=1, key="main_safety")
            pass  # Подробные пояснения приведены в руководстве.
            seasonal = st.checkbox("Сезонность: повышенный спрос в декабре", key="seasonal")
            replenish = st.checkbox("Еженедельное пополнение", key="replenish")
            lead_factor = st.slider("Множитель сроков поставки", 0.5, 3.0, step=0.05, key="lead_factor")
            pass  # Подробные пояснения приведены в руководстве.
            cross = st.slider("Вероятность доставки из другого кластера", 0.0, 1.0, 0.7, step=0.05)
            buyout = st.slider("Вероятность выкупа", 0.0, 1.0, 0.95, step=0.01)
            with st.expander("Экономика товара"):
                price = st.number_input("Цена продажи, ₽/шт.", 0.0, 1000000.0, 1000.0, step=50.0)
                cost = st.number_input("Закупочная стоимость, ₽/шт.", 0.0, 1000000.0, 400.0, step=50.0)
                commission = st.slider("Комиссия, %", 0, 60, 15)
                delivery = st.number_input("Доставка покупателю, ₽/заказ", 0.0, 100000.0, 100.0, step=10.0)
                cross_cost = st.number_input("Доплата за другой кластер, ₽/заказ", 0.0, 100000.0, 80.0, step=10.0)
                storage = st.number_input("Хранение, ₽/(шт. × сутки)", 0.0, 1000.0, 0.5, step=0.1)
            submitted = st.form_submit_button("Рассчитать новый прогон", type="primary", width="stretch")
        cfg = Config(days=int(days), seed=int(seed), method=method,
                     demand_rates=tuple(round(rate*scale, 3) for rate in Config().demand_rates),
                     initial_stock=tuple(int(x) for x in initial["Начальный запас, шт."]), safety_stock=int(safety),
                     seasonal=seasonal, replenishment=replenish,
                     lead_min=10*lead_factor, lead_mode=12*lead_factor, lead_max=20*lead_factor,
                     cross_probability=cross, buyout_probability=buyout, price=price, unit_cost=cost,
                     commission=commission/100, delivery_cost=delivery, cross_extra_cost=cross_cost, storage_cost=storage)
        pass  # Подробные пояснения приведены в руководстве.
    return cfg, submitted


config, submitted = sidebar_config()
if submitted or "result" not in st.session_state:
    with st.spinner("Рассчитываем события и сравнение методов…"):
        st.session_state.result = simulate_cached(config)
        st.session_state.config = config
        st.session_state.comparison = pd.DataFrame([simulate_cached(replace(config, method=m))["summary"] for m in METHODS])
        st.session_state.view_day = 0
        st.session_state.saved_view_day = 0
        st.session_state.playing = False

result = st.session_state.result
active_config = st.session_state.config
page = st.radio("Раздел", ["Модель и кластеры", "Сравнение двух прогонов", "Эксперименты"], horizontal=True, key="page")
if page != "Модель и кластеры":
    st.session_state.playing = False
elif "view_day" not in st.session_state:
    st.session_state.view_day = st.session_state.get("saved_view_day", 0)


@st.fragment(run_every=0.8 if st.session_state.playing else None)
def playback():
    if st.session_state.playing:
        st.session_state.view_day = min(active_config.days, st.session_state.view_day+1)
        if st.session_state.view_day == active_config.days:
            st.session_state.playing = False
            st.rerun()
    pass  # Подробные пояснения приведены в руководстве.
    controls = st.columns([1,1,1,1,4])
    if controls[0].button("▶ Пуск" if not st.session_state.playing else "⏸ Пауза", key="play"):
        if st.session_state.view_day == active_config.days:
            st.session_state.view_day = 0
        st.session_state.playing = not st.session_state.playing
        st.rerun()
    if controls[1].button("+1 сутки", key="step", disabled=st.session_state.playing):
        st.session_state.view_day = min(active_config.days, st.session_state.view_day+1)
    if controls[2].button("В начало", key="start"):
        st.session_state.playing = False
        st.session_state.view_day = 0
        st.rerun()
    if controls[3].button("В конец", key="end"):
        st.session_state.playing = False
        st.session_state.view_day = active_config.days
        st.rerun()
    day = st.slider("Модельные сутки", 0, active_config.days, key="view_day", disabled=st.session_state.playing)
    st.session_state.saved_view_day = day
    pass  # Подробные пояснения приведены в руководстве.
    snapshot = result["snapshots"].query("day == @day")
    total = result["totals"].query("day == @day").iloc[0]
    events = result["events"]
    day_events = events[(events.time >= max(0, day-1)) & (events.time < day)]
    metrics = st.columns(4)
    metrics[0].metric("На складах, шт.", int(snapshot.stock.sum()))
    metrics[1].metric("Сейчас в пути, шт.", int(snapshot.in_transit.sum()))
    metrics[2].metric("Обслужено заказов", int(total.served))
    metrics[3].metric("Уровень обслуживания", f"{total.service:.1%}" if total.demand else "Нет спроса")
    scene, detail, graphs, journal = st.tabs(["2D-схема", "Подробно о кластере", "Графики", "События и остатки"])
    with scene:
        st.markdown(f"**Состояние на сутки {day}. Отгрузки за интервал [{max(0,day-1)}; {day}).**")
        st.plotly_chart(network_figure(snapshot, day_events), width="stretch", config=PLOT_CONFIG, key="network")
        st.markdown("Фиолетовые стрелки — отправленные продавцом партии, которые сейчас в пути.  \nОранжевые стрелки — отгрузки со склада сразу покупателям другого кластера за последние сутки.  \nСерые стрелки — направление местного обслуживания, без обозначения количества.  \nКрасноватый склад — нулевой остаток. Блоки покупателей имеют нейтральный цвет.")
    with detail:
        cluster = st.selectbox("Выберите кластер", CLUSTERS, key="detail_cluster")
        st.info(day_explanation(result, cluster, day))
        st.plotly_chart(cluster_figure(result, cluster, day), width="stretch", config=PLOT_CONFIG, key="cluster_chart")
        pass  # Подробные пояснения приведены в руководстве.
        history = cluster_daily(result, cluster).query("day <= @day")
        st.dataframe(history[["day", "stock", "in_transit", "daily_demand", "daily_served", "daily_lost", "daily_cross_in", "daily_sent", "daily_returned"]].rename(columns={
            "day":"Сутки", "stock":"На складе, шт.", "in_transit":"Сейчас в пути, шт.", "daily_demand":"Заказов за сутки",
            "daily_served":"Обслужено за сутки", "daily_lost":"Потеряно за сутки", "daily_cross_in":"Из других складов",
            "daily_sent":"Отправлено продавцом, шт.", "daily_returned":"Вернулось, шт."}), hide_index=True, width="stretch")
        st.markdown("**События выбранного кластера до выбранного момента**")
        st.dataframe(cluster_events(result, cluster, day).rename(columns={"time":"Сутки", "event":"Событие", "cluster":"Кластер заказа / партии", "other":"Склад отгрузки", "quantity":"Количество", "description":"Описание"}), hide_index=True, width="stretch")
    with graphs:
        smooth = st.radio("Вид графика запасов", ["Остатки по суткам", "Среднее за 7 суток"], horizontal=True, key="smooth")
        st.plotly_chart(inventory_figure(result["snapshots"].query("day <= @day"), smooth != "Остатки по суткам"),
                        width="stretch", config=PLOT_CONFIG, key="inventory")
        st.plotly_chart(profit_figure(result["totals"].query("day <= @day")), width="stretch", config=PLOT_CONFIG, key="profit")
        arrivals = events[(events.event == "Прибытие партии") & (events.time < day)].quantity.sum()
        pass  # Подробные пояснения приведены в руководстве.
    with journal:
        st.markdown(f"**Остатки на сутки {day}**")
        pass  # Подробные пояснения приведены в руководстве.
        st.dataframe(snapshot[["cluster","stock","in_transit","pending_returns","forecast","demand","served","lost"]].rename(columns={
            "cluster":"Кластер", "stock":"На складе", "in_transit":"В пути", "pending_returns":"Ожидается возврат",
            "forecast":"Прогноз, шт./сут.", "demand":"Заказов с начала", "served":"Обслужено с начала", "lost":"Потеряно с начала"}), hide_index=True, width="stretch")
        scope = st.radio("Показать события", ["До выбранного момента", "За последние сутки", "За весь прогон"], horizontal=True, key="event_scope")
        visible_events = events[events.time < day] if scope == "До выбранного момента" else day_events if scope == "За последние сутки" else events
        pass  # Подробные пояснения приведены в руководстве.
        st.dataframe(visible_events.rename(columns={"time":"Сутки", "event":"Событие", "cluster":"Кластер заказа / партии", "other":"Склад отгрузки", "quantity":"Количество", "description":"Описание"}), hide_index=True, width="stretch")


if page == "Модель и кластеры":
    playback()
    st.subheader("Сравнение методов на одном сценарии")
    pass  # Подробные пояснения приведены в руководстве.
    table = st.session_state.comparison.copy()
    table.method = table.method.map(METHODS)
    table.service = table.service.map(lambda x: f"{x:.1%}")
    st.dataframe(table[["method", "profit", "service", "lost", "cross_orders", "average_stock"]].rename(columns={
        "method":"Метод", "profit":"Прибыль, ₽", "service":"Обслуживание", "lost":"Потеряно заказов", "cross_orders":"Из другого кластера", "average_stock":"Средний общий запас, шт."}), hide_index=True, width="stretch")
elif page == "Сравнение двух прогонов":
    render_comparison(active_config, simulate_cached)
else:
    render_experiments(active_config)

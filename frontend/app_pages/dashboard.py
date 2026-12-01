from datetime import datetime
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from backend.nilm_engine import RATINGS, predict_appliances
from frontend.auth_guard import require_admin
from frontend.data_cache import cached_admin_settings
from frontend.history import append_history_point, trim_history
from frontend.symbiote_toggle import symbiote_appliance_toggle
from frontend.ui_theme import (
    APPLIANCE_ICONS,
    APPLIANCE_SLUGS,
    chart_theme_colors,
    style_plotly_fig,
)

session = require_admin()

if "history" not in st.session_state:
    st.session_state["history"] = []
trim_history(st.session_state["history"])
if "last_input_signature" not in st.session_state:
    st.session_state["last_input_signature"] = None
if "last_sim_noise" not in st.session_state:
    st.session_state["last_sim_noise"] = 0.0

try:
    saved_settings = cached_admin_settings(session)
except Exception:
    saved_settings = {"default_tariff_inr": 8.0, "high_load_threshold_w": 2000}

default_tariff = float(saved_settings.get("default_tariff_inr", 8.0))
high_load_threshold = int(saved_settings.get("high_load_threshold_w", 2000))

st.sidebar.header("Home configuration")

tariff = st.sidebar.number_input(
    "Electricity tariff (₹/kWh)",
    min_value=0.0,
    value=default_tariff,
    step=0.5,
)

voltage = st.sidebar.number_input(
    "Simulated voltage (V)",
    value=230.0,
    min_value=100.0,
    max_value=300.0,
)

st.sidebar.subheader("Appliance simulator")

appliance_names = list(RATINGS.keys())

with st.sidebar:
    with st.grid("auto", min_column_width=240, gap="xsmall"):
        states = {
            name: symbiote_appliance_toggle(
                name=name,
                watts=RATINGS[name],
                key=f"symbiote_{APPLIANCE_SLUGS[name]}",
            )
            for name in appliance_names
        }

    if st.button(
        "Clear load history",
        key="clear_history_btn",
        icon=":material/delete_sweep:",
        width="stretch",
    ):
        st.session_state["history"] = []
        st.session_state["last_input_signature"] = None
        st.session_state["last_sim_noise"] = 0.0

st.sidebar.caption("All readings are software simulated.")

true_power = sum(RATINGS[name] for name in appliance_names if states[name])
signature = (tuple(states[name] for name in appliance_names), round(voltage, 2))
if true_power <= 0:
    noise = 0.0
    st.session_state["last_sim_noise"] = 0.0
elif signature != st.session_state["last_input_signature"]:
    noise = float(np.random.normal(0, 3))
    st.session_state["last_sim_noise"] = noise
else:
    noise = float(st.session_state["last_sim_noise"])

simulated_power = max(true_power + noise, 0.0)
current = simulated_power / voltage if voltage > 0 else 0.0

kpi_grid = st.grid(4, min_column_width=160, gap="small")
kpi_grid.metric("Aggregate Power", f"{simulated_power:.1f} W", border=True)
kpi_grid.metric("Voltage", f"{voltage:.1f} V", border=True)
kpi_grid.metric("Current", f"{current:.2f} A", border=True)
kpi_grid.metric("Active Appliances", sum(states.values()), border=True)

results = None
estimated_power = 0
prediction_error = None

if simulated_power > 0:
    try:
        results, estimated_power = predict_appliances(
            voltage,
            current,
            simulated_power,
        )
    except Exception as error:
        prediction_error = error
else:
    results = {name: {"state": 0, "power": 0} for name in appliance_names}

if prediction_error is None and results is not None:
    if signature != st.session_state["last_input_signature"]:
        entry = {
            "Timestamp": datetime.now(),
            "Aggregate Power (W)": round(simulated_power, 1),
        }
        for name in appliance_names:
            entry[name] = results[name]["power"]
        append_history_point(st.session_state["history"], entry)
        st.session_state["last_input_signature"] = signature


@st.fragment
def _render_energy_analytics(est_power: int, rate_inr: float) -> None:
    st.subheader("Energy analytics")
    hours = st.slider(
        "Estimated daily operating duration (hours)",
        min_value=1,
        max_value=24,
        value=5,
        key="energy_duration_hours",
    )

    daily_energy = (est_power * hours) / 1000
    daily_cost = daily_energy * rate_inr
    monthly_cost = daily_cost * 30

    analytics_grid = st.grid(3, min_column_width=180, gap="small")
    analytics_grid.metric("Daily Energy", f"{daily_energy:.2f} kWh", border=True)
    analytics_grid.metric("Daily Cost", f"₹{daily_cost:.2f}", border=True)
    analytics_grid.metric("Monthly Estimated Cost", f"₹{monthly_cost:.2f}", border=True)


st.subheader("Appliance disaggregation")

if prediction_error is not None:
    st.error(f"Model error: {prediction_error}")
    st.info(
        "Run `python -m backend.generate_data` and `python -m backend.train_model` first."
    )
elif simulated_power <= 0:
    st.info("Switch ON an appliance in the sidebar to start the simulation.")
else:
    disagg_grid = st.grid(3, min_column_width=210, gap="small", border=True)
    for name, appliance in results.items():
        icon = APPLIANCE_ICONS[name]
        with disagg_grid.cell():
            if appliance["state"] == 1:
                st.success(f"{icon} {name}: ON")
                st.metric("Estimated Power", f"{appliance['power']} W")
            else:
                st.info(f"{icon} {name}: OFF")
                st.metric("Estimated Power", "0 W")

    summary_grid = st.grid(2, min_column_width=200, gap="small")
    summary_grid.metric("Estimated Disaggregated Power", f"{estimated_power} W", border=True)
    summary_grid.metric("Aggregate Input", f"{simulated_power:.1f} W", border=True)

    chart_data = pd.DataFrame(
        {
            "Appliance": list(results.keys()),
            "Power": [value["power"] for value in results.values()],
        }
    )
    chart_data = chart_data[chart_data["Power"] > 0]

    if not chart_data.empty:
        appliance_colors, _, _, _ = chart_theme_colors()
        fig = px.bar(
            chart_data,
            x="Appliance",
            y="Power",
            color="Appliance",
            color_discrete_map=appliance_colors,
            title="Estimated Appliance Power",
        )
        style_plotly_fig(fig, show_legend=False)
        st.plotly_chart(
            fig,
            width="stretch",
            alt="Bar chart of estimated power consumption by active appliance",
        )

    _render_energy_analytics(estimated_power, tariff)

    st.subheader("Energy alert")
    if simulated_power > high_load_threshold:
        st.warning(f"High aggregate power detected (>{high_load_threshold} W)!")
    else:
        st.success(
            f"Aggregate power is within the simulation threshold ({high_load_threshold} W)."
        )

    report = pd.DataFrame(
        [
            {
                "Appliance": name,
                "State": value["state"],
                "Estimated_Power_W": value["power"],
            }
            for name, value in results.items()
        ]
    )

    st.subheader("Appliance report")
    st.dataframe(
        report,
        width="stretch",
        alt="Disaggregated appliance ON/OFF states and estimated wattage",
    )

    st.download_button(
        "Download Appliance Report",
        data=report.to_csv(index=False),
        file_name="nilm_report.csv",
        mime="text/csv",
        icon=":material/download:",
    )

history = st.session_state["history"]
if len(history) > 1 or (len(history) == 1 and simulated_power > 0):
    st.subheader("Appliance load history (ON / OFF timeline)")
    history_df = pd.DataFrame(history)
    melted = history_df.melt(
        id_vars=["Timestamp"],
        value_vars=appliance_names + ["Aggregate Power (W)"],
        var_name="Load",
        value_name="Power (W)",
    )
    appliance_colors, agg_color, _, _ = chart_theme_colors()
    color_map = {**appliance_colors, "Aggregate Power (W)": agg_color}
    timeline_fig = px.line(
        melted,
        x="Timestamp",
        y="Power (W)",
        color="Load",
        color_discrete_map=color_map,
        line_shape="hv",
        markers=True,
        title="Appliance Switching & Power History Over Time",
    )
    style_plotly_fig(timeline_fig, show_legend=True, show_x_grid=True)
    st.plotly_chart(
        timeline_fig,
        width="stretch",
        alt="Step line chart showing appliance switching and power history over time",
    )

from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from backend.nilm_engine import RATINGS, load_model
from frontend.auth_guard import require_admin
from frontend.ui_theme import chart_theme_colors, style_plotly_fig

_DATASET_PATH = (
    Path(__file__).resolve().parents[2]
    / "backend"
    / "data"
    / "nilm_data.csv"
)

require_admin()


@st.cache_data(max_entries=4)
def _load_dataset(path: str = str(_DATASET_PATH)) -> pd.DataFrame:
    return pd.read_csv(path)


@st.cache_data(max_entries=4)
def _compute_activation_counts(path: str, names: tuple[str, ...]) -> pd.DataFrame:
    data = _load_dataset(path)
    return pd.DataFrame(
        {
            "Appliance": list(names),
            "Active Samples": [int(data[name].sum()) for name in names],
        }
    )


@st.fragment
def _render_dataset_sample(dataset_frame: pd.DataFrame) -> None:
    st.subheader("Dataset sample")
    row_limit = st.slider(
        "Preview rows",
        min_value=10,
        max_value=200,
        value=25,
        step=5,
        key="analytics_preview_rows",
    )
    st.dataframe(
        dataset_frame.head(row_limit),
        width="stretch",
        alt="Preview of synthetic NILM training dataset",
    )


st.subheader("Dataset & model analytics")
st.caption("Protected administrator view of synthetic training readings and model metadata.")

try:
    df = _load_dataset()
    bundle = load_model()
except Exception as exc:
    st.error(f"Could not load NILM artifacts: {exc}")
    st.info(
        "Run `python -m backend.generate_data` and "
        "`python -m backend.train_model` first."
    )
    st.stop()

appliance_names = tuple(RATINGS.keys())

kpi = st.grid(4, min_column_width=160, gap="small")
kpi.metric("Dataset Rows", f"{len(df):,}", border=True)
kpi.metric("Mean Power", f"{df['Total_Power'].mean():.1f} W", border=True)
kpi.metric("Peak Power", f"{df['Total_Power'].max():.1f} W", border=True)
kpi.metric("Model Targets", str(len(bundle.get("targets", []))), border=True)

activation_counts = _compute_activation_counts(str(_DATASET_PATH), appliance_names)

appliance_colors, _, _, _ = chart_theme_colors()
accent_bar = appliance_colors["Fan"]

fig_act = px.bar(
    activation_counts,
    x="Appliance",
    y="Active Samples",
    title="Appliance activation frequency across 5,000 samples",
    color="Appliance",
    color_discrete_map=appliance_colors,
)
style_plotly_fig(fig_act, show_legend=False)
st.plotly_chart(
    fig_act,
    width="stretch",
    alt="Bar chart of appliance activation counts in training dataset",
)

fig_hist = px.histogram(
    df,
    x="Total_Power",
    nbins=40,
    title="Aggregate household power distribution (W)",
    color_discrete_sequence=[accent_bar],
)
style_plotly_fig(fig_hist, show_legend=False)
st.plotly_chart(
    fig_hist,
    width="stretch",
    alt="Histogram of total power distribution in training dataset",
)

_render_dataset_sample(df)

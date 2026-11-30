import plotly.graph_objects as go
import streamlit as st

from backend.nilm_engine import RATINGS

APPLIANCE_ICONS = {
    "Fan": ":material/mode_fan:",
    "Light": ":material/lightbulb:",
    "TV": ":material/tv:",
    "Refrigerator": ":material/kitchen:",
    "Washing Machine": ":material/local_laundry_service:",
    "AC": ":material/ac_unit:",
}

APPLIANCE_SLUGS = {
    name: name.lower().replace(" ", "_") for name in RATINGS
}

APPLIANCE_COLORS_LIGHT = {
    "Fan": "#2B5B4E",
    "Light": "#C4842D",
    "TV": "#4F6D7A",
    "Refrigerator": "#6E8057",
    "Washing Machine": "#8B5E5E",
    "AC": "#5A5873",
}

APPLIANCE_COLORS_DARK = {
    "Fan": "#68B89E",
    "Light": "#D8A24A",
    "TV": "#7FA8BA",
    "Refrigerator": "#9CB882",
    "Washing Machine": "#CC8E89",
    "AC": "#A39EC2",
}


def chart_theme_colors() -> tuple[dict[str, str], str, str, str]:
    is_dark = getattr(st.context.theme, "type", "light") == "dark"
    if is_dark:
        return APPLIANCE_COLORS_DARK, "#ECF2EF", "#ECF2EF", "rgba(236, 242, 239, 0.08)"
    return APPLIANCE_COLORS_LIGHT, "#1C2421", "#1C2421", "rgba(28, 36, 33, 0.08)"


def style_plotly_fig(
    fig: go.Figure,
    *,
    show_legend: bool = True,
    show_x_grid: bool = False,
) -> go.Figure:
    _, _, text_color, grid_color = chart_theme_colors()
    layout_kwargs = {
        "showlegend": show_legend,
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "font_color": text_color,
        "yaxis_gridcolor": grid_color,
    }
    if show_x_grid:
        layout_kwargs["xaxis_gridcolor"] = grid_color
    fig.update_layout(**layout_kwargs)
    return fig

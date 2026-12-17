"""
Streamlit app - PV + battery sizing for a home: Nabeul (TN) vs Munich (DE).

Run locally from the repository root:
    streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import copy
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from config import load_config, repo_path  # noqa: E402
from load_profile import build_load_profile  # noqa: E402
from optimizer import best_configs, evaluate_config, run_grid  # noqa: E402
from pvgis import build_city_profile  # noqa: E402

COLORS = {"pv": "#257de0", "load": "#f47230", "soc": "#00b894", "import": "#6a4ce2", "export": "#9c9c9c"}

st.set_page_config(page_title="PV + battery sizing - Nabeul vs Europe", layout="wide")
BASE_CFG = load_config()


@st.cache_data(show_spinner="Loading PVGIS data ...")
def get_profile(city: str) -> tuple[pd.DataFrame, dict]:
    """Hourly PV profile for 1 kWp (cached CSV, else PVGIS download)."""
    city_cfg = BASE_CFG["cities"][city]
    data_dir = repo_path(BASE_CFG["project"]["data_dir"])
    csv_path, meta_path = data_dir / f"pv_{city}.csv", data_dir / f"pv_{city}_meta.json"
    if csv_path.exists() and meta_path.exists():
        return pd.read_csv(csv_path, index_col=0), json.loads(meta_path.read_text())
    return build_city_profile(city, city_cfg["lat"], city_cfg["lon"], BASE_CFG["pvgis"]["loss_pct"],
                              city_cfg["utc_offset_h"], data_dir)


@st.cache_data(show_spinner="Optimising 441 configurations ...")
def optimise(city: str, cfg_json: str) -> pd.DataFrame:
    cfg = json.loads(cfg_json)
    profile, _ = get_profile(city)
    load = build_load_profile(profile, cfg["cities"][city], cfg["load_profile"]).to_numpy()
    return run_grid(profile, load, cfg["cities"][city], cfg)


def fmt_money(value: float, currency: str, rate: float) -> str:
    if currency == "EUR":
        return f"{value:,.0f} EUR"
    return f"{value:,.0f} {currency} ({value / rate:,.0f} EUR)"


# ----------------------------------------------------------------------------- sidebar
st.sidebar.title("Inputs")
city = st.sidebar.selectbox("City", list(BASE_CFG["cities"]), format_func=lambda c: BASE_CFG["cities"][c]["label"])
cfg = copy.deepcopy(BASE_CFG)
city_cfg = cfg["cities"][city]
cur, rate = city_cfg["currency"], city_cfg["eur_rate"]
tariff, costs = city_cfg["tariff"], city_cfg["costs"]

city_cfg["annual_load_kwh"] = st.sidebar.slider("Annual consumption (kWh)", 1500, 9000,
                                                int(city_cfg["annual_load_kwh"]), 250)
st.sidebar.subheader("Prices")
if tariff["type"] == "flat_feed_in":
    tariff["price_per_kwh"] = st.sidebar.slider(f"Grid price ({cur}/kWh)", 0.10, 0.60, float(tariff["price_per_kwh"]), 0.01)
    tariff["feed_in_per_kwh"] = st.sidebar.slider(f"Feed-in tariff ({cur}/kWh)", 0.0, 0.20, float(tariff["feed_in_per_kwh"]), 0.005)
else:
    factor = st.sidebar.slider("STEG tariff level (x current)", 0.5, 2.5, 1.0, 0.05,
                               help="Multiplies every tier price. STEG tariffs are subsidised (~40 %).")
    tariff["tier_prices_per_kwh"] = [p * factor for p in tariff["tier_prices_per_kwh"]]
    st.sidebar.caption("Net metering: surplus carried to the next bill, never paid.")
costs["pv_per_kwp"] = st.sidebar.slider(f"PV cost ({cur}/kWp)", 0.3 * costs["pv_per_kwp"], 2.0 * costs["pv_per_kwp"],
                                        float(costs["pv_per_kwp"]))
costs["battery_per_kwh"] = st.sidebar.slider(f"Battery cost ({cur}/kWh)", 0.2 * costs["battery_per_kwh"],
                                             2.0 * costs["battery_per_kwh"], float(costs["battery_per_kwh"]))
cfg["economics"]["discount_rate"] = st.sidebar.slider("Real discount rate", 0.0, 0.12,
                                                      float(cfg["economics"]["discount_rate"]), 0.005)
st.sidebar.subheader("System")
pv_kwp = st.sidebar.slider("PV power (kWp)", 0.0, 10.0, 3.0, 0.5)
bat_kwh = st.sidebar.slider("Battery capacity (kWh)", 0.0, 20.0, 5.0, 1.0)

# ----------------------------------------------------------------------------- main
profile, meta = get_profile(city)
load = build_load_profile(profile, city_cfg, cfg["load_profile"]).to_numpy()
row, flows = evaluate_config(profile, load, pv_kwp, bat_kwh, city_cfg, cfg)

st.title("How much solar + storage does a home need?")
st.caption(f"{city_cfg['label']} - PVGIS {meta.get('radiation_db', '')}, representative year "
           f"{meta.get('representative_year', '')}, optimal tilt {meta.get('slope_deg', '')} deg, "
           f"{meta.get('annual_kwh_per_kwp_profile_8760', 0):,.0f} kWh/kWp/yr. Hourly simulation over 8,760 h.")

def eur_help(value: float) -> str | None:
    return None if cur == "EUR" else f"= {value / rate:,.0f} EUR (1 EUR = {rate} {cur})"


payback = row["payback_simple_years"]
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Self-sufficiency", f"{row['self_sufficiency_rate']:.0%}")
c2.metric("Self-consumption", f"{row['self_consumption_rate']:.0%}")
c3.metric(f"NPV 25 yr ({cur})", f"{row['npv']:,.0f}", help=eur_help(row["npv"]))
c4.metric("Payback (years)", "never" if math.isinf(payback) else f"{payback:.1f}")
c5.metric("CO2 avoided (t/yr)", f"{row['co2_avoided_t_per_year']:.2f}")
c6, c7, c8, c9, c10 = st.columns(5)
c6.metric(f"Investment ({cur})", f"{row['capex']:,.0f}", help=eur_help(row["capex"]))
c7.metric(f"Bill year 1 ({cur})", f"{row['bill_year1']:,.0f}",
          delta=f"{row['bill_year1'] - row['bill_reference']:,.0f} vs no PV", delta_color="inverse")
c8.metric(f"LCOE PV ({cur}/kWh)", "-" if math.isnan(row["lcoe_pv"]) else f"{row['lcoe_pv']:.3f}")
c9.metric(f"LCOE self-cons. ({cur}/kWh)", "-" if math.isnan(row["lcoe_self"]) else f"{row['lcoe_self']:.3f}")
c10.metric("Battery cycles (/yr)", f"{row['battery_cycles']:.0f}")
st.caption("Tip: the default system (3 kWp + 5 kWh) is only a starting point - open the Optimisation tab "
           "to find the configuration with the highest NPV.")

hourly = pd.concat([profile[["month", "day", "hour"]], pd.DataFrame(flows, index=profile.index)], axis=1)
tab1, tab2, tab3 = st.tabs(["Typical days", "Monthly energy", "Optimisation"])

with tab1:
    month = st.select_slider("Month", options=list(range(1, 13)), value=7,
                             format_func=lambda m: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug",
                                                    "Sep", "Oct", "Nov", "Dec"][m - 1])
    day = hourly[hourly["month"] == month].groupby("hour")[["pv", "load", "import_", "export", "soc"]].mean()
    fig = go.Figure()
    fig.add_scatter(x=day.index, y=day["pv"], name="PV production", line=dict(color=COLORS["pv"], width=2))
    fig.add_scatter(x=day.index, y=day["load"], name="Consumption", line=dict(color=COLORS["load"], width=2))
    fig.add_scatter(x=day.index, y=day["import_"], name="Grid import", line=dict(color=COLORS["import"], width=2, dash="dot"))
    fig.update_layout(height=340, yaxis_title="kWh per hour", xaxis_title="Hour", hovermode="x unified",
                      margin=dict(t=20, b=40))
    st.plotly_chart(fig, width="stretch")
    if bat_kwh > 0:
        fig_soc = px.line(x=day.index, y=100 * day["soc"] / bat_kwh, labels={"x": "Hour", "y": "SOC (%)"})
        fig_soc.update_traces(line_color=COLORS["soc"])
        fig_soc.update_layout(height=200, yaxis_range=[0, 105], margin=dict(t=10, b=40))
        st.plotly_chart(fig_soc, width="stretch")

with tab2:
    monthly = hourly.groupby("month")[["pv", "load", "import_", "export"]].sum().reset_index()
    fig_m = go.Figure()
    fig_m.add_bar(x=monthly["month"], y=monthly["pv"], name="PV production", marker_color=COLORS["pv"])
    fig_m.add_bar(x=monthly["month"], y=monthly["load"], name="Consumption", marker_color=COLORS["load"])
    fig_m.update_layout(barmode="group", height=360, xaxis_title="Month", yaxis_title="kWh",
                        margin=dict(t=20, b=40))
    st.plotly_chart(fig_m, width="stretch")

with tab3:
    st.write("Grid search: PV 0-10 kWp (step 0.5) x battery 0-20 kWh (step 1). Main criterion: maximum NPV.")
    if st.button("Run the optimisation"):
        grid = optimise(city, json.dumps(cfg))
        best = best_configs(grid)["max_npv"]
        st.success(f"Optimum: {best['pv_kwp']:g} kWp + {best['bat_kwh']:g} kWh - NPV "
                   f"{fmt_money(best['npv'], cur, rate)}, self-sufficiency {best['self_sufficiency_rate']:.0%}")
        table = grid.pivot(index="bat_kwh", columns="pv_kwp", values="npv")
        vmax = float(np.abs(table.values).max())
        fig_h = px.imshow(table, origin="lower", aspect="auto", color_continuous_scale="RdBu",
                          zmin=-vmax, zmax=vmax, labels=dict(x="PV power (kWp)", y="Battery (kWh)", color=f"NPV ({cur})"))
        fig_h.add_scatter(x=[best["pv_kwp"]], y=[best["bat_kwh"]], mode="markers",
                          marker=dict(size=14, color="rgba(0,0,0,0)", line=dict(color="black", width=2)),
                          name="Max NPV", showlegend=False)
        fig_h.update_layout(height=460, margin=dict(t=20, b=40))
        st.plotly_chart(fig_h, width="stretch")
        st.download_button("Download all configurations (CSV)", grid.to_csv(index=False), f"grid_{city}.csv")

st.divider()
st.caption("Assumptions and sources: config.yaml in the GitHub repository. Real prices, 25-year analysis, "
           "battery replaced in year 12, PV degradation 0.5 %/yr. Educational tool - not an investment advice.")

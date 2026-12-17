"""
sensitivity.py - one-at-a-time sensitivity of the NPV (tornado diagram, F9).

The hourly simulation of the chosen configuration is kept; only the economic
inputs change: retail electricity price, PV cost, battery cost, discount rate
and feed-in tariff. Ranges come from config.yaml -> sensitivity.
"""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd

from economics import evaluate


def _scaled_city(city_cfg: dict, parameter: str, rel: float) -> dict:
    """Copy of the city config with one economic input scaled by (1 + rel)."""
    city = copy.deepcopy(city_cfg)
    tariff, costs = city["tariff"], city["costs"]
    if parameter == "electricity_price":
        if tariff["type"] == "flat_feed_in":
            tariff["price_per_kwh"] *= 1 + rel
        else:
            tariff["tier_prices_per_kwh"] = [p * (1 + rel) for p in tariff["tier_prices_per_kwh"]]
    elif parameter == "pv_cost":
        costs["pv_per_kwp"] *= 1 + rel
    elif parameter == "battery_cost":
        costs["battery_per_kwh"] *= 1 + rel
    elif parameter == "feed_in_tariff":
        if tariff["type"] == "flat_feed_in":
            tariff["feed_in_per_kwh"] *= 1 + rel
    return city


def tornado(
    flows: dict[str, np.ndarray],
    months: np.ndarray,
    pv_kwp: float,
    bat_kwh: float,
    city_cfg: dict,
    cfg: dict,
) -> pd.DataFrame:
    """NPV for the low and high value of each parameter, sorted by impact.

    Returns:
        DataFrame with columns parameter, low_label, high_label, npv_low,
        npv_high, npv_base, swing.
    """
    years = cfg["project"]["analysis_years"]
    econ = cfg["economics"]
    base = evaluate(flows, months, pv_kwp, bat_kwh, city_cfg, econ, years)["npv"]
    rows = []
    for parameter, (low, high) in cfg["sensitivity"].items():
        results = []
        for value in (low, high):
            if parameter == "discount_rate_abs":
                econ_mod = {**econ, "discount_rate": value}
                results.append(evaluate(flows, months, pv_kwp, bat_kwh, city_cfg, econ_mod, years)["npv"])
                labels = (f"r = {low:.0%}", f"r = {high:.0%}")
            else:
                city_mod = _scaled_city(city_cfg, parameter, value)
                results.append(evaluate(flows, months, pv_kwp, bat_kwh, city_mod, econ, years)["npv"])
                labels = (f"{low:+.0%}", f"{high:+.0%}")
        rows.append(
            {
                "parameter": parameter,
                "low_label": labels[0],
                "high_label": labels[1],
                "npv_low": results[0],
                "npv_high": results[1],
                "npv_base": base,
                "swing": abs(results[1] - results[0]),
            }
        )
    return pd.DataFrame(rows).sort_values("swing", ascending=True).reset_index(drop=True)

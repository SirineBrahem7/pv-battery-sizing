"""
optimizer.py - grid search over PV power x battery capacity.

Each configuration of the grid (config.yaml -> optimizer) is simulated hour by
hour, then evaluated economically. The optimum maximises the NPV (main
criterion); the minimum LCOE is reported as a second criterion.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from economics import evaluate
from simulation import BatteryParams, annual_summary, simulate


def grid_values(start: float, stop: float, step: float) -> np.ndarray:
    """Inclusive range start..stop with a given step (rounded to avoid float drift)."""
    n_steps = int(round((stop - start) / step))
    return np.round(start + step * np.arange(n_steps + 1), 6)


def evaluate_config(
    profile: pd.DataFrame,
    load_kwh: np.ndarray,
    pv_kwp: float,
    bat_kwh: float,
    city_cfg: dict,
    cfg: dict,
) -> tuple[dict, dict]:
    """Simulate and evaluate one configuration.

    Returns:
        (row of indicators, hourly flows).
    """
    battery = BatteryParams.from_config(cfg["battery"])
    flows = simulate(profile["pv_kwh_per_kwp"].to_numpy(), load_kwh, pv_kwp, bat_kwh, battery)
    tech = annual_summary(flows, bat_kwh, battery)
    econ = evaluate(
        flows,
        profile["month"].to_numpy(),
        pv_kwp,
        bat_kwh,
        city_cfg,
        cfg["economics"],
        cfg["project"]["analysis_years"],
    )
    return {"pv_kwp": pv_kwp, "bat_kwh": bat_kwh, **tech, **econ}, flows


def run_grid(profile: pd.DataFrame, load_kwh: np.ndarray, city_cfg: dict, cfg: dict) -> pd.DataFrame:
    """Evaluate every PV x battery configuration of the grid.

    Returns:
        DataFrame with one row per configuration.
    """
    opt = cfg["optimizer"]
    pv_values = grid_values(opt["pv_kwp_min"], opt["pv_kwp_max"], opt["pv_kwp_step"])
    bat_values = grid_values(opt["bat_kwh_min"], opt["bat_kwh_max"], opt["bat_kwh_step"])
    rows = []
    for pv_kwp in pv_values:
        for bat_kwh in bat_values:
            row, _ = evaluate_config(profile, load_kwh, pv_kwp, bat_kwh, city_cfg, cfg)
            rows.append(row)
    return pd.DataFrame(rows)


def best_configs(results: pd.DataFrame) -> dict[str, pd.Series]:
    """Optimum by NPV (main criterion) and by LCOE of self-consumed energy."""
    with_pv = results[results["pv_kwp"] > 0]
    return {
        "max_npv": results.loc[results["npv"].idxmax()],
        "min_lcoe": with_pv.loc[with_pv["lcoe_self"].idxmin()],
    }

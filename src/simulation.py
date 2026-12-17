"""
simulation.py - hourly energy balance of a home with PV, battery and grid.

Dispatch rule: maximum self-consumption.
    Delta(t) = E_PV(t) - C(t)
    Delta > 0: charge the battery (power and SOC limits), export the rest.
    Delta < 0: discharge the battery (power and SOC limits), import the rest.

Battery (nominal capacity bat_kwh, charge/discharge efficiencies eta_c, eta_d):
    SOC(t+1) = SOC(t) + eta_c * P_ch(t) - P_dch(t) / eta_d
    soc_min_frac * bat_kwh <= SOC <= soc_max_frac * bat_kwh
    P_ch, P_dch <= c_rate * bat_kwh   (energy per 1-hour step)

Conventions: every flow is an energy per hour [kWh], always >= 0.
    pv        = direct + charge_in + export          (PV side)
    load      = direct + discharge_out + import       (load side)
    self-consumed PV = direct + discharge_out
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class BatteryParams:
    """Battery technical parameters (values from config.yaml)."""

    eta_charge: float
    eta_discharge: float
    soc_min_frac: float
    soc_max_frac: float
    c_rate: float
    soc_initial_frac: float

    @classmethod
    def from_config(cls, battery_cfg: dict) -> "BatteryParams":
        return cls(**{field: battery_cfg[field] for field in cls.__dataclass_fields__})


def simulate(
    pv_kwh_per_kwp: np.ndarray,
    load_kwh: np.ndarray,
    pv_kwp: float,
    bat_kwh: float,
    battery: BatteryParams,
) -> dict[str, np.ndarray]:
    """Run the hourly simulation for one PV/battery configuration.

    Args:
        pv_kwh_per_kwp: hourly PV yield for 1 kWp [kWh/kWp], length 8,760.
        load_kwh: hourly consumption [kWh], same length.
        pv_kwp: installed PV power [kWp].
        bat_kwh: nominal battery capacity [kWh] (0 = no battery).
        battery: battery parameters.

    Returns:
        dict of hourly arrays: pv, load, direct, charge_in, discharge_out,
        export, import_, soc (state of charge at the END of each hour).
    """
    pv = pv_kwp * np.asarray(pv_kwh_per_kwp, dtype=float)
    load = np.asarray(load_kwh, dtype=float)
    direct = np.minimum(pv, load)
    surplus = pv - direct    # >= 0
    deficit = load - direct  # >= 0
    n_hours = pv.size

    charge_in = np.zeros(n_hours)
    discharge_out = np.zeros(n_hours)
    soc = np.zeros(n_hours)

    if bat_kwh > 0:
        soc_min = battery.soc_min_frac * bat_kwh
        soc_max = battery.soc_max_frac * bat_kwh
        p_max = battery.c_rate * bat_kwh
        eta_c, eta_d = battery.eta_charge, battery.eta_discharge
        level = battery.soc_initial_frac * bat_kwh
        # plain Python loop over lists: the battery state is sequential
        surplus_l, deficit_l = surplus.tolist(), deficit.tolist()
        ch_l, dch_l, soc_l = [0.0] * n_hours, [0.0] * n_hours, [0.0] * n_hours
        for t in range(n_hours):
            s = surplus_l[t]
            if s > 0:
                # energy taken from PV, limited by power and by free space
                e_in = min(s, p_max, (soc_max - level) / eta_c)
                if e_in > 0:
                    level += eta_c * e_in
                    ch_l[t] = e_in
            else:
                d = deficit_l[t]
                if d > 0:
                    # energy delivered to the load, limited by power and stored energy
                    e_out = min(d, p_max, (level - soc_min) * eta_d)
                    if e_out > 0:
                        level -= e_out / eta_d
                        dch_l[t] = e_out
            soc_l[t] = level
        charge_in = np.array(ch_l)
        discharge_out = np.array(dch_l)
        soc = np.array(soc_l)

    export = surplus - charge_in
    import_ = deficit - discharge_out
    return {
        "pv": pv,
        "load": load,
        "direct": direct,
        "charge_in": charge_in,
        "discharge_out": discharge_out,
        "export": export,
        "import_": import_,
        "soc": soc,
    }


def annual_summary(flows: dict[str, np.ndarray], bat_kwh: float, battery: BatteryParams) -> dict:
    """Annual totals and technical indicators of one simulation.

    Returns a dict with energies [kWh/yr], self-consumption and self-sufficiency
    rates [-], battery cycles [cycles/yr] and the energy-balance residual [kWh].
    """
    totals = {k: float(v.sum()) for k, v in flows.items() if k != "soc"}
    soc_start = battery.soc_initial_frac * bat_kwh
    soc_end = float(flows["soc"][-1]) if bat_kwh > 0 else 0.0
    stored_change = soc_end - soc_start
    battery_losses = totals["charge_in"] - totals["discharge_out"] - stored_change
    self_consumed = totals["direct"] + totals["discharge_out"]
    usable_kwh = (battery.soc_max_frac - battery.soc_min_frac) * bat_kwh

    pv_total, load_total = totals["pv"], totals["load"]
    # PV = self-consumed + export + battery losses + energy left in the battery
    balance_residual = pv_total - (self_consumed + totals["export"] + battery_losses + stored_change)
    load_residual = load_total - (self_consumed + totals["import_"])

    return {
        "pv_kwh": pv_total,
        "load_kwh": load_total,
        "self_consumed_kwh": self_consumed,
        "export_kwh": totals["export"],
        "import_kwh": totals["import_"],
        "battery_losses_kwh": battery_losses,
        "battery_discharge_kwh": totals["discharge_out"],
        "self_consumption_rate": self_consumed / pv_total if pv_total > 0 else 0.0,
        "self_sufficiency_rate": self_consumed / load_total if load_total > 0 else 0.0,
        "battery_cycles": totals["discharge_out"] / usable_kwh if usable_kwh > 0 else 0.0,
        "balance_residual_kwh": balance_residual,
        "load_residual_kwh": load_residual,
    }


def flows_to_frame(flows: dict[str, np.ndarray], profile: pd.DataFrame) -> pd.DataFrame:
    """Hourly flows as a DataFrame with the calendar columns of the PV profile."""
    frame = pd.DataFrame(flows, index=profile.index)
    return pd.concat([profile[["month", "day", "hour"]], frame], axis=1)

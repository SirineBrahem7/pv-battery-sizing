"""
load_profile.py - synthetic hourly electricity demand of a single-family home (8,760 h).

Model (all parameters in config.yaml):
    C(t) = base(t) + cooling(t)

* base(t): a typical daily shape (night base load, morning and evening peaks)
  modulated by a seasonal lighting factor (more lighting in winter).
* cooling(t): air-conditioning load, proportional to the cooling degree-hours
  (T_out - setpoint)+ during the hours when the home is occupied. The outdoor
  temperature T_out comes from the PVGIS series (column temp_air_c), so the AC
  load is physically consistent with the solar data of the same year.

Both parts are scaled so that the annual total equals the chosen consumption.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

HOURS_PER_DAY = 24
DAYS_PER_YEAR = 365
WINTER_SOLSTICE_DAY = 355  # day-of-year (0-based) used as phase of the seasonal cosine


def base_profile(hourly_shape: list[float], seasonal_amplitude: float) -> np.ndarray:
    """Base (non-cooling) demand shape over 8,760 h, normalised to sum to 1.

    Args:
        hourly_shape: 24 relative weights for a typical day.
        seasonal_amplitude: relative amplitude of the winter/summer lighting effect.
    """
    shape = np.asarray(hourly_shape, dtype=float)
    if shape.size != HOURS_PER_DAY:
        raise ValueError("hourly_shape must contain 24 values")
    day_index = np.arange(DAYS_PER_YEAR)
    # +amplitude at the winter solstice, -amplitude six months later
    seasonal = 1 + seasonal_amplitude * np.cos(
        2 * np.pi * (day_index - WINTER_SOLSTICE_DAY) / DAYS_PER_YEAR
    )
    profile = np.outer(seasonal, shape).ravel()
    return profile / profile.sum()


def cooling_profile(
    temp_air_c: np.ndarray, hours: np.ndarray, setpoint_c: float, active_hours: list[int]
) -> np.ndarray:
    """Cooling demand shape over 8,760 h from cooling degree-hours, sum = 1 (or 0).

    Args:
        temp_air_c: hourly outdoor temperature [degC].
        hours: hour of day (0-23) for each of the 8,760 values.
        setpoint_c: outdoor temperature above which AC runs.
        active_hours: [first, last] hour of the day when AC may run.
    """
    degree_hours = np.clip(np.asarray(temp_air_c) - setpoint_c, 0, None)
    first, last = active_hours
    occupied = (hours >= first) & (hours <= last)
    shape = degree_hours * occupied
    total = shape.sum()
    return shape / total if total > 0 else shape


def build_load_profile(pv_profile: pd.DataFrame, city_cfg: dict, load_cfg: dict) -> pd.Series:
    """Hourly household consumption [kWh] for one city, aligned with the PV profile.

    Args:
        pv_profile: 8,760-row DataFrame from pvgis.build_city_profile (needs
            columns hour and temp_air_c).
        city_cfg: config["cities"][city].
        load_cfg: config["load_profile"].

    Returns:
        Series load_kwh indexed by hour_of_year, summing to annual_load_kwh.
    """
    annual_kwh = city_cfg["annual_load_kwh"]
    cooling_cfg = city_cfg["cooling"]
    cooling_share = cooling_cfg["share_of_annual"]

    base = base_profile(load_cfg["hourly_shape"], load_cfg["seasonal_lighting_amplitude"])
    cooling = cooling_profile(
        pv_profile["temp_air_c"].to_numpy(),
        pv_profile["hour"].to_numpy(),
        cooling_cfg["setpoint_c"],
        cooling_cfg["active_hours"],
    )
    if cooling.sum() == 0:
        cooling_share = 0.0  # no hot hours: everything goes to the base load

    load = annual_kwh * ((1 - cooling_share) * base + cooling_share * cooling)
    return pd.Series(load, index=pv_profile.index, name="load_kwh")

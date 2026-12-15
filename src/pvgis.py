"""
pvgis.py - Download, cache and prepare hourly PV production from the PVGIS API.

Output of this module: one representative year (8,760 hourly values) of PV
energy produced per kWp installed [kWh/kWp], in local standard time, for a
south-facing fixed system at the optimal tilt angle.

Data source: European Commission, Joint Research Centre (JRC), PVGIS 5.3,
non-interactive API, tools `seriescalc` (hourly series) and `PVcalc`
(long-term average, used here as an independent check).
https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis/using-pvgis-5/api-non-interactive-service_en
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

# --- API constants (not physical assumptions; physical inputs come from config.yaml)
PVGIS_API_URL = "https://re.jrc.ec.europa.eu/api/v5_3"
REQUEST_TIMEOUT_S = 120
MAX_RETRIES = 4  # PVGIS allows 30 calls/s per IP; HTTP 429 when exceeded

# --- Unit and calendar constants
W_PER_KW = 1000.0
HOURS_PER_YEAR = 8760
REFERENCE_NON_LEAP_YEAR = 2025  # only used to label month/day/hour of the 8,760 h


def _get_json(tool: str, params: dict) -> dict:
    """Call a PVGIS tool and return the parsed JSON, with retry on 429/5xx.

    Args:
        tool: PVGIS tool name ("seriescalc", "PVcalc", ...).
        params: query parameters.

    Returns:
        Parsed JSON response.
    """
    url = f"{PVGIS_API_URL}/{tool}"
    for attempt in range(MAX_RETRIES):
        response = requests.get(url, params=params, timeout=REQUEST_TIMEOUT_S)
        if response.status_code == 200:
            return response.json()
        if response.status_code in (429, 500, 502, 503, 504):
            time.sleep(2 ** attempt)  # exponential back-off: 1, 2, 4, 8 s
            continue
        raise RuntimeError(
            f"PVGIS {tool} failed (HTTP {response.status_code}): {response.text[:300]}"
        )
    raise RuntimeError(f"PVGIS {tool}: no valid answer after {MAX_RETRIES} attempts")


def fetch_hourly_series(
    lat: float,
    lon: float,
    loss_pct: float,
    cache_path: Path,
    raddatabase: str | None = None,
    force_download: bool = False,
) -> dict:
    """Download the full hourly PV series for 1 kWp (all years of the database).

    The system is fixed, free-standing, crystalline silicon, facing south
    (aspect = 0 in PVGIS convention) with the tilt optimised by PVGIS.
    The raw JSON is cached so the API is called only once per city.

    Args:
        lat: latitude [deg], north positive.
        lon: longitude [deg], east positive.
        loss_pct: total system losses [%] (cables, inverter, soiling...).
        cache_path: where to store the raw JSON.
        raddatabase: radiation database (None = PVGIS default for the site).
        force_download: ignore the cache and call the API again.

    Returns:
        Raw PVGIS JSON (dict with keys "inputs", "outputs", "meta").
    """
    cache_path = Path(cache_path)
    if cache_path.exists() and not force_download:
        return json.loads(cache_path.read_text())

    params = {
        "lat": lat,
        "lon": lon,
        "pvcalculation": 1,
        "peakpower": 1,          # 1 kWp -> output is directly per kWp
        "loss": loss_pct,
        "mountingplace": "free",
        "optimalinclination": 1,  # PVGIS optimises the tilt
        "aspect": 0,              # 0 = due south in PVGIS
        "usehorizon": 1,          # include terrain horizon shading
        "outputformat": "json",
    }
    if raddatabase:
        params["raddatabase"] = raddatabase

    raw = _get_json("seriescalc", params)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(raw))
    return raw


def parse_hourly(raw: dict) -> pd.DataFrame:
    """Convert raw PVGIS hourly records into a tidy DataFrame (UTC).

    PVGIS gives P = mean PV power [W] during the hour for the requested
    peak power. With peakpower = 1 kW, P / 1000 is the energy produced in
    that hour in kWh per kWp. Timestamps are UTC; SARAH data carry a
    minute offset (e.g. 00:10), so they are floored to the full hour.

    Returns:
        DataFrame indexed by UTC timestamp with columns
        pv_kwh_per_kwp and temp_air_c.
    """
    records = pd.DataFrame(raw["outputs"]["hourly"])
    time_utc = pd.to_datetime(records["time"], format="%Y%m%d:%H%M", utc=True).dt.floor("h")
    return pd.DataFrame(
        {
            "pv_kwh_per_kwp": records["P"].to_numpy() / W_PER_KW,
            "temp_air_c": records["T2m"].to_numpy(),
        },
        index=pd.DatetimeIndex(time_utc, name="time_utc"),
    )


def annual_totals(hourly: pd.DataFrame) -> pd.Series:
    """Annual PV yield [kWh/kWp] for every complete year of the series."""
    counts = hourly.groupby(hourly.index.year).size()
    totals = hourly["pv_kwh_per_kwp"].groupby(hourly.index.year).sum()
    complete_years = counts[counts >= HOURS_PER_YEAR].index
    return totals.loc[complete_years].rename("annual_kwh_per_kwp")


def select_representative_year(totals: pd.Series) -> int:
    """Pick the year whose annual yield is closest to the multi-year mean.

    A real year is kept (instead of an hour-by-hour average of all years)
    because averaging smooths out cloudy and sunny days, which would
    distort the battery charge/discharge cycles.
    """
    return int((totals - totals.mean()).abs().idxmin())


def to_local_8760(hourly: pd.DataFrame, year: int, utc_offset_h: int) -> pd.DataFrame:
    """Extract one year, drop 29 February, shift from UTC to local standard time.

    Local *standard* time (no daylight saving) is used so every day has
    exactly 24 h. The shift is done with a circular roll: the last
    `utc_offset_h` hours of 31 Dec (night, zero PV) wrap to 1 Jan 00:00.

    Returns:
        DataFrame with 8,760 rows indexed by hour_of_year (0..8759) and
        columns month, day, hour, pv_kwh_per_kwp, temp_air_c.
    """
    one_year = hourly[hourly.index.year == year]
    one_year = one_year[~((one_year.index.month == 2) & (one_year.index.day == 29))]
    if len(one_year) != HOURS_PER_YEAR:
        raise ValueError(f"Year {year} has {len(one_year)} hours, expected {HOURS_PER_YEAR}")

    local_labels = pd.date_range(
        f"{REFERENCE_NON_LEAP_YEAR}-01-01", periods=HOURS_PER_YEAR, freq="h"
    )
    return pd.DataFrame(
        {
            "month": local_labels.month,
            "day": local_labels.day,
            "hour": local_labels.hour,
            "pv_kwh_per_kwp": np.roll(one_year["pv_kwh_per_kwp"].to_numpy(), utc_offset_h),
            "temp_air_c": np.roll(one_year["temp_air_c"].to_numpy(), utc_offset_h),
        },
        index=pd.RangeIndex(HOURS_PER_YEAR, name="hour_of_year"),
    )


def _mounting_info(raw: dict) -> dict:
    """Read optimal tilt, azimuth and radiation database from the PVGIS inputs."""
    inputs = raw.get("inputs", {})
    fixed = inputs.get("mounting_system", {}).get("fixed", {})
    return {
        "slope_deg": fixed.get("slope", {}).get("value"),
        "azimuth_deg": fixed.get("azimuth", {}).get("value"),
        "radiation_db": inputs.get("meteo_data", {}).get("radiation_db"),
    }


def build_city_profile(
    city: str,
    lat: float,
    lon: float,
    loss_pct: float,
    utc_offset_h: int,
    data_dir: str | Path = "data",
    raddatabase: str | None = None,
    force_download: bool = False,
) -> tuple[pd.DataFrame, dict]:
    """Full pipeline for one city: download -> parse -> representative year -> CSV.

    Args:
        city: short name used in file names (e.g. "nabeul").
        lat, lon: coordinates [deg].
        loss_pct: PV system losses [%].
        utc_offset_h: local standard time offset from UTC [h].
        data_dir: folder for cached JSON, CSV and metadata.
        raddatabase: optional PVGIS radiation database.
        force_download: re-download even if cached.

    Returns:
        (profile_8760, meta) where meta holds the chosen year, tilt,
        azimuth, database and annual yields.
    """
    data_dir = Path(data_dir)
    raw = fetch_hourly_series(
        lat, lon, loss_pct, data_dir / f"pvgis_raw_{city}.json", raddatabase, force_download
    )
    hourly = parse_hourly(raw)
    totals = annual_totals(hourly)
    year = select_representative_year(totals)
    profile = to_local_8760(hourly, year, utc_offset_h)

    meta = {
        "city": city,
        "lat": lat,
        "lon": lon,
        "loss_pct": loss_pct,
        "utc_offset_h": utc_offset_h,
        **_mounting_info(raw),
        "years_available": [int(y) for y in totals.index],
        "representative_year": year,
        "annual_kwh_per_kwp_selected_year": round(float(totals.loc[year]), 2),
        "annual_kwh_per_kwp_mean_all_years": round(float(totals.mean()), 2),
        "annual_kwh_per_kwp_profile_8760": round(float(profile["pv_kwh_per_kwp"].sum()), 2),
    }
    profile.to_csv(data_dir / f"pv_{city}.csv")
    (data_dir / f"pv_{city}_meta.json").write_text(json.dumps(meta, indent=2))
    return profile, meta


def check_against_pvcalc(meta: dict) -> dict:
    """Independent check: compare our multi-year mean with PVGIS PVcalc E_y.

    PVcalc returns the long-term average annual yield E_y [kWh/kWp] for the
    same system. Both should agree within ~1 %.
    """
    params = {
        "lat": meta["lat"],
        "lon": meta["lon"],
        "peakpower": 1,
        "loss": meta["loss_pct"],
        "mountingplace": "free",
        "angle": meta["slope_deg"],
        "aspect": 0,
        "usehorizon": 1,
        "outputformat": "json",
    }
    reference = _get_json("PVcalc", params)
    e_y = float(reference["outputs"]["totals"]["fixed"]["E_y"])
    ours = meta["annual_kwh_per_kwp_mean_all_years"]
    return {
        "pvcalc_E_y_kwh_per_kwp": round(e_y, 2),
        "seriescalc_mean_kwh_per_kwp": ours,
        "relative_gap_pct": round(100 * (ours - e_y) / e_y, 3),
    }


if __name__ == "__main__":
    # Quick manual run; real values will come from config.yaml.
    profile_df, meta_info = build_city_profile(
        "nabeul", lat=36.45, lon=10.73, loss_pct=14, utc_offset_h=1
    )
    print(json.dumps(meta_info, indent=2))
    print(check_against_pvcalc(meta_info))

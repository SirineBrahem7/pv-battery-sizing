"""
Validation tests (cahier des charges - validation criteria).

Run from the repository root:  pytest -q
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from config import load_config  # noqa: E402
from economics import annual_bill, evaluate, reference_bill, steg_annual_bill, steg_cycle_bill  # noqa: E402
from load_profile import build_load_profile  # noqa: E402
from simulation import BatteryParams, annual_summary, simulate  # noqa: E402

CFG = load_config(ROOT / "config.yaml")
BATTERY = BatteryParams.from_config(CFG["battery"])
CITY = "nabeul"
PV_CSV = ROOT / "data" / f"pv_{CITY}.csv"


@pytest.fixture(scope="module")
def inputs():
    if not PV_CSV.exists():
        pytest.skip("PVGIS data for Nabeul not downloaded yet")
    profile = pd.read_csv(PV_CSV, index_col=0)
    load = build_load_profile(profile, CFG["cities"][CITY], CFG["load_profile"]).to_numpy()
    return profile, load


# --------------------------------------------------------------------------- inputs
def test_profiles_have_8760_hours(inputs):
    profile, load = inputs
    assert len(profile) == 8760 and len(load) == 8760


def test_load_profile_matches_annual_consumption(inputs):
    _, load = inputs
    assert load.sum() == pytest.approx(CFG["cities"][CITY]["annual_load_kwh"], rel=1e-9)
    assert (load >= 0).all()


def test_pv_production_matches_pvgis_total(inputs):
    """Simulated annual production of 1 kWp equals the PVGIS total within 1 %."""
    profile, load = inputs
    meta = json.loads((ROOT / "data" / f"pv_{CITY}_meta.json").read_text())
    flows = simulate(profile["pv_kwh_per_kwp"], load, 1.0, 0.0, BATTERY)
    assert flows["pv"].sum() == pytest.approx(meta["annual_kwh_per_kwp_mean_all_years"], rel=0.01)


# --------------------------------------------------------------------------- physics
@pytest.mark.parametrize("pv_kwp,bat_kwh", [(0, 0), (3, 0), (3, 5), (6, 12), (10, 20), (1, 20)])
def test_energy_balance_closes(inputs, pv_kwp, bat_kwh):
    """PV = self-consumed + export + battery losses + stored change (error < 0.1 %)."""
    profile, load = inputs
    flows = simulate(profile["pv_kwh_per_kwp"], load, pv_kwp, bat_kwh, BATTERY)
    s = annual_summary(flows, bat_kwh, BATTERY)
    scale = max(s["pv_kwh"], 1.0)
    assert abs(s["balance_residual_kwh"]) / scale < 1e-3
    assert abs(s["load_residual_kwh"]) / s["load_kwh"] < 1e-3
    for key in ("direct", "charge_in", "discharge_out", "export", "import_"):
        assert (flows[key] >= -1e-12).all(), key


@pytest.mark.parametrize("bat_kwh", [1, 5, 20])
def test_soc_stays_within_bounds(inputs, bat_kwh):
    profile, load = inputs
    flows = simulate(profile["pv_kwh_per_kwp"], load, 5, bat_kwh, BATTERY)
    soc = flows["soc"]
    assert soc.min() >= BATTERY.soc_min_frac * bat_kwh - 1e-9
    assert soc.max() <= BATTERY.soc_max_frac * bat_kwh + 1e-9


@pytest.mark.parametrize("bat_kwh", [2, 10])
def test_battery_power_limited_by_c_rate(inputs, bat_kwh):
    profile, load = inputs
    flows = simulate(profile["pv_kwh_per_kwp"], load, 8, bat_kwh, BATTERY)
    p_max = BATTERY.c_rate * bat_kwh
    assert flows["charge_in"].max() <= p_max + 1e-9
    assert flows["discharge_out"].max() <= p_max + 1e-9


def test_battery_round_trip_losses_are_physical(inputs):
    profile, load = inputs
    flows = simulate(profile["pv_kwh_per_kwp"], load, 5, 10, BATTERY)
    s = annual_summary(flows, 10, BATTERY)
    round_trip = BATTERY.eta_charge * BATTERY.eta_discharge
    assert s["battery_losses_kwh"] == pytest.approx(s["battery_discharge_kwh"] * (1 / round_trip - 1), rel=0.02)


# --------------------------------------------------------------------------- economics
def test_no_pv_no_battery_gives_reference_bill(inputs):
    """Without PV nor battery the tool finds exactly the reference grid bill."""
    profile, load = inputs
    for city, city_cfg in CFG["cities"].items():
        flows = simulate(profile["pv_kwh_per_kwp"], load, 0, 0, BATTERY)
        econ = evaluate(flows, profile["month"].to_numpy(), 0, 0, city_cfg, CFG["economics"], 25)
        assert econ["bill_year1"] == pytest.approx(econ["bill_reference"], abs=1e-9), city
        assert econ["npv"] == pytest.approx(0.0, abs=1e-9)
        assert econ["capex"] == 0


def test_steg_tier_applies_to_all_kwh():
    tariff = CFG["cities"]["nabeul"]["tariff"]
    vat_low, levy = tariff["vat_low"], tariff["levies_per_kwh"]
    # 250 kWh/month average over a 2-month cycle -> tier 201-300 for ALL kWh
    expected = 500 * (tariff["tier_prices_per_kwh"][1] * (1 + vat_low) + levy)
    assert steg_cycle_bill(500, 2, tariff) == pytest.approx(expected)
    # 350 kWh/month -> tier 301-500 and high VAT
    expected_high = 700 * (tariff["tier_prices_per_kwh"][2] * (1 + tariff["vat_high"]) + levy)
    assert steg_cycle_bill(700, 2, tariff) == pytest.approx(expected_high)


def test_steg_net_metering_carries_surplus_and_never_pays():
    tariff = CFG["cities"]["nabeul"]["tariff"]
    imports = np.full(12, 300.0)
    exports = np.zeros(12)
    exports[5:7] = 900.0  # big surplus in June-July
    bill, _ = steg_annual_bill(imports, exports, tariff)
    no_pv, _ = steg_annual_bill(imports, np.zeros(12), tariff)
    assert 0 < bill < no_pv
    # a huge surplus can bring the bill to zero but never below
    bill_zero, credit = steg_annual_bill(imports, np.full(12, 1000.0), tariff)
    assert bill_zero == 0 and credit > 0


def test_flat_tariff_bill_and_feed_in():
    tariff = CFG["cities"]["munich"]["tariff"]
    imports, exports = np.full(12, 100.0), np.full(12, 50.0)
    expected = 1200 * tariff["price_per_kwh"] - 600 * tariff["feed_in_per_kwh"]
    assert annual_bill(imports, exports, tariff) == pytest.approx(expected)
    assert reference_bill(imports, tariff) == pytest.approx(1200 * tariff["price_per_kwh"])

"""
economics.py - electricity bills, cash flows, LCOE, NPV, payback and CO2.

Two tariff models (config.yaml -> cities.<city>.tariff.type):

* flat_feed_in (Germany): every imported kWh is paid at one retail price and
  every exported kWh earns a feed-in tariff.
* steg_net_metering (Tunisia, STEG low voltage): the bill is computed per
  billing cycle on the NET consumption (import - export - credit carried
  over). The price of the tier reached by the monthly average applies to all
  kWh of the cycle, plus VAT and per-kWh levies. A net surplus is carried to
  the next cycle and is never paid (Prosol Elec contract).

Year-n energy flows: PV output degrades by d per year, so the self-consumed
and exported energies of year n are those of year 1 times (1 - d)^(n-1)
(first-order approximation, valid because d is small); imports grow
accordingly. All money values are in the city's currency at constant real
prices; the discount rate is real.

    LCOE = [I0 + sum_n (O&M_n + R_n)/(1+r)^n] / sum_n E_self,n/(1+r)^n
    NPV  = -I0 + sum_n (Savings_n - O&M_n - R_n)/(1+r)^n
"""
from __future__ import annotations

import math

import numpy as np

MONTHS_PER_YEAR = 12
STEADY_STATE_ITERATIONS = 5  # passes to stabilise the year-end credit carried over


# ----------------------------------------------------------------------------- tariffs
def monthly_sums(hourly: np.ndarray, months: np.ndarray) -> np.ndarray:
    """Sum an hourly array by calendar month (returns 12 values)."""
    return np.bincount(months - 1, weights=hourly, minlength=MONTHS_PER_YEAR)


def steg_cycle_bill(billed_kwh: float, n_months: int, tariff: dict) -> float:
    """STEG bill of one billing cycle for a billed (net) energy, excl. fixed charges."""
    if billed_kwh <= 0:
        return 0.0
    monthly_avg = billed_kwh / n_months
    tier = int(np.searchsorted(tariff["tier_limits_kwh_per_month"], monthly_avg, side="left"))
    price = tariff["tier_prices_per_kwh"][tier]
    vat = tariff["vat_low"] if monthly_avg <= tariff["vat_threshold_kwh_per_month"] else tariff["vat_high"]
    return billed_kwh * (price * (1 + vat) + tariff["levies_per_kwh"])


def steg_annual_bill(import_m: np.ndarray, export_m: np.ndarray, tariff: dict) -> tuple[float, float]:
    """Steady-state annual STEG bill under net metering.

    Args:
        import_m, export_m: monthly grid import and export [kWh] (12 values).
        tariff: config tariff block.

    Returns:
        (annual bill, credit left at year end [kWh] - surplus never paid).
    """
    n = tariff["billing_period_months"]
    cycles_import = import_m.reshape(-1, n).sum(axis=1)
    cycles_export = export_m.reshape(-1, n).sum(axis=1)
    credit = 0.0
    for _ in range(STEADY_STATE_ITERATIONS):  # year-end credit feeds the next year
        start_credit, bill = credit, 0.0
        for imp, exp in zip(cycles_import, cycles_export):
            net = imp - exp - credit
            if net > 0:
                bill += steg_cycle_bill(net, n, tariff)
                credit = 0.0
            else:
                credit = -net
        if math.isclose(credit, start_credit, abs_tol=1e-9):
            break
    return bill, credit


def annual_bill(import_m: np.ndarray, export_m: np.ndarray, tariff: dict) -> float:
    """Net annual electricity cost (bill minus export revenue) for one tariff."""
    if tariff["type"] == "flat_feed_in":
        return import_m.sum() * tariff["price_per_kwh"] - export_m.sum() * tariff["feed_in_per_kwh"]
    if tariff["type"] == "steg_net_metering":
        return steg_annual_bill(import_m, export_m, tariff)[0]
    raise ValueError(f"Unknown tariff type: {tariff['type']}")


def reference_bill(load_m: np.ndarray, tariff: dict) -> float:
    """Annual bill of the same home without PV nor battery."""
    return annual_bill(load_m, np.zeros_like(load_m), tariff)


# ----------------------------------------------------------------------------- economics
def evaluate(
    flows: dict[str, np.ndarray],
    months: np.ndarray,
    pv_kwp: float,
    bat_kwh: float,
    city_cfg: dict,
    econ_cfg: dict,
    years: int,
) -> dict:
    """Economic and environmental indicators of one configuration.

    Args:
        flows: hourly flows from simulation.simulate.
        months: month number (1-12) of each hour.
        pv_kwp, bat_kwh: configuration.
        city_cfg: config["cities"][city] (tariff, costs, emission factor).
        econ_cfg: config["economics"].
        years: analysis period N.
    """
    tariff, costs = city_cfg["tariff"], city_cfg["costs"]
    r = econ_cfg["discount_rate"]
    d = econ_cfg["pv_degradation_per_year"]
    esc = econ_cfg["electricity_price_escalation"]

    load_m = monthly_sums(flows["load"], months)
    self_m = monthly_sums(flows["direct"] + flows["discharge_out"], months)
    export_m = monthly_sums(flows["export"], months)
    pv_year1 = float(flows["pv"].sum())

    capex_pv = pv_kwp * costs["pv_per_kwp"]
    capex_bat = bat_kwh * costs["battery_per_kwh"]
    capex = capex_pv + capex_bat
    om = econ_cfg["om_frac_of_capex"] * capex
    bill_ref = reference_bill(load_m, tariff)

    npv, disc_costs, disc_self, disc_pv = -capex, 0.0, 0.0, 0.0
    savings_year1 = 0.0
    cumulative, discounted_payback = -capex, math.inf
    for n in range(1, years + 1):
        f = (1 - d) ** (n - 1)
        price_factor = (1 + esc) ** (n - 1)
        self_n, export_n = self_m * f, export_m * f
        bill_n = annual_bill(load_m - self_n, export_n, tariff)
        savings = (bill_ref - bill_n) * price_factor
        replacement = (
            capex_bat * econ_cfg["battery_replacement_cost_frac"]
            if bat_kwh > 0 and n == econ_cfg["battery_replacement_year"]
            else 0.0
        )
        disc = (1 + r) ** n
        cash = savings - om - replacement
        npv += cash / disc
        disc_costs += (om + replacement) / disc
        disc_self += self_n.sum() / disc
        disc_pv += pv_year1 * f / disc
        if n == 1:
            savings_year1 = savings
        previous = cumulative
        cumulative += cash / disc
        if previous < 0 <= cumulative and math.isinf(discounted_payback):
            discounted_payback = n - 1 + (-previous) / (cumulative - previous)

    net_year1 = savings_year1 - om
    self_consumed = float(self_m.sum())
    export = float(export_m.sum())
    co2_t = (self_consumed + export) * city_cfg["emission_factor_kg_per_kwh"] / 1000

    return {
        "capex": capex,
        "capex_pv": capex_pv,
        "capex_bat": capex_bat,
        "om_per_year": om,
        "bill_reference": bill_ref,
        "bill_year1": bill_ref - savings_year1,
        "savings_year1": savings_year1,
        "npv": npv,
        "lcoe_self": (capex + disc_costs) / disc_self if disc_self > 0 else math.nan,
        "lcoe_pv": (capex + disc_costs) / disc_pv if disc_pv > 0 else math.nan,
        "payback_simple_years": capex / net_year1 if net_year1 > 0 and capex > 0 else math.inf,
        "payback_discounted_years": discounted_payback if capex > 0 else math.inf,
        "co2_avoided_t_per_year": co2_t,
    }

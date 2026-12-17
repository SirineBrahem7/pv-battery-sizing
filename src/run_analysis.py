"""
run_analysis.py - full study: Nabeul vs a European city.

For every city in config.yaml:
    1. hourly PV for 1 kWp from PVGIS (downloaded once, then cached in data/)
    2. hourly household load
    3. grid search PV x battery -> optimum by NPV
    4. sensitivity (tornado) around the optimum
Then it writes results/ (CSV + JSON), docs/figures/ (PNG) and refreshes the
results table in README.md.

Usage (from the repository root):
    python src/run_analysis.py
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import TwoSlopeNorm  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import load_config, repo_path  # noqa: E402
from load_profile import build_load_profile  # noqa: E402
from optimizer import best_configs, evaluate_config, run_grid  # noqa: E402
from pvgis import build_city_profile, check_against_pvcalc  # noqa: E402
from sensitivity import tornado  # noqa: E402

# Validated categorical palette (dataviz reference palette, light mode)
CITY_COLORS = ["#257de0", "#f47230"]
SERIES = {"pv": "#257de0", "load": "#f47230", "soc": "#00b894"}
TEXT, GRID = "#191919", "#e6e6e6"
README_START, README_END = "<!-- RESULTS_START -->", "<!-- RESULTS_END -->"

plt.rcParams.update(
    {
        "font.size": 10,
        "axes.edgecolor": "#999999",
        "axes.labelcolor": TEXT,
        "axes.grid": True,
        "grid.color": GRID,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "lines.linewidth": 2,
        "figure.dpi": 150,
    }
)


# ----------------------------------------------------------------------------- data
def load_city_inputs(city: str, cfg: dict) -> tuple[pd.DataFrame, np.ndarray, dict]:
    """PV profile (cached or downloaded), load profile and PVGIS metadata for one city."""
    city_cfg = cfg["cities"][city]
    data_dir = repo_path(cfg["project"]["data_dir"])
    csv_path, meta_path = data_dir / f"pv_{city}.csv", data_dir / f"pv_{city}_meta.json"
    if csv_path.exists() and meta_path.exists():
        profile = pd.read_csv(csv_path, index_col=0)
        meta = json.loads(meta_path.read_text())
    else:
        print(f"  downloading PVGIS data for {city} ...")
        profile, meta = build_city_profile(
            city, city_cfg["lat"], city_cfg["lon"], cfg["pvgis"]["loss_pct"],
            city_cfg["utc_offset_h"], data_dir,
        )
        try:
            meta["pvcalc_check"] = check_against_pvcalc(meta)
            meta_path.write_text(json.dumps(meta, indent=2))
        except Exception as exc:  # the check is informative, not blocking
            print(f"  PVcalc check skipped: {exc}")
    load = build_load_profile(profile, city_cfg, cfg["load_profile"]).to_numpy()
    return profile, load, meta


# ----------------------------------------------------------------------------- figures
def fig_daily_profiles(city_runs: dict, cfg: dict, path: Path) -> None:
    """Average July and January day: PV and load (top), battery SOC (bottom), reference system."""
    ref = cfg["project"]["reference_config"]
    n = len(city_runs)
    fig, axes = plt.subplots(2 * n, 2, figsize=(10, 4.6 * n), sharex=True, squeeze=False,
                             gridspec_kw={"height_ratios": [3, 1.2] * n})
    for i, (city, run) in enumerate(city_runs.items()):
        frame = run["ref_hourly"]
        for j, (month, name) in enumerate([(7, "July"), (1, "January")]):
            ax, ax_soc = axes[2 * i, j], axes[2 * i + 1, j]
            day = frame[frame["month"] == month].groupby("hour")[["pv", "load", "soc"]].mean()
            ax.plot(day.index, day["pv"], color=SERIES["pv"], label="PV production")
            ax.plot(day.index, day["load"], color=SERIES["load"], label="Consumption")
            ax.set_title(f"{cfg['cities'][city]['label']} - average {name} day", color=TEXT, fontsize=10, loc="left")
            ax.set_ylim(bottom=0)
            ax_soc.plot(day.index, 100 * day["soc"] / ref["bat_kwh"], color=SERIES["soc"], label="Battery SOC")
            ax_soc.set_ylim(0, 105)
            if j == 0:
                ax.set_ylabel("kWh per hour")
                ax_soc.set_ylabel("SOC (%)")
            ax.set_axisbelow(True)
            ax_soc.set_axisbelow(True)
    for ax in axes[-1]:
        ax.set_xticks(range(0, 24, 3))
        ax.set_xlabel("Hour (local standard time)")
    axes[0, 0].legend(frameon=False, fontsize=8, loc="upper left")
    axes[1, 0].legend(frameon=False, fontsize=8, loc="upper left")
    fig.suptitle(f"Reference system {ref['pv_kwp']:g} kWp + {ref['bat_kwh']:g} kWh", x=0.01, ha="left", color=TEXT)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_monthly(city_runs: dict, cfg: dict, path: Path) -> None:
    """Monthly PV production of the optimum vs monthly consumption."""
    fig, axes = plt.subplots(1, len(city_runs), figsize=(5 * len(city_runs), 3.4), sharey=True, squeeze=False)
    months = np.arange(1, 13)
    for i, (city, run) in enumerate(city_runs.items()):
        ax = axes[0, i]
        frame = run["opt_hourly"]
        monthly = frame.groupby("month")[["pv", "load"]].sum()
        width = 0.38
        ax.bar(months - width / 2 - 0.01, monthly["pv"], width, color=SERIES["pv"], label="PV production")
        ax.bar(months + width / 2 + 0.01, monthly["load"], width, color=SERIES["load"], label="Consumption")
        best = run["best"]
        ax.set_title(f"{cfg['cities'][city]['label']} - optimum {best['pv_kwp']:g} kWp + {best['bat_kwh']:g} kWh",
                     fontsize=10, loc="left", color=TEXT)
        ax.set_xticks(months)
        ax.set_xticklabels(list("JFMAMJJASOND"))
        ax.set_axisbelow(True)
        if i == 0:
            ax.set_ylabel("kWh per month")
    axes[0, 0].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_npv_heatmaps(city_runs: dict, cfg: dict, path: Path) -> None:
    """NPV = f(PV power, battery capacity), diverging scale centred on 0."""
    fig, axes = plt.subplots(1, len(city_runs), figsize=(5.6 * len(city_runs), 4.2), squeeze=False)
    for i, (city, run) in enumerate(city_runs.items()):
        ax = axes[0, i]
        grid = run["grid"]
        currency = cfg["cities"][city]["currency"]
        table = grid.pivot(index="bat_kwh", columns="pv_kwp", values="npv")
        vmax = max(abs(table.values.min()), abs(table.values.max()))
        norm = TwoSlopeNorm(vmin=-vmax, vcenter=0, vmax=vmax)
        mesh = ax.pcolormesh(table.columns, table.index, table.values, cmap="RdBu", norm=norm, shading="nearest")
        best = run["best"]
        ax.plot(best["pv_kwp"], best["bat_kwh"], marker="o", markersize=9, markerfacecolor="none",
                markeredgecolor=TEXT, markeredgewidth=2)
        ax.annotate(f"max NPV {best['npv']:,.0f} {currency}", (best["pv_kwp"], best["bat_kwh"]),
                    xytext=(8, 8), textcoords="offset points", fontsize=8, color=TEXT)
        ax.set_title(cfg["cities"][city]["label"], fontsize=10, loc="left", color=TEXT)
        ax.set_xlabel("PV power (kWp)")
        ax.set_ylabel("Battery capacity (kWh)")
        ax.grid(False)
        fig.colorbar(mesh, ax=ax, label=f"NPV over 25 years ({currency})")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_comparison(summary: dict, cfg: dict, path: Path) -> None:
    """Side-by-side key indicators of the two optimal systems."""
    metrics = [
        ("self_sufficiency_rate", "Self-sufficiency (%)", 100),
        ("self_consumption_rate", "Self-consumption (%)", 100),
        ("payback_simple_years", "Simple payback (years)", 1),
        ("npv_eur", "NPV (k EUR)", 1e-3),
        ("lcoe_pv_eur", "LCOE of PV (EUR cent/kWh)", 100),
        ("co2_avoided_t_per_year", "CO2 avoided (t/yr)", 1),
    ]
    cities = list(summary)
    fig, axes = plt.subplots(2, 3, figsize=(10, 5.2))
    for ax, (key, title, factor) in zip(axes.ravel(), metrics):
        values = [summary[c][key] * factor for c in cities]
        bars = ax.bar([cfg["cities"][c]["label"] for c in cities], values, color=CITY_COLORS[: len(cities)], width=0.55)
        for bar, value in zip(bars, values):
            ax.annotate(f"{value:,.1f}", (bar.get_x() + bar.get_width() / 2, bar.get_height()),
                        xytext=(0, 3), textcoords="offset points", ha="center", fontsize=8, color=TEXT)
        ax.set_title(title, fontsize=9, loc="left", color=TEXT)
        ax.set_axisbelow(True)
        ax.tick_params(axis="x", labelsize=8)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_tornado(city_runs: dict, cfg: dict, path: Path) -> None:
    """Tornado diagram of NPV around each city's optimum."""
    names = {
        "electricity_price": "Electricity price",
        "pv_cost": "PV cost",
        "battery_cost": "Battery cost",
        "discount_rate_abs": "Discount rate",
        "feed_in_tariff": "Feed-in tariff",
    }
    fig, axes = plt.subplots(1, len(city_runs), figsize=(5.6 * len(city_runs), 3.4), squeeze=False)
    for i, (city, run) in enumerate(city_runs.items()):
        ax = axes[0, i]
        tor = run["tornado"]
        base = tor["npv_base"].iloc[0]
        y = np.arange(len(tor))
        ax.barh(y, tor["npv_low"] - base, left=base, color="#9c9c9c", height=0.55, label="Low value")
        ax.barh(y, tor["npv_high"] - base, left=base, color=CITY_COLORS[i], height=0.55, label="High value")
        ax.axvline(base, color=TEXT, linewidth=1)
        ax.set_axisbelow(True)
        ax.set_yticks(y)
        ax.set_yticklabels([f"{names[p]} ({lo} / {hi})" for p, lo, hi in
                            zip(tor["parameter"], tor["low_label"], tor["high_label"])], fontsize=8)
        ax.set_xlabel(f"NPV ({cfg['cities'][city]['currency']})")
        ax.set_title(f"{cfg['cities'][city]['label']} - base NPV {base:,.0f}", fontsize=10, loc="left", color=TEXT)
        ax.legend(frameon=False, fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


# ----------------------------------------------------------------------------- report
def city_summary(best: pd.Series, city_cfg: dict, meta: dict) -> dict:
    """Indicators of the optimum in local currency and in EUR."""
    rate = city_cfg["eur_rate"]
    out = {k: (None if isinstance(v, float) and math.isinf(v) else float(v)) for k, v in best.items()}
    out.update(
        {
            "currency": city_cfg["currency"],
            "npv_eur": best["npv"] / rate,
            "capex_eur": best["capex"] / rate,
            "lcoe_self_eur": best["lcoe_self"] / rate,
            "lcoe_pv_eur": best["lcoe_pv"] / rate,
            "savings_year1_eur": best["savings_year1"] / rate,
            "pv_yield_kwh_per_kwp": meta.get("annual_kwh_per_kwp_profile_8760"),
            "pvgis_representative_year": meta.get("representative_year"),
            "pvgis_optimal_tilt_deg": meta.get("slope_deg"),
        }
    )
    return out


def results_markdown(summary: dict, cfg: dict) -> str:
    """Markdown table of the 9 indicators per city."""
    labels = [cfg["cities"][c]["label"] for c in summary]

    def row(name, fmt):
        return f"| {name} | " + " | ".join(fmt(summary[c]) for c in summary) + " |"

    def money(key):
        def fmt(s):
            if s["currency"] == "EUR":
                return f"{s[key]:,.0f} EUR"
            return f"{s[key]:,.0f} {s['currency']} ({s[key + '_eur']:,.0f} EUR)"
        return fmt

    def payback(s):
        return f"{s['payback_simple_years']:.1f} years" if s["payback_simple_years"] else "not reached"

    lines = [
        "| Indicator | " + " | ".join(labels) + " |",
        "|---|" + "---|" * len(labels),
        row("PV yield (kWh/kWp/yr, PVGIS)", lambda s: f"{s['pv_yield_kwh_per_kwp']:,.0f}"),
        row("Optimal PV power", lambda s: f"{s['pv_kwp']:g} kWp"),
        row("Optimal battery capacity", lambda s: f"{s['bat_kwh']:g} kWh"),
        row("Self-consumption rate", lambda s: f"{s['self_consumption_rate']:.0%}"),
        row("Self-sufficiency rate", lambda s: f"{s['self_sufficiency_rate']:.0%}"),
        row("LCOE of PV energy", lambda s: f"{s['lcoe_pv_eur'] * 100:.1f} c EUR/kWh"
            + (f" ({s['lcoe_pv']:.3f} {s['currency']}/kWh)" if s["currency"] != "EUR" else "")),
        row("LCOE of self-consumed energy", lambda s: f"{s['lcoe_self_eur'] * 100:.1f} c EUR/kWh"),
        row("Investment", money("capex")),
        row("Simple payback", payback),
        row("NPV over 25 years", money("npv")),
        row("CO2 avoided", lambda s: f"{s['co2_avoided_t_per_year']:.2f} t/yr"),
        row("Battery cycles", lambda s: f"{s['battery_cycles']:.0f} /yr"),
    ]
    return "\n".join(lines)


def update_readme(table: str) -> None:
    """Replace the block between the README result markers with the new table."""
    readme = repo_path("README.md")
    if not readme.exists():
        return
    text = readme.read_text(encoding="utf-8")
    if README_START in text and README_END in text:
        head, rest = text.split(README_START, 1)
        _, tail = rest.split(README_END, 1)
        readme.write_text(f"{head}{README_START}\n{table}\n{README_END}{tail}", encoding="utf-8")


# ----------------------------------------------------------------------------- main
def main() -> None:
    cfg = load_config()
    results_dir = repo_path(cfg["project"]["results_dir"])
    figures_dir = repo_path(cfg["project"]["figures_dir"])
    results_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)
    ref = cfg["project"]["reference_config"]

    city_runs, summary = {}, {}
    for city, city_cfg in cfg["cities"].items():
        print(f"[{city}]")
        profile, load, meta = load_city_inputs(city, cfg)
        grid = run_grid(profile, load, city_cfg, cfg)
        best = best_configs(grid)["max_npv"]
        _, opt_flows = evaluate_config(profile, load, best["pv_kwp"], best["bat_kwh"], city_cfg, cfg)
        _, ref_flows = evaluate_config(profile, load, ref["pv_kwp"], ref["bat_kwh"], city_cfg, cfg)
        tor = tornado(opt_flows, profile["month"].to_numpy(), best["pv_kwp"], best["bat_kwh"], city_cfg, cfg)

        calendar = profile[["month", "day", "hour"]]
        city_runs[city] = {
            "grid": grid,
            "best": best,
            "tornado": tor,
            "opt_hourly": pd.concat([calendar, pd.DataFrame(opt_flows, index=profile.index)], axis=1),
            "ref_hourly": pd.concat([calendar, pd.DataFrame(ref_flows, index=profile.index)], axis=1),
        }
        summary[city] = city_summary(best, city_cfg, meta)
        grid.to_csv(results_dir / f"grid_{city}.csv", index=False)
        tor.to_csv(results_dir / f"tornado_{city}.csv", index=False)
        print(f"  optimum: {best['pv_kwp']:g} kWp + {best['bat_kwh']:g} kWh | NPV {best['npv']:,.0f} "
              f"{city_cfg['currency']} | self-sufficiency {best['self_sufficiency_rate']:.0%} | "
              f"max energy-balance error {grid['balance_residual_kwh'].abs().max():.2e} kWh")

    (results_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    table = results_markdown(summary, cfg)
    (results_dir / "results_table.md").write_text(table + "\n", encoding="utf-8")
    update_readme(table)

    fig_daily_profiles(city_runs, cfg, figures_dir / "daily_profiles.png")
    fig_monthly(city_runs, cfg, figures_dir / "monthly_energy.png")
    fig_npv_heatmaps(city_runs, cfg, figures_dir / "npv_heatmap.png")
    fig_comparison(summary, cfg, figures_dir / "city_comparison.png")
    fig_tornado(city_runs, cfg, figures_dir / "tornado.png")
    print("\n" + table)
    print(f"\nFigures -> {figures_dir}\nResults -> {results_dir}")


if __name__ == "__main__":
    main()

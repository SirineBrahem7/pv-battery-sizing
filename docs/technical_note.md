# Optimal PV–Battery Sizing for a Single-Family Home: Nabeul (Tunisia) vs Munich (Germany)

*Technical note — Sirine Brahem, Energy Engineer (ENIM). December 2026. Code: github.com/SirineBrahem7/pv-battery-sizing*

## 1. Objective
Find the PV power and battery capacity that maximise the 25-year net present value (NPV) of a 4,000 kWh/yr home, and explain why the answer differs between a Mediterranean city (Nabeul, 36.45° N) and a Central-European city (Munich, 48.14° N). Secondary indicators: LCOE, self-consumption and self-sufficiency rates, payback, CO₂ avoided and battery cycling.

## 2. Data
**Solar resource.** Hourly PV output for 1 kWp from the EU JRC PVGIS 5.3 API (`seriescalc`, radiation database PVGIS-SARAH3, 2005–2023), crystalline silicon, free-standing, south-facing at the PVGIS optimal tilt, 14 % system losses. Rather than averaging all years hour by hour (which smooths cloudy and sunny days and distorts battery cycling), the tool keeps the **real year whose annual yield is closest to the multi-year mean**. Timestamps are shifted from UTC to local standard time, 29 February is removed (8,760 h). Nabeul: representative year 2014, optimal tilt 33°, **1,645 kWh/kWp/yr**, within −0.39 % of the independent PVGIS `PVcalc` long-term value (1,651.7). Munich: representative year 2008, optimal tilt 39°, **1,120 kWh/kWp/yr**, −1.56 % from `PVcalc` (1,140.7). This gap exceeds the 1 % target; the tool's own production matches the `seriescalc` series exactly, so the difference comes from the two PVGIS services (`PVcalc` long-term averaging vs hourly series), not from the simulation. It lowers Munich's yield slightly and is therefore conservative for the Munich economics.

**Load.** Synthetic hourly profile normalised to 4,000 kWh/yr: a typical daily shape (night base load, morning and evening peaks, after the BDEW H0 profile) with a ±12 % seasonal lighting modulation, plus an air-conditioning component proportional to cooling degree-hours (T_out − 26 °C)⁺ between 11:00 and 23:00, using the PVGIS outdoor temperature of the same year. AC represents 20 % of annual demand in Nabeul (assumption) and 0 % in Munich.

**Economics** (all sources in `config.yaml`). Nabeul: STEG low-voltage domestic tariff (176/218/341/414 millimes/kWh by monthly-average tier, applied to all kWh of the billing cycle, VAT 7 % / 13 %, levies 10 millimes/kWh), bimonthly billing, **net metering**: surplus kWh are carried to the next bill and never paid (Prosol Elec contract); PV 3,333 TND/kWp, battery 1,500 TND/kWh (uncertain); grid factor 0.467 kgCO₂/kWh. Munich: retail price 0.3869 €/kWh (Eurostat, 2nd half 2025), EEG feed-in tariff 0.077 €/kWh, PV 1,300 €/kWp, battery 500 €/kWh; grid factor 0.344 kgCO₂/kWh. Exchange rate 3.3506 TND/€ (BCT, 3 Dec 2026).

## 3. Model
**Energy balance.** E_PV(t) = P_PV·p(t); Δ(t) = E_PV(t) − C(t). Battery dispatch for maximum self-consumption: if Δ > 0, charge then export; if Δ < 0, discharge then import. SOC(t+1) = SOC(t) + η_c·P_ch − P_dch/η_d, with η_c = η_d = 0.95, 10 % ≤ SOC ≤ 100 % of nominal capacity, |P| ≤ 0.5·E_bat. Conservation is checked for every run: PV = self-consumed + exported + battery losses + stored change (residual ≈ 10⁻¹² kWh).

**Cash flows.** I₀ = P_PV·c_PV + E_bat·c_bat; O&M = 1 % of I₀ per year; battery replaced in year 12 at the same real cost; PV output degrades 0.5 %/yr (self-consumed and exported energies scaled by (1 − d)^(n−1)); real discount rate 6 %, constant real prices, N = 25 years. Savings_n = reference bill − bill with PV (including export revenue).
NPV = −I₀ + Σ (Savings_n − O&M_n − R_n)/(1+r)ⁿ. LCOE = [I₀ + Σ (O&M_n + R_n)/(1+r)ⁿ] / Σ Eₙ/(1+r)ⁿ, reported both on total PV energy and on self-consumed energy (cahier definition).

**Optimisation.** Exhaustive grid: P_PV 0–10 kWp (0.5 step) × E_bat 0–20 kWh (1 step) = 441 hourly simulations per city (≈ 2 s). Criterion: max NPV.

## 4. Results
| Indicator | Nabeul | Munich |
|---|---|---|
| Optimal PV / battery | 2.5 kWp / 0 kWh | 5 kWp / 5 kWh |
| Self-consumption / self-sufficiency | 43 % / 44 % | 49 % / 68 % |
| LCOE of PV energy (system incl. battery) | 0.187 TND/kWh (5.6 c€/kWh) | 16.7 c€/kWh |
| Investment | 8,333 TND (2,487 €) | 9,000 € |
| Simple payback | 7.2 years | 7.7 years |
| NPV (25 yr) | 6,275 TND (1,873 €) | 4,043 € |
| CO₂ avoided | 1.92 t/yr | 1.88 t/yr |
| Battery cycles | – | 276 /yr |

Figures: `docs/figures/npv_heatmap.png`, `daily_profiles.png`, `monthly_energy.png`, `city_comparison.png`, `tornado.png`.

## 5. Discussion
**Nabeul — the grid is a free battery.** Because STEG nets imports and exports per billing cycle and carries surpluses forward, a stored kWh is worth no more than an exported one, while the battery adds capital cost and ~10 % round-trip losses. The NPV therefore decreases monotonically with battery size, and the optimum PV size (2.5 kWp ≈ 4,100 kWh/yr) just covers annual consumption: beyond that, extra production is never paid and NPV falls by 1,600–1,900 TND per additional 0.5 kWp. The tiered tariff strengthens the incentive, since lowering net consumption also lowers the tier price applied to every remaining kWh.

**Munich — the gap between retail price and feed-in tariff drives storage.** Every kWh shifted from midday to the evening saves 0.387 − 0.077 = 0.31 €. At 5 kWp, NPV rises with battery size up to 5 kWh (3,523 € without battery → 4,043 € with 5 kWh, self-sufficiency 37 % → 68 %), then falls as extra capacity is used less (276 cycles/yr at 5 kWh). The margin is thin: the best PV-only system (3 kWp) already reaches 3,750 €, so storage adds only ~290 € of NPV over 25 years. Munich needs twice Nabeul's PV power for the same consumption because its yield is 32 % lower and because exported kWh earn little.

**Sensitivity.** In Nabeul the NPV is most sensitive to the electricity price (±20 % → 3,241–9,310 TND) and the discount rate (3,893–9,474 TND); battery cost and feed-in have no effect on the optimum. Munich: electricity price (±20 % → 1,473–6,613 €) and discount rate (1,990–6,810 €) dominate; removing the feed-in tariff, as announced for new small systems from 2027, cuts the NPV of this configuration to 1,459 € and would push the optimum towards more self-consumption; a 30 % cheaper battery raises the NPV to 5,261 €.

## 6. Limits and next steps
Synthetic load (to be replaced by measured smart-meter data); single weather year; no PROSOL subsidy, STEG fixed charges or inverter replacement; first-order degradation; uncertain Tunisian battery prices; the announced end of EEG feed-in remuneration for new small systems in 2027 is covered only through the sensitivity case "feed-in −100 %". Next steps: time-of-use tariffs, grid-charging strategies, electric-vehicle and heat-pump loads, stochastic weather years.

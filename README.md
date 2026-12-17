# PV + Battery Sizing Tool for Residential Buildings — Tunisia vs Europe

Open-source Python tool that simulates a home's **PV production, consumption, battery and grid exchanges hour by hour over a full year (8,760 h)**, then finds the PV power / battery capacity that maximises the **net present value (NPV)** — and compares **Nabeul (Tunisia)** with **Munich (Germany)**.

**Live app:** [pv-battery-sizing-sirine.streamlit.app](https://pv-battery-sizing-sirine.streamlit.app) · **Author:** Sirine Brahem, Energy Engineer (ENIM, Tunisia)

## Key findings
- **Nabeul: 2.5 kWp, no battery.** Under STEG net metering, surplus kWh are carried to the next bill, so the grid acts as a free battery and storage only adds cost.
- **Munich: 5 kWp + 5 kWh.** The gap between the retail price (0.39 €/kWh) and the feed-in tariff (0.077 €/kWh) makes a small battery pay, but only just: NPV 4,043 € vs 3,750 € for the best PV-only system (3 kWp).
- Regulation shapes the optimal design as much as the solar resource.

## Why this project
The optimal design of a decentralised energy system depends on three local factors: **solar resource, electricity tariffs and grid carbon intensity**. Comparing a Mediterranean and a Central-European city makes these effects visible — and shows that *regulation* (net metering vs feed-in tariff) can matter as much as the sun.

## Method
| Step | What the tool does | Module |
|---|---|---|
| 1. Solar data | Hourly PV output for 1 kWp from the **EU JRC PVGIS 5.3 API** (all years 2005–2023, south-facing, optimal tilt, 14 % losses); the real year closest to the long-term mean is kept | `src/pvgis.py` |
| 2. Load profile | 8,760-h household demand: daily shape (morning/evening peaks) + seasonal lighting + **air-conditioning driven by the PVGIS outdoor temperature** | `src/load_profile.py` |
| 3. Simulation | Hourly energy balance, battery dispatched for maximum self-consumption (η = 0.95 / 0.95, SOC 10–100 %, C-rate 0.5) | `src/simulation.py` |
| 4. Economics | STEG **net metering with tiered tariff** (Tunisia) or **retail price + EEG feed-in tariff** (Germany); 25-year cash flows, O&M 1 %/yr, battery replacement year 12, PV degradation 0.5 %/yr, real discount rate 6 % | `src/economics.py` |
| 5. Optimisation | Grid search **PV 0–10 kWp (step 0.5) × battery 0–20 kWh (step 1) = 441 configurations per city**, criterion max NPV | `src/optimizer.py` |
| 6. Sensitivity | Tornado of NPV vs electricity price, PV cost, battery cost, discount rate, feed-in tariff | `src/sensitivity.py` |

Key equations:

```
E_PV(t) = P_PV · p_PVGIS(t)                       Δ(t) = E_PV(t) − C(t)
SOC(t+1) = SOC(t) + η_c·P_ch(t) − P_dch(t)/η_d
LCOE = [I0 + Σ (O&M_n + R_n)/(1+r)^n] / Σ E_n/(1+r)^n
NPV  = −I0 + Σ (Savings_n − O&M_n − R_n)/(1+r)^n
```

Every number used by the code is in [`config.yaml`](config.yaml) **with its source** (PVGIS, STEG, Eurostat, Bundesnetzagentur, BCT, Ember, Umweltbundesamt, market surveys).

## Results
<!-- RESULTS_START -->
| Indicator | Nabeul (TN) | Munich (DE) |
|---|---|---|
| PV yield (kWh/kWp/yr, PVGIS) | 1,645 | 1,120 |
| Optimal PV power | 2.5 kWp | 5 kWp |
| Optimal battery capacity | 0 kWh | 5 kWh |
| Self-consumption rate | 43% | 49% |
| Self-sufficiency rate | 44% | 68% |
| LCOE of PV energy | 5.6 c EUR/kWh (0.187 TND/kWh) | 16.7 c EUR/kWh |
| LCOE of self-consumed energy | 13.1 c EUR/kWh | 34.3 c EUR/kWh |
| Investment | 8,332 TND (2,487 EUR) | 9,000 EUR |
| Simple payback | 7.2 years | 7.7 years |
| NPV over 25 years | 6,275 TND (1,873 EUR) | 4,043 EUR |
| CO2 avoided | 1.92 t/yr | 1.88 t/yr |
| Battery cycles | 0 /yr | 276 /yr |
<!-- RESULTS_END -->

![NPV heat map](docs/figures/npv_heatmap.png)
![Typical days](docs/figures/daily_profiles.png)
![City comparison](docs/figures/city_comparison.png)
![Sensitivity](docs/figures/tornado.png)

## Validation
All checks run with `pytest` (`tests/test_simulation.py`):
- simulated annual production of 1 kWp = PVGIS `seriescalc` total within 1 % (Nabeul 1,645 kWh/kWp, Munich 1,120 kWh/kWp);
- independent check against PVGIS `PVcalc` long-term yield: Nabeul −0.39 %, Munich −1.56 % (above the 1 % target; see the technical note);
- energy balance closes for every configuration (error < 0.1 %; observed ~10⁻¹² kWh);
- state of charge always between 10 % and 100 %, battery power ≤ C-rate;
- without PV nor battery the tool returns exactly the reference grid bill;
- STEG tier and net-metering rules reproduced on hand-checked cases.

## Limits
Synthetic (not measured) load profile; one representative weather year; STEG fixed charges and PROSOL subsidy not modelled; no inverter replacement; first-order PV degradation; Tunisian battery prices uncertain (see `config.yaml`). Detailed shading and electrical design are out of scope.

## Run it
```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
python src/run_analysis.py        # downloads PVGIS data if needed, optimises, writes results/ and docs/figures/
pytest -q                         # validation tests
streamlit run app/streamlit_app.py
```

## Repository
```
config.yaml            all assumptions + sources
src/                   pvgis, load_profile, simulation, economics, optimizer, sensitivity, run_analysis
app/streamlit_app.py   interactive web app
notebooks/analysis.ipynb   full study
tests/                 validation tests
results/               optimisation grids, summary.json, results table
docs/                  figures and technical note
```

License: MIT.

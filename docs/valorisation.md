# Valorisation — CV, LinkedIn, lettre de motivation

## Ligne de CV (section Projects)
**PV + Battery Sizing Tool for Residential Buildings – Tunisia vs Europe** (Dec 2026) – Open-source Python tool
- Built an hourly (8,760 h) PV–battery–grid simulation using EU JRC PVGIS data for Nabeul (TN) and Munich (DE), validated against PVGIS (energy balance error < 1e-11 kWh).
- Modelled real tariff rules (STEG tiered net metering vs German EEG feed-in) and optimised PV/battery sizing over 441 configurations per city by NPV and LCOE; Nabeul optimum 2.5 kWp + 0 kWh (payback 7.2 yr, 1.9 t CO₂/yr avoided), Munich optimum 5 kWp + 5 kWh (68 % self-sufficiency, payback 7.7 yr).
- Deployed an interactive Streamlit web app. Python, pandas, Plotly, Streamlit, pytest, Git. https://github.com/SirineBrahem7/pv-battery-sizing

## Post LinkedIn (à adapter)
How much solar + storage does a home really need — and does the answer change between the Mediterranean and Central Europe? ☀️🔋

I built an open-source tool that simulates a home's PV, battery and grid exchanges hour by hour over a full year (PVGIS data), then finds the most cost-effective system among 441 configurations.

Key findings for a 4,000 kWh/yr home:
• Nabeul 🇹🇳: 2.5 kWp + no battery → bill covered over the year, payback ≈ 7 years
• Munich 🇩🇪: 5 kWp + 5 kWh → 68 % self-sufficiency, payback ≈ 8 years
• The surprise: in Tunisia, net metering makes the grid a "free battery" — so the best battery is… no battery. Regulation shapes the optimal design as much as the sun.

Try the app: https://pv-battery-sizing-sirine.streamlit.app | Code: https://github.com/SirineBrahem7/pv-battery-sizing
Next step: pursuing a master's in sustainable energy systems in Europe.
#EnergyTransition #SolarEnergy #EnergyStorage #Python #Tunisia

Ajouter le projet dans la section « Projets » du profil LinkedIn avec `docs/figures/npv_heatmap.png`.

## Phrase pour la lettre de motivation
To prepare for [DENSYS / GrEnFIn], I independently developed an open-source PV–battery sizing tool comparing Tunisia and Germany. It showed me how strongly the optimal design of decentralised systems depends on local climate, tariffs and regulation: under Tunisian net metering the optimal battery is zero, while in Germany the 0.31 €/kWh gap between retail price and feed-in tariff makes a 5 kWh battery worthwhile — a question I want to study in depth in your programme.

- **GrEnFIn** : insister sur la partie économique (VAN, LCOE, sensibilité aux prix, effet de la régulation).
- **DENSYS / i-MESC** : insister sur la simulation horaire, le stockage et la validation (bilan énergétique, PVGIS).

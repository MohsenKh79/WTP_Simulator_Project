# Water Treatment Design Tool

Full treatment train simulator with Streamlit web UI.

## Project structure

```
water_treatment/
├── app.py                    ← Streamlit UI (entry point)
├── treatment_train.py        ← Master orchestrator
├── pdf_report.py             ← PDF export (ReportLab)
├── requirements.txt
│
├── core/
│   ├── equipment_sizing.py   ← N+1 redundancy + sizing engine
│   └── chemical_dosing.py    ← mg/L → kg/h → kg/day → €/m³
│
├── modules/
│   ├── pretreatment.py       ← Screening, coagulation, DAF/sed, pH
│   ├── bio_treatment.py      ← MBR / MMBR full bio-kinetic model
│   ├── filtration.py         ← Media, pressure, AF, UF/MF, UV
│   ├── cip_module.py         ← RO cleaning-in-place
│   └── post_treatment.py     ← Remin, pH, chlorination, post-UV
│
└── (your existing RO engine)
    ├── Water_Chemistry.py
    ├── membrane.py
    ├── RO_Stage.py
    └── RO_System.py
```

## Setup

```bash
pip install -r requirements.txt
```

## Run

```bash
cd water_treatment
streamlit run app.py
```

## Live parametric controls

Changing any of the three sliders (Feed flow, Temperature, Feed TDS/ions)
automatically re-runs the full treatment train and updates all outputs.

## Treatment train sequence

Raw water → Pretreatment → MBR/MMBR (optional) → Filtration → RO → CIP → Post-treatment → Product water

## Equipment redundancy

- **Critical** equipment (pumps, RO vessels, MBR cassettes, UV reactors, UF modules) → **N+1** standby
- **Minor** equipment (media filters, DAF, dosing tanks, static mixers) → no standby

## Chemical dosing outputs

Every chemical dose is reported as:
- Concentration (mg/L) at point of application
- Mass flow rate (kg/h)
- Daily consumption (kg/day)
- Annual consumption (t/year)
- Unit cost (€/tonne) and total cost (€/day, €/year, €/m³ product)

"""
app.py  —  Water Treatment Design Tool  v2
Streamlit web UI — full treatment train simulator.

Run:  streamlit run app.py
"""

import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'core'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'modules'))

import math, json
import streamlit as st
import pandas as pd

from Water_Chemistry import WaterAnalysis
from core.membrane_db import (
    get_all as db_get_all, get as db_get, all_brands,
    models_for_brand, recommend_membrane, RichMembraneElement,
)
from core.ro_configurator import propose_ro_arrays
from core.product_standards import (
    list_standards, get_standard, recommend_train, check_compliance,
)
from treatment_train import TreatmentTrain, TrainConfig, ROConfig
from core.ro_validation import validate_ro_design   # Phase B: design validation gate
from core.ro_report import ro_energy_breakdown       # Phase C: energy/results panel
from core.ro_package import ROPass
from modules.two_pass_ro import (
    TwoPassROConfig, FEED_SOURCE_PERMEATE, FEED_SOURCE_CONCENTRATE,
)
from modules.pretreatment import (
    PretreatmentConfig, ScreeningConfig, CoagulationConfig,
    ClarificationConfig, pHAdjustConfig,
)
from modules.bio_treatment import MBRConfig
from modules.filtration import (
    FiltrationConfig, MediaFilterConfig, PressureFilterConfig,
    AFFilterConfig, UFMFConfig, UVConfig,
)
from modules.cip_module import CIPConfig
from modules.post_treatment import (
    PostTreatmentConfig, RemineralisationConfig,
    PostpHConfig, ChlorinationConfig, PostUVConfig,
)
from typing import Tuple


# ---------------------------------------------------------------------------
# Validation Functions
# ---------------------------------------------------------------------------

def validate_extreme_values(feed_ions: dict, feed_flow: float, temp_C: float) -> list:
    """Validate input values and return warnings for extreme conditions."""
    warnings = []

    # TDS validation
    tds = sum(feed_ions.values())
    if tds > 50000:
        warnings.append(
            f"EXTREME: TDS = {tds:.0f} mg/L exceeds typical seawater (35,000-45,000 mg/L). "
            "Membrane validation required."
        )
    elif tds > 45000:
        warnings.append(
            f"High salinity: {tds:.0f} mg/L TDS. Verify membrane max pressure "
            f"and consider energy recovery."
        )

    if tds > 70000:
        warnings.append(
            "CRITICAL: TDS exceeds practical RO limits (>70,000 mg/L). "
            "Consider thermal desalination."
        )

    # Flow validation
    if feed_flow > 5000:
        warnings.append(f"Large flow: {feed_flow:.0f} m3/h. Consider multiple trains.")

    # Temperature validation
    if temp_C > 35:
        warnings.append(f"High temperature: {temp_C}°C reduces membrane life.")
    elif temp_C < 5:
        warnings.append(f"Low temperature: {temp_C}°C increases viscosity and energy use.")

    # Individual ion checks
    if feed_ions.get('SiO2', 0) > 150:
        warnings.append(f"High silica: {feed_ions['SiO2']:.0f} mg/L - scaling risk.")

    if feed_ions.get('Ba', 0) > 10:
        warnings.append(f"Barium detected: {feed_ions['Ba']:.1f} mg/L - sulfate scaling risk.")

    return warnings


# ── Page config ────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Water Treatment Design Tool",
    page_icon=":droplet:",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
.kpi-box{background:#f0f7ff;border-left:4px solid #2196F3;border-radius:6px;
         padding:10px 14px;margin-bottom:8px;}
.kpi-label{font-size:0.76rem;color:#555;margin:0;}
.kpi-value{font-size:1.4rem;font-weight:700;color:#1a1a2e;margin:0;}
.kpi-unit{font-size:0.72rem;color:#888;}
.warn-box{background:#fff8e1;border-left:4px solid #FFC107;
          border-radius:6px;padding:8px 12px;margin:4px 0;font-size:0.85rem;}
.ok-box{background:#e8f5e9;border-left:4px solid #43A047;
        border-radius:6px;padding:8px 12px;margin:4px 0;font-size:0.85rem;}
.rec-box{background:#e8eaf6;border-left:4px solid #3949AB;
         border-radius:6px;padding:10px 14px;margin:6px 0;font-size:0.87rem;}
</style>
""", unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════════
# UI HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

def kpi_card(label, value, unit=""):
    st.markdown(
        f'<div class="kpi-box"><p class="kpi-label">{label}</p>'
        f'<p class="kpi-value">{value} <span class="kpi-unit">{unit}</span></p></div>',
        unsafe_allow_html=True)

def warn(msg):
    st.markdown(f'<div class="warn-box">[WARN] {msg}</div>', unsafe_allow_html=True)

def ok(msg):
    st.markdown(f'<div class="ok-box">[OK] {msg}</div>', unsafe_allow_html=True)

def rec_box(msg):
    st.markdown(f'<div class="rec-box">[INFO] {msg}</div>', unsafe_allow_html=True)

def df_table(data, title=""):
    if not data:
        st.info("No data.")
        return
    if title:
        st.markdown(f"**{title}**")
    # Convert all values to strings to avoid Arrow type issues
    df = pd.DataFrame(data)
    for col in df.columns:
        df[col] = df[col].astype(str)
    st.dataframe(df, use_container_width=True, hide_index=True)


# ── Source water presets ───────────────────────────────────────────────────
SOURCE_PRESETS = {
    "Seawater (Red Sea)": {
        "pH": 8.1, "feed_pressure": 65.0,
        "cod": 3.0, "bod": 1.5, "turbidity": 1.0,
        "ions": {"Ca":440,"Mg":1350,"Na":11200,"K":410,"Cl":19800,
                 "SO4":2700,"HCO3":145,"SiO2":2,"B":5},
    },
    "Seawater (Mediterranean)": {
        "pH": 8.1, "feed_pressure": 62.0,
        "cod": 3.0, "bod": 1.5, "turbidity": 1.0,
        "ions": {"Ca":420,"Mg":1290,"Na":10800,"K":390,"Cl":19500,
                 "SO4":2600,"HCO3":130,"SiO2":1.5,"B":4.5},
    },
    "Seawater (Persian Gulf - summer)": {
        "pH": 8.2, "feed_pressure": 72.0,
        "cod": 3.0, "bod": 1.5, "turbidity": 1.2,
        "ions": {"Ca":600,"Mg":1800,"Na":15000,"K":500,"Cl":26000,
                 "SO4":3900,"HCO3":150,"SiO2":2,"B":6,"Sr":14,"Br":90},
    },
    "Seawater (Persian Gulf - winter)": {
        "pH": 8.1, "feed_pressure": 68.0,
        "cod": 3.0, "bod": 1.5, "turbidity": 1.0,
        "ions": {"Ca":520,"Mg":1600,"Na":13400,"K":460,"Cl":24000,
                 "SO4":3400,"HCO3":145,"SiO2":2,"B":5,"Sr":13,"Br":80},
    },
    "Brackish (Groundwater)": {
        "pH": 7.5, "feed_pressure": 16.0,
        "cod": 5.0, "bod": 2.0, "turbidity": 2.0,
        "ions": {"Ca":120,"Mg":40,"Na":350,"K":12,"Cl":320,
                 "SO4":250,"HCO3":280,"SiO2":18,"NO3":10},
    },
    "Municipal Wastewater (secondary eff.)": {
        "pH": 7.2, "feed_pressure": 10.0,
        "cod": 80.0, "bod": 30.0, "turbidity": 8.0,
        "ions": {"Ca":90,"Mg":25,"Na":200,"K":20,"Cl":180,
                 "SO4":120,"HCO3":250,"NH4":25,"SiO2":12,"NO3":5},
    },
    "River Water": {
        "pH": 7.8, "feed_pressure": 8.0,
        "cod": 20.0, "bod": 8.0, "turbidity": 15.0,
        "ions": {"Ca":80,"Mg":18,"Na":55,"K":5,"Cl":65,
                 "SO4":60,"HCO3":180,"SiO2":10},
    },
    "Custom": None,
}

ALL_MEMBRANES = db_get_all()
BRANDS = all_brands()


# ═══════════════════════════════════════════════════════════════════════════════
# Min / Max / Average input helper (handles parameter-shock ranges)
# ═══════════════════════════════════════════════════════════════════════════════

def mma_input(label, basis, key, default_avg=None, step=1.0,
              fmt="%.2f", min_value=0.0):
    """
    Three editable cells per parameter: minimum, maximum, average — all optional.

    - Enter only the average when that's all you have.
    - Enter min and max and the average is computed automatically (and overrides
      the average cell).
    - `basis` ("Minimum" | "Average" | "Maximum") selects which value the
      simulation uses, falling back gracefully to whatever was provided.
    """
    c1, c2, c3 = st.columns(3)
    with c1:
        lo = st.number_input(f"{label} min", value=None, min_value=min_value,
                             step=step, format=fmt, key=f"{key}_min", placeholder="--")
    with c2:
        hi = st.number_input(f"{label} max", value=None, min_value=min_value,
                             step=step, format=fmt, key=f"{key}_max", placeholder="--")
    with c3:
        avg = st.number_input(f"{label} avg", value=default_avg, min_value=min_value,
                              step=step, format=fmt, key=f"{key}_avg", placeholder="--")

    # When both min and max are given, the average is computed from them.
    if lo is not None and hi is not None:
        if hi < lo:
            lo, hi = hi, lo                      # tolerate swapped entry
        avg = (lo + hi) / 2.0
        st.caption(f"{label}: average from min/max = {avg:.2f}")

    chosen = {"Minimum": lo, "Maximum": hi, "Average": avg}.get(basis)
    if chosen is None:                           # selected basis left blank
        for fallback in (avg, lo, hi):
            if fallback is not None:
                chosen = fallback
                break
    return float(chosen) if chosen is not None else 0.0


# ═══════════════════════════════════════════════════════════════════════════════
# SIDEBAR
# ═══════════════════════════════════════════════════════════════════════════════

with st.sidebar:
    st.markdown("## :droplet: Treatment Design Tool")
    st.caption("Configure your treatment train below")

    # ── LIVE CONTROLS (keyboard-entry number inputs) ──────────────────────
    st.markdown("### :zap: Live Controls")
    feed_flow = st.number_input(
        "Feed flow (m3/h)", min_value=1.0, max_value=100000.0,
        value=100.0, step=10.0, format="%.1f",
        help="Total raw water feed flow rate")
    temp_C = st.number_input(
        "Temperature (C)", min_value=1.0, max_value=50.0,
        value=20.0, step=0.5, format="%.1f")

    # ── SOURCE WATER ──────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown("### :ocean: Source Water")
    source_type = st.selectbox("Source type", list(SOURCE_PRESETS.keys()))
    preset = SOURCE_PRESETS[source_type]

    # Direct TDS input option
    use_direct_tds = st.checkbox("Use direct TDS input (skip ion-by-ion)", value=False,
                                  help="Enter total TDS and approximate composition instead of individual ions.")
    
    calc_basis = st.radio(
        "Calculation basis",
        ["Average", "Minimum", "Maximum"],
        horizontal=True,
        help="Enter a min and max for each parameter to cover parameter shocks. "
             "The average is computed automatically; the simulation uses whichever "
             "basis you pick here.",
    )

    st.caption("Each parameter has min / max / average cells -- fill whatever your "
               "water report provides. Average auto-fills from min & max.")

    if use_direct_tds:
        # Direct TDS input mode
        feed_pH = mma_input("pH", calc_basis, "ph", default_avg=7.5 if preset is None else float(preset["pH"]),
                            step=0.1, fmt="%.2f")
        tds_input = mma_input("TDS (mg/L)", calc_basis, "tds", default_avg=35000.0 if preset is None else float(sum(preset.get("ions", {}).values())),
                              step=100.0, fmt="%.0f", min_value=0.0)
        default_pressure = 65.0 if preset is None else float(preset["feed_pressure"])
        cod_default = float(preset.get("cod", 5.0) if preset else 5.0)
        bod_default = float(preset.get("bod", 2.0) if preset else 2.0)
        turb_default = float(preset.get("turbidity", 2.0) if preset else 2.0)
        
        # Approximate ion split for TDS (typical seawater ratios)
        if "Seawater" in source_type or (preset and sum(preset.get("ions", {}).values()) > 20000):
            # Seawater-like split
            feed_ions = {"Na": tds_input * 0.31, "Cl": tds_input * 0.55, "Mg": tds_input * 0.04,
                         "SO4": tds_input * 0.08, "Ca": tds_input * 0.01, "K": tds_input * 0.01,
                         "HCO3": tds_input * 0.004}
        else:
            # Brackish-like split
            feed_ions = {"Na": tds_input * 0.25, "Cl": tds_input * 0.30, "Ca": tds_input * 0.15,
                         "SO4": tds_input * 0.12, "HCO3": tds_input * 0.10, "Mg": tds_input * 0.05,
                         "K": tds_input * 0.03}
        st.caption(f"Ion split estimated from TDS ({source_type} profile).")
    elif preset is None:
        # ... existing custom ion input ...
        feed_pH = mma_input("pH", calc_basis, "ph", default_avg=7.5, step=0.1, fmt="%.2f")
        st.caption("Ion concentrations (mg/L) -- min / max / average")
        _ion_defaults = [
            ("Ca", "Ca2+", 120.0), ("Mg", "Mg2+", 40.0),
            ("Na", "Na+", 180.0),  ("K", "K+", 10.0),
            ("Cl", "Cl-", 220.0),  ("SO4", "SO4 2-", 150.0),
            ("HCO3", "HCO3-", 200.0), ("SiO2", "SiO2", 15.0),
            ("NH4", "NH4+", None), ("NO3", "NO3-", None),
        ]
        feed_ions = {}
        for ion_key, lbl, davg in _ion_defaults:
            val = mma_input(lbl, calc_basis, f"ion_{ion_key}", default_avg=davg,
                            step=1.0, fmt="%.1f")
            if ion_key in ("NH4", "NO3"):
                if val > 0:
                    feed_ions[ion_key] = val
            else:
                feed_ions[ion_key] = val
        default_pressure = 16.0
        cod_default, bod_default, turb_default = 5.0, 2.0, 2.0
    else:
        base_ions = preset["ions"]
        feed_pH = mma_input("pH", calc_basis, "ph", default_avg=float(preset["pH"]),
                            step=0.1, fmt="%.2f")
        default_pressure = float(preset["feed_pressure"])
        cod_default = float(preset.get("cod", 5.0))
        bod_default = float(preset.get("bod", 2.0))
        turb_default = float(preset.get("turbidity", 2.0))
        feed_ions = {}
        st.caption("Average seeded from preset -- add min/max to model shocks.")
        with st.expander("Edit ion concentrations (min / max / average, mg/L)"):
            for ion, v in base_ions.items():
                feed_ions[ion] = mma_input(ion, calc_basis, f"ion_{ion}",
                                           default_avg=float(v), step=1.0, fmt="%.1f")

    # ── COD / BOD / TURBIDITY ─────────────────────────────────────────────
    st.markdown("---")
    st.markdown("### :chart: Organic Load & Turbidity")
    st.caption("min / max / average -- the simulation uses the basis selected above.")
    cod_mg_L  = mma_input("COD (mg/L)", calc_basis, "cod", default_avg=cod_default,
                          step=1.0, fmt="%.1f")
    bod_mg_L  = mma_input("BOD (mg/L)", calc_basis, "bod", default_avg=bod_default,
                          step=0.5, fmt="%.1f")
    turbidity = mma_input("Turbidity (NTU)", calc_basis, "turb", default_avg=turb_default,
                          step=0.5, fmt="%.1f")

    # ── PRETREATMENT ──────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown("### :gear: Pretreatment")
    enable_pretreat = st.checkbox("Enable pretreatment", value=True)
    en_screen, en_coag, en_clar = False, False, False
    coag_chem, clar_type = "alum", "sedimentation"
    en_pH_pre, pH_target_pre = False, 7.2
    if enable_pretreat:
        en_screen = st.checkbox("Screening",              value=True)
        en_coag   = st.checkbox("Coagulation / Floc",    value=True)
        if en_coag:
            coag_chem = st.selectbox("Coagulant", ["alum","ferric_chloride","pac"])
        en_clar   = st.checkbox("Clarification",          value=True)
        if en_clar:
            clar_type = st.radio("Clarifier", ["sedimentation","daf"], horizontal=True)
        en_pH_pre = st.checkbox("pH pre-adjustment",     value=True)
        if en_pH_pre:
            pH_target_pre = st.number_input("Pre-RO target pH",
                                             value=7.2, min_value=5.5, max_value=9.0, step=0.1)

    # ── BIOLOGICAL ────────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown("### :microbe: Biological Treatment")
    bio_mode = st.radio("Mode", ["Bypass","MBR","MMBR"], horizontal=True)
    cod_in, nh4_in_bio, srt, hrt, mlss = 300.0, 30.0, 15.0, 8.0, 10000.0
    if bio_mode != "Bypass":
        with st.expander("Bioreactor parameters"):
            cod_in     = st.number_input("COD in (mg/L)",   value=max(cod_mg_L, 50.0),
                                          min_value=0.0, step=5.0)
            nh4_in_bio = st.number_input("NH4 in (mg/L)",  value=float(feed_ions.get("NH4", 30.0)),
                                          min_value=0.0, step=1.0)
            srt        = st.number_input("SRT (days)",      value=15.0, min_value=1.0, max_value=60.0)
            hrt        = st.number_input("HRT (hours)",     value=8.0,  min_value=1.0, max_value=48.0)
            mlss       = st.number_input("MLSS (mg/L)",     value=10000.0,
                                          min_value=2000.0, max_value=20000.0, step=500.0)

    # ── FILTRATION ────────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown("### :test_tube: Filtration")
    en_media    = st.checkbox("Media filter",        value=True)
    en_pressure = st.checkbox("Pressure filter",     value=False)
    en_af       = st.checkbox("Activated carbon",    value=False)
    en_uf       = st.checkbox("UF / MF membrane",    value=True)
    uf_type = "UF"
    if en_uf:
        uf_type = st.radio("Membrane type", ["UF","MF"], horizontal=True)
        uf_flux = st.number_input(
            "UF/MF flux (LMH)", value=60.0, min_value=5.0, max_value=150.0,
            step=5.0, format="%.0f",
            help="Operating flux for UF/MF membranes")
    else:
        uf_flux = 60.0
    en_uv_pre   = st.checkbox("UV disinfection (pre-RO)", value=False)

    # ── RO SYSTEM ─────────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown("### :microscope: RO System")

    # Membrane brand -> application -> model
    mem_brand = st.selectbox("Membrane brand", BRANDS)
    app_opts  = sorted(set(m.application for m in db_get_all().values()
                            if m.brand == mem_brand))
    mem_app   = st.selectbox("Application type", app_opts)
    model_opts= [n for n, m in ALL_MEMBRANES.items()
                 if m.brand == mem_brand and m.application == mem_app]
    mem_model = st.selectbox("Membrane model", model_opts)
    membrane  = ALL_MEMBRANES.get(mem_model)

    # Show membrane specs card
    if membrane:
        with st.expander(":clipboard: Membrane specifications"):
            spec = membrane.spec_summary()
            for k, v in spec.items():
                st.markdown(f"**{k}:** {v}")

    # Membrane age / degradation factor
    st.markdown("---")
    st.markdown("### :calendar: Membrane Condition")
    membrane_age_years = st.number_input(
        "Membrane age (years)", value=0.0, min_value=0.0, max_value=10.0, step=0.5,
        help="Age affects permeability and salt passage. Typical: A increases ~5-10%/year, B increases ~10-15%/year.")
    degradation_factor = st.number_input(
        "Degradation factor (A/B multiplier)", value=1.0, min_value=0.5, max_value=2.0, step=0.05,
        help="Manual override for A (water permeability) and B (salt passage) multipliers. 1.0 = new membrane.")
    # Apply degradation to membrane specs for simulation
    if membrane and (membrane_age_years > 0 or degradation_factor != 1.0):
        # Simple aging model: A increases 7%/year, B increases 12%/year
        age_mult_A = 1.0 + 0.07 * membrane_age_years
        age_mult_B = 1.0 + 0.12 * membrane_age_years
        # Combined with manual factor
        deg_A = age_mult_A * degradation_factor
        deg_B = age_mult_B * degradation_factor
        st.caption(f"Effective A multiplier: {deg_A:.2f}  |  B multiplier: {deg_B:.2f}")
    else:
        deg_A, deg_B = 1.0, 1.0

    # RO configuration -- Automatic design vs Manual configuration (Req 1).
    ro_config_mode = st.radio(
        "Design mode",
        ["Auto-propose", "Manual (Racks/Trains/Vessels)"],
        format_func=lambda s: ("Automatic Design" if s == "Auto-propose"
                               else "Manual Configuration"),
        horizontal=True,
        help="Automatic: the tool sizes Pass-1 and recommends a membrane (no Pass-2). "
             "Manual: you define racks/trains/vessels and may add a 2nd pass.",
    )

    s1v, s1e, s2v, s2e = 6, 7, 3, 7
    feed_p = default_pressure
    erd, erd_eff = "px", 0.95
    target_recovery = 75.0
    n_trains = 1
    n_racks = 1
    trains_per_rack = 1
    p1_arr = None

    # Energy-recovery-device options + typical per-device efficiency defaults.
    _ERD_OPTIONS = ["px", "dweer", "pelton", "francis", "turbocharger", "none"]
    _ERD_EFF = {"px": 0.96, "dweer": 0.96, "pelton": 0.85,
                "francis": 0.88, "turbocharger": 0.80, "none": 0.0}
    _ERD_LABELS = {"px": "PX (pressure exchanger)", "dweer": "DWEER (isobaric)",
                   "pelton": "Pelton-wheel turbine", "francis": "Francis turbine",
                   "turbocharger": "Turbocharger (turbo booster)", "none": "None"}

    if ro_config_mode == "Auto-propose":
        target_recovery = st.number_input(
            "Target recovery (%)", value=75.0, min_value=30.0, max_value=95.0, step=1.0)
        feed_p = st.number_input(
            "Feed pressure (bar)", value=float(default_pressure),
            min_value=1.0, max_value=90.0, step=0.5, format="%.1f")
        erd    = st.selectbox("ERD type", _ERD_OPTIONS,
                              format_func=lambda s: _ERD_LABELS.get(s, s))
        erd_eff= st.number_input("ERD efficiency", value=_ERD_EFF.get(erd, 0.95),
                                  min_value=0.0, max_value=0.99, step=0.01,
                                  help="Defaults to a typical value for the selected device; override as needed.")
        # Proposals shown in main panel (Tab: RO Config)
        auto_ro = True
    else:
        auto_ro = False
        feed_p = st.number_input(
            "Feed pressure (bar)", value=float(default_pressure),
            min_value=1.0, max_value=90.0, step=0.5, format="%.1f")
        
        st.caption("**1st Pass Configuration**")
        st.markdown("*Each rack has its own HP pump. All racks run at same feed pressure.*")
        
        c1, c2 = st.columns(2)
        with c1:
            n_racks = int(st.number_input("Racks (HP pumps)", value=1, min_value=1, max_value=50,
                            help="Number of parallel RO racks, each with dedicated HP pump."))
            trains_per_rack = int(st.number_input("Trains per rack", value=2, min_value=1, max_value=20,
                            help="Parallel trains within each rack."))
        with c2:
            vessels_per_train = int(st.number_input("Vessels per train (parallel)", value=8, min_value=1, max_value=200,
                            help="Parallel pressure vessels per train."))
            elements_per_vessel = int(st.number_input("Elements per vessel (series)", value=7, min_value=1, max_value=8,
                            help="Membrane elements in series per pressure vessel."))
        
        # Staging: 1 or 2 stages per train
        n_stages = st.radio("Stages per train", [1, 2], format_func=lambda x: f"{x} stage{'s' if x>1 else ''}",
                           horizontal=True, help="1 = single stage; 2 = concentrate staging (two stages in series).")
        
        # Calculate derived values
        total_trains = n_racks * trains_per_rack  # parallel trains
        vessels_per_train_stage1 = vessels_per_train
        vessels_per_train_stage2 = vessels_per_train // 2 if n_stages == 2 else 0
        
        erd    = st.selectbox("ERD type", _ERD_OPTIONS,
                              format_func=lambda s: _ERD_LABELS.get(s, s))
        erd_eff= st.number_input("ERD efficiency", value=_ERD_EFF.get(erd, 0.95),
                                  min_value=0.0, max_value=0.99, step=0.01,
                                  help="Defaults to a typical value for the selected device; override as needed.")
        target_recovery = 75.0
        
        # Map to engine:
        # n_trains = number of parallel trains (each train has vessels_per_train vessels)
        n_trains = total_trains
        s1v = vessels_per_train_stage1      # vessels per train in stage 1
        s1e = elements_per_vessel           # elements per vessel
        s2v = vessels_per_train_stage2      # vessels per train in stage 2 (0 if 1-stage)
        s2e = elements_per_vessel
        
        p1_arr = {"n_racks": n_racks, "trains_per_rack": trains_per_rack,
                  "vessels_per_train": vessels_per_train, "elements_per_vessel": elements_per_vessel,
                  "n_stages": n_stages, "total_trains": total_trains}

        # Configuration summary
        total_vessels_s1 = total_trains * vessels_per_train
        total_elements_s1 = total_vessels_s1 * elements_per_vessel
        total_membrane_area_s1 = total_elements_s1 * membrane.area if membrane else 0
        if n_stages == 2:
            total_vessels_s2 = total_trains * vessels_per_train_stage2
            total_elements_s2 = total_vessels_s2 * elements_per_vessel
            total_membrane_area_s2 = total_elements_s2 * membrane.area if membrane else 0
            st.info(
                f"**1st Pass Summary:**  \n"
                f"- {total_trains} parallel trains ({n_racks} racks × {trains_per_rack} trains/rack)  \n"
                f"- Stage 1: {vessels_per_train} vessels/train × {elements_per_vessel} elements = {total_elements_s1} elements ({total_membrane_area_s1:.0f} m²)  \n"
                f"- Stage 2: {vessels_per_train_stage2} vessels/train × {elements_per_vessel} elements = {total_elements_s2} elements ({total_membrane_area_s2:.0f} m²)  \n"
                f"- Total: {total_elements_s1 + total_elements_s2} elements ({total_membrane_area_s1 + total_membrane_area_s2:.0f} m²)"
            )
        else:
            st.info(
                f"**1st Pass Summary:**  \n"
                f"- {total_trains} parallel trains ({n_racks} racks × {trains_per_rack} trains/rack)  \n"
                f"- {vessels_per_train} vessels/train × {elements_per_vessel} elements = {total_elements_s1} elements ({total_membrane_area_s1:.0f} m²)"
            )

    # ── Net-driving-pressure sanity check ────────────────────────────────
    # RO only produces permeate when applied pressure exceeds the feed's
    # osmotic pressure. Same rule of thumb the solver uses: ~0.80 bar per
    # g/L TDS, temperature-corrected. Warn before recovery silently collapses.
    _feed_tds_gpl = sum(feed_ions.values()) / 1000.0
    _pi_feed = 0.80 * _feed_tds_gpl * (float(temp_C) + 273.15) / 298.15
    _p_recommended = _pi_feed + 2.0   # osmotic + minimum useful NDP margin
    if feed_p < _pi_feed:
        st.error(
            f"Feed pressure {feed_p:.1f} bar is **below** the feed osmotic "
            f"pressure (~{_pi_feed:.1f} bar). No net driving pressure -- recovery ~ 0%. "
            f"Raise pressure above ~{_p_recommended:.1f} bar.")
    elif feed_p < _p_recommended:
        st.warning(
            f"Feed pressure {feed_p:.1f} bar barely exceeds the feed osmotic "
            f"pressure (~{_pi_feed:.1f} bar). Net driving pressure is tiny, so "
            f"recovery will be very low. Recommended >= {_p_recommended:.1f} bar.")

    # ── 2nd Pass RO (Parallel) -- Manual mode only ──────────────────────
    enable_two_pass = False
    tp_feed_source = FEED_SOURCE_PERMEATE
    tp_p2 = 12.0
    tp_pump_eff2 = 0.85
    tp_vessels_per_train, tp_elements = 3, 6
    if ro_config_mode != "Auto-propose":
        st.markdown("---")
        st.markdown("### :arrows_counterclockwise: 2nd Pass RO (Parallel)")
        st.caption("*Parallel vessels fed by combined 1st-pass permeate or brine from ALL racks*")
        enable_two_pass = st.checkbox("Enable 2nd Pass RO", value=False)
    if enable_two_pass:
        tp_feed_source = st.radio(
            "2nd Pass feed source",
            [FEED_SOURCE_PERMEATE, FEED_SOURCE_CONCENTRATE],
            format_func=lambda s: ("Combined 1st-pass permeate (purity)"
                                   if s == FEED_SOURCE_PERMEATE
                                   else "Combined 1st-pass brine (recovery)"),
            horizontal=True,
        )
        st.caption("Feed flow is automatically summed from all 1st-pass racks.")
        
        # Default 2nd pass pressure based on feed source
        default_p2 = 15.0 if tp_feed_source == FEED_SOURCE_CONCENTRATE else 12.0
        tp_p2 = st.number_input(
            "2nd Pass pump pressure (bar)", value=default_p2,
            min_value=1.0, max_value=90.0, step=0.5, format="%.1f")
        tp_pump_eff2 = st.number_input(
            "2nd Pass pump efficiency", value=0.85,
            min_value=0.5, max_value=0.99, step=0.01)
        
        # 2nd pass explicit trains option
        tp_n_trains = int(st.number_input(
            "2nd Pass trains (parallel)", value=1, min_value=1, max_value=100,
            help="Independent parallel trains for the optional second pass, each with its own feed pump."))
        c1, c2 = st.columns(2)
        with c1:
            tp_vessels_per_train = int(st.number_input("Vessels per train (parallel)", value=3, min_value=1, max_value=5000))
        with c2:
            tp_elements = int(st.number_input("Elements per vessel", value=6, min_value=1, max_value=8))

    # antiscalant configuration section
    st.markdown("---")
    st.markdown("### :test_tube: Antiscalant Dosing")

    enable_antiscalant = st.checkbox("Enable antiscalant dosing", value=True)

    if enable_antiscalant:
        antiscalant_dose = st.number_input(
            "Antiscalant dose (mg/L)",
            min_value=1.0,
            max_value=10.0,
            value=4.0,
            step=0.5,
            help="Typical doses: 2-3 mg/L for mild scaling, 4-6 mg/L for severe scaling"
        )
        antiscalant_type = st.selectbox(
            "Antiscalant type",
            ["Phosphonate-based", "Polymer-based", "Green antiscalant"]
        )

    # Antiscalant flux limit
    ro_flux_limit = st.number_input(
        "Max RO flux (LMH)", value=float(membrane.max_flux) if membrane else 25.0,
        min_value=5.0, max_value=60.0, step=1.0, format="%.0f",
        help="Override membrane max operating flux for conservative design")

    # ── CIP ───────────────────────────────────────────────────────────────
    st.markdown("---")
    en_cip = st.checkbox("CIP (Cleaning-in-Place)", value=True)
    cip_carbonate = cip_biofilm = cip_organic = cip_colloidal = False
    if en_cip:
        with st.expander("CIP foulants"):
            cip_carbonate = st.checkbox("Carbonate scale", value=True)
            cip_biofilm   = st.checkbox("Biofilm",         value=True)
            cip_organic   = st.checkbox("Organic fouling", value=False)
            cip_colloidal = st.checkbox("Colloidal",       value=False)

    # ── POST-TREATMENT ────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown("### :checkered_flag: Post-Treatment")
    en_post = st.checkbox("Enable post-treatment", value=True)
    en_remin, en_pH_post, en_cl2, en_uv_post = False, False, False, False
    target_pH_post = 8.0
    if en_post:
        en_remin   = st.checkbox("Remineralisation",     value=True)
        en_pH_post = st.checkbox("pH correction",        value=True)
        if en_pH_post:
            target_pH_post = st.number_input(
                "Product pH target", value=8.0,
                min_value=6.0, max_value=9.5, step=0.1)
        en_cl2     = st.checkbox("Chlorination (NaOCl)", value=True)
        en_uv_post = st.checkbox("Post UV",              value=False)

    st.markdown("---")
    run_btn = st.button("Run Simulation", type="primary", use_container_width=True)


# ═══════════════════════════════════════════════════════════════════════════════
# BUILD CONFIG
# ═══════════════════════════════════════════════════════════════════════════════

def build_config(s1v_, s1e_, s2v_, s2e_) -> TrainConfig:
    cfg = TrainConfig()
    cfg.feed_flow_m3h = float(feed_flow)
    cfg.temp_C        = float(temp_C)

    cfg.enable_pretreatment = enable_pretreat
    if enable_pretreat:
        cfg.pretreatment = PretreatmentConfig(
            screening     = ScreeningConfig(enabled=en_screen),
            coagulation   = CoagulationConfig(enabled=en_coag, coagulant=coag_chem),
            clarification = ClarificationConfig(enabled=en_clar, clarifier_type=clar_type),
            pH_adjust     = pHAdjustConfig(enabled=en_pH_pre, target_pH=pH_target_pre),
        )

    cfg.enable_bio = (bio_mode != "Bypass")
    cfg.bio = MBRConfig(
        enabled=(bio_mode != "Bypass"),
        mode=bio_mode if bio_mode != "Bypass" else "bypass",
        cod_in_mg_L=float(cod_in),
        nh4_in_mg_L=float(nh4_in_bio),
        srt_days=float(srt), hrt_hours=float(hrt),
        mlss_target_mg_L=float(mlss),
    )

    cfg.enable_filtration = any([en_media, en_pressure, en_af, en_uf, en_uv_pre])
    cfg.filtration = FiltrationConfig(
        media_filter     = MediaFilterConfig(enabled=en_media),
        pressure_filter  = PressureFilterConfig(enabled=en_pressure),
        af_filter        = AFFilterConfig(enabled=en_af),
        uf_mf            = UFMFConfig(enabled=en_uf, membrane_type=uf_type,
                                      flux_lmh=float(uf_flux)),
        uv               = UVConfig(enabled=en_uv_pre),
    )

    # Apply membrane degradation if specified
    sim_membrane = membrane
    if membrane and (deg_A != 1.0 or deg_B != 1.0):
        # Create a modified membrane with degraded specs
        from core.membrane_db import RichMembraneElement
        sim_membrane = RichMembraneElement(
            name=membrane.name,
            brand=membrane.brand,
            model=membrane.model,
            area=membrane.area,
            salt_rejection_pct=membrane.salt_rejection_pct,
            typical_flux_lmh=membrane.typical_flux_lmh,
            max_pressure=membrane.max_pressure,
            max_flux=membrane.max_flux,
            max_delta_p=membrane.max_delta_p,
            min_brine_flow=membrane.min_brine_flow,
            notes=membrane.notes,
            application=membrane.application,
            A_ref=membrane.A_ref * deg_A,
            B_ref=membrane.B_ref * deg_B,
            Ea_A=membrane.Ea_A,
            Ea_B=membrane.Ea_B,
            T_ref=membrane.T_ref,
        )

    cfg.ro = ROConfig(
        membrane=sim_membrane,
        stage1_vessels=s1v_, stage1_elements=s1e_,
        stage2_vessels=s2v_, stage2_elements=s2e_,
        feed_pressure_bar=float(feed_p),
        erd_type=erd, erd_efficiency=float(erd_eff),
        n_trains=n_trains,
        n_racks=n_racks,
        trains_per_rack=trains_per_rack,
    )

    # Two-pass RO (#2 selectable feed source + auto flow, #3 independent pump)
    cfg.enable_two_pass_ro = enable_two_pass
    if enable_two_pass:
        # TwoPassROConfig expects total vessels for 2nd pass
        tp_total_vessels = tp_n_trains * tp_vessels_per_train
        cfg.two_pass_ro = TwoPassROConfig(
            enabled=True,
            first_pass_membrane=sim_membrane,
            second_pass_membrane=None,
            first_pass_vessels=s1v_, first_pass_elements=s1e_,
            second_pass_vessels=tp_total_vessels, second_pass_elements=tp_elements,
            first_pass_feed_pressure_bar=float(feed_p),
            first_pass_pump_efficiency=0.85,
            second_pass_feed_pressure_bar=float(tp_p2),
            second_pass_pump_efficiency=float(tp_pump_eff2),
            second_pass_feed_source=tp_feed_source,
        )

    # The separate series-polish arrangement is retired.  2nd-pass feed
    # source is selected above, and its vessels are configured directly.
    cfg.enable_second_pass = False

    cfg.enable_cip = en_cip
    if en_cip:
        cfg.cip = CIPConfig(
            include_acid_clean    = cip_carbonate or cip_colloidal,
            include_caustic_clean = cip_biofilm   or cip_organic,
            include_biocide_clean = True,
        )

    cfg.enable_post = en_post
    if en_post:
        cfg.post = PostTreatmentConfig(
            remineralisation = RemineralisationConfig(enabled=en_remin),
            pH_correction    = PostpHConfig(enabled=en_pH_post, target_pH=target_pH_post),
            chlorination     = ChlorinationConfig(enabled=en_cl2),
            post_uv          = PostUVConfig(enabled=en_uv_post),
        )
    return cfg


def run_train(ions_key, feed_pH, temp_C, feed_flow, cfg,
              turbidity_ntu=0.0, cod_mg_L=0.0, bod_mg_L=0.0):
    # Seed the non-ionic feed quality so pretreatment/filtration/disinfection
    # have something real to remove (ARCH-1). TOC and TSS aren't entered
    # directly, so estimate them: TOC ~ COD/3 (typical COD:TOC ~3 for surface
    # water), TSS ~ 1.5 x turbidity(NTU). SDI is seeded from turbidity.
    feed = WaterAnalysis(
        temp_C=temp_C, pH=feed_pH, ions=dict(ions_key), complete=True,
        turbidity_ntu=turbidity_ntu,
        tss_mg_L=1.5 * turbidity_ntu,
        toc_mg_L=cod_mg_L / 3.0,
        cod_mg_L=cod_mg_L, bod_mg_L=bod_mg_L,
        sdi=WaterAnalysis.sdi_from_turbidity(turbidity_ntu),
    )
    return TreatmentTrain(cfg).run(feed)


# ═══════════════════════════════════════════════════════════════════════════════
# AUTO-RO: pick best proposal
# ═══════════════════════════════════════════════════════════════════════════════

auto_proposals = []
if membrane and ro_config_mode == "Auto-propose":
    feed_tds_est = sum(feed_ions.values())
    auto_proposals = propose_ro_arrays(
        feed_flow, feed_tds_est, membrane,
        target_recovery_pct=target_recovery,
        temp_C=temp_C, erd_efficiency=erd_eff,
        max_proposals=5,
    )
    if auto_proposals:
        best = auto_proposals[0]
        s1v, s1e, s2v, s2e = best.s1_vessels, best.s1_elements, best.s2_vessels, best.s2_elements

# -- Run only on request; identify changed configuration to avoid stale output.
def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "__dict__"):
        return {k: _jsonable(v) for k, v in vars(value).items()}
    return value

cfg = build_config(s1v, s1e, s2v, s2e)
_ions_key = tuple(sorted(feed_ions.items()))
_feed_turb = float(turbidity or 0.0)
_feed_cod  = float(cod_mg_L or 0.0)
_feed_bod  = float(bod_mg_L or 0.0)
simulation_key = json.dumps(_jsonable({
    "ions": _ions_key,
    "feed_pH": feed_pH,
    "temperature_C": temp_C,
    "feed_flow_m3h": feed_flow,
    "turbidity_ntu": _feed_turb,
    "cod_mg_L": _feed_cod,
    "bod_mg_L": _feed_bod,
    "config": cfg,
}), sort_keys=True)

if run_btn:
    with st.spinner("Running simulation..."):
        try:
            st.session_state["result"] = run_train(
                _ions_key, feed_pH, temp_C, feed_flow, cfg,
                turbidity_ntu=_feed_turb, cod_mg_L=_feed_cod,
                bod_mg_L=_feed_bod,
            )
            st.session_state["last_key"] = simulation_key
        except Exception as e:
            st.error(f"Simulation error: {e}")
            st.exception(e)
            st.stop()

if "result" not in st.session_state:
    # Quick Start Guide
    st.markdown("""
    <div style="background:#f5f9ff;border:1px solid #d0e3ff;border-radius:8px;padding:24px;margin:16px 0;">
    <h3 style="margin-top:0;color:#1565c0;">Quick Start</h3>
    <ol style="line-height:1.8;">
    <li><b>Select a source water preset</b> from the sidebar (Seawater, Brackish, Wastewater, etc.)</li>
    <li><b>Adjust feed flow</b> (m3/h) and <b>temperature</b> (C) in Live Controls</li>
    <li><b>Review ion concentrations</b> -- min/max/avg cells let you model parameter shocks</li>
    <li><b>Configure treatment steps</b> -- enable/disable Pretreatment, Biological, Filtration, RO, CIP, Post-Treatment</li>
    <li><b>Choose RO mode:</b> <i>Auto-propose</i> for automatic sizing, or <i>Manual</i> for full control</li>
    <li>Click <b style="color:#1976d2;">Run Simulation</b> to compute the full treatment train</li>
    </ol>
    <p style="margin-bottom:0;color:#555;">
    Tip: Use [Enter] to run, [Ctrl+Enter] to re-run.
    Results appear in tabs: Overview, RO Config, Product Target, Water Quality, Chemicals, Equipment, Biological, CIP, Warnings, PDF.
    </p>
    </div>
    """, unsafe_allow_html=True)
    st.info("Configure the treatment train in the sidebar and click **Run Simulation**.")
    st.stop()

if st.session_state.get("last_key") != simulation_key:
    st.warning("Configuration changed. Click **Run Simulation** to update these results.")
    st.stop()

result = st.session_state["result"]
kpi    = result["kpi_report"]
feed_tds = sum(feed_ions.values())

# -- Phase B: RO design validation gate (Req 7-10) ───────────────────────────
ro_validation = None
_ro_res = result.get("ro_result")
if _ro_res:
    ro_validation = validate_ro_design(
        membrane, float(feed_p), _ro_res, float(feed_flow),
        n_trains=int(n_trains),
        application=getattr(membrane, "application", None),
        feed_tds_mg_L=feed_tds, temp_C=float(temp_C),
        target_recovery_pct=(float(target_recovery)
                             if ro_config_mode == "Auto-propose" else None),
    )


# ═══════════════════════════════════════════════════════════════════════════════
# TABS
# ═══════════════════════════════════════════════════════════════════════════════

st.title(":droplet: Water Treatment Design Tool")
st.caption(f"Train: {source_type}  |  {feed_flow:.0f} m3/h  |  {temp_C}C  |  "
           f"Membrane: {mem_model}  |  Array: {s1v}:{s2v} x {s1e}e")

tabs = st.tabs([
    "Overview",
    "RO Config",
    "Product Target",
    "Water Quality",
    "Chemicals",
    "Equipment",
    "Biological",
    "CIP",
    "Warnings",
    "PDF",
])


# ──────────────────────────────────────────────────────────────────────────────
# TAB 0 -- OVERVIEW
# ──────────────────────────────────────────────────────────────────────────────
with tabs[0]:
    st.subheader("System Overview")

    # Phase B: design-validation banner (Req 12 -- indicate issues before finalize).
    if ro_validation is not None:
        if not ro_validation.ok:
            st.error(f"**RO design NOT valid -- {len(ro_validation.errors)} blocking "
                     f"issue(s) must be resolved before finalizing (PDF export is disabled).**")
            for f in ro_validation.errors:
                st.error(str(f))
            for f in ro_validation.warnings:
                st.warning(str(f))
        elif ro_validation.warnings:
            st.warning(f"RO design valid, with {len(ro_validation.warnings)} advisory warning(s):")
            for f in ro_validation.warnings:
                st.warning(str(f))
        else:
            st.success("RO design valid -- within recovery, flow, flux and pressure limits.")

    train_steps = ["Raw water"]
    if enable_pretreat: train_steps.append("Pretreatment")
    if bio_mode != "Bypass": train_steps.append(f"Biological ({bio_mode})")
    if any([en_media, en_pressure, en_af, en_uf]): train_steps.append("Filtration")
    if en_uv_pre: train_steps.append("UV pre")
    train_steps.append("RO")
    if en_cip:  train_steps.append("CIP")
    if en_post: train_steps.append("Post-Tx")
    train_steps.append("Product")
    st.markdown("  -->  ".join(train_steps))
    st.divider()

    # RO Configuration Summary
    if ro_config_mode != "Auto-propose" and p1_arr:
        st.markdown("**RO Configuration (Manual)**")
        n_racks = p1_arr.get("n_racks", 1)
        trains_per_rack = p1_arr.get("trains_per_rack", 1)
        vessels_per_train = p1_arr.get("vessels_per_train", 8)
        elements_per_vessel = p1_arr.get("elements_per_vessel", 7)
        n_stages = p1_arr.get("n_stages", 1)
        total_trains = n_racks * trains_per_rack
        total_vessels_s1 = total_trains * vessels_per_train
        total_elements_s1 = total_vessels_s1 * elements_per_vessel
        total_area_s1 = total_elements_s1 * membrane.area if membrane else 0
        
        if n_stages == 2:
            vessels_per_train_s2 = vessels_per_train // 2
            total_vessels_s2 = total_trains * vessels_per_train_s2
            total_elements_s2 = total_vessels_s2 * elements_per_vessel
            total_area_s2 = total_elements_s2 * membrane.area if membrane else 0
            st.markdown(
                f"- **{n_racks} Racks** × **{trains_per_rack} Trains/rack** = **{total_trains} parallel trains**  \n"
                f"- **Stage 1:** {vessels_per_train} vessels/train × {elements_per_vessel} elements = "
                f"{total_elements_s1} elements ({total_area_s1:.0f} m²)  \n"
                f"- **Stage 2:** {vessels_per_train_s2} vessels/train × {elements_per_vessel} elements = "
                f"{total_elements_s2} elements ({total_area_s2:.0f} m²)  \n"
                f"- **Total:** {total_elements_s1 + total_elements_s2} elements ({total_area_s1 + total_area_s2:.0f} m²)  \n"
                f"- **Feed pressure:** {feed_p:.1f} bar  \n"
                f"- **ERD:** {_ERD_LABELS.get(erd, erd).upper()} ({erd_eff:.0%})"
            )
        else:
            st.markdown(
                f"- **{n_racks} Racks** × **{trains_per_rack} Trains/rack** = **{total_trains} parallel trains**  \n"
                f"- **Single Stage:** {vessels_per_train} vessels/train × {elements_per_vessel} elements = "
                f"{total_elements_s1} elements ({total_area_s1:.0f} m²)  \n"
                f"- **Feed pressure:** {feed_p:.1f} bar  \n"
                f"- **ERD:** {_ERD_LABELS.get(erd, erd).upper()} ({erd_eff:.0%})"
            )
        
        # 2nd Pass info
        if enable_two_pass:
            tp_total_vessels = tp_n_trains * tp_vessels_per_train
            tp_total_elements = tp_total_vessels * tp_elements
            tp_total_area = tp_total_elements * membrane.area if membrane else 0
            feed_src = "Permeate" if tp_feed_source == FEED_SOURCE_PERMEATE else "Brine"
            st.markdown(
                f"- **2nd Pass RO:** {tp_n_trains} trains × {tp_vessels_per_train} vessels/train × {tp_elements} elements = "
                f"{tp_total_elements} elements ({tp_total_area:.0f} m²)  \n"
                f"  Feed: Combined 1st-pass {feed_src}  |  Pressure: {tp_p2:.1f} bar"
            )
        st.divider()

    # Feed vs product quality
    c1,c2,c3,c4,c5,c6 = st.columns(6)
    with c1: kpi_card("Feed flow",      f"{kpi.feed_flow_m3h:.0f}",    "m3/h")
    with c2: kpi_card("Product flow",   f"{kpi.product_flow_m3h:.1f}", "m3/h")
    with c3: kpi_card("Recovery",       f"{kpi.overall_recovery_pct:.1f}", "%")
    with c4: kpi_card("RO recovery",    f"{kpi.ro_recovery_pct:.1f}",  "%")
    with c5: kpi_card("Feed TDS",       f"{kpi.feed_tds_mg_L:.0f}",   "mg/L")
    with c6: kpi_card("Product TDS",    f"{kpi.product_tds_mg_L:.0f}","mg/L")

    st.divider()
    c1,c2,c3,c4 = st.columns(4)
    with c1: kpi_card("Total SEC",      f"{kpi.total_sec_kwh_m3:.3f}","kWh/m3")
    with c2: kpi_card("Energy / day",   f"{kpi.total_energy_kwh_per_day:.0f}","kWh/d")
    with c3: kpi_card("Chem cost",      f"{kpi.total_chemical_cost_eur_per_day:.0f}","EUR/day")
    with c4: kpi_card("Sludge",         f"{kpi.total_sludge_m3_per_day:.2f}","m3/day")
    bal = result.get("water_balance") or {}
    if bal:
        st.caption(
            f"Water balance: feed {bal['feed_m3h']:.2f} = product {bal['product_m3h']:.2f}"
            f" + sludge {bal['sludge_m3h']:.2f} + backwash {bal['backwash_m3h']:.2f}"
            f" + UF reject {bal['uf_reject_m3h']:.2f} + RO concentrate {bal['ro_concentrate_m3h']:.2f}"
            f" m3/h  (closure {bal['closure_error_m3h']:+.3f})"
        )

    # COD/BOD panel
    st.divider()
    st.markdown("**Organic Load**")
    c1,c2,c3,c4 = st.columns(4)
    with c1: kpi_card("Feed COD",  f"{cod_mg_L:.1f}", "mg/L")
    with c2: kpi_card("Feed BOD",  f"{bod_mg_L:.1f}", "mg/L")
    with c3: kpi_card("BOD:COD",   f"{bod_mg_L/cod_mg_L:.2f}" if cod_mg_L>0 else "--", "ratio")
    bio_res = result.get("bio_treatment")
    cod_eff_val = "--"
    if bio_res and bio_res.enabled and bio_res.biokinetics:
        cod_eff_val = f"{bio_res.biokinetics.cod_effluent_mg_L:.1f}"
    with c4: kpi_card("COD after bio", cod_eff_val, "mg/L")

    st.divider()
    c1,c2,c3,c4 = st.columns(4)
    with c1: kpi_card("SDI before RO", f"{kpi.sdi_before_ro or '--'}","")
    with c2: kpi_card("Equipment",     f"{kpi.total_equipment_count}","units")
    with c3: kpi_card("Critical (N+1)",f"{kpi.critical_equipment_count}","units")
    with c4: kpi_card("Warnings",      f"{len(kpi.warnings)}","")

    if kpi.warnings:
        st.divider()
        for w in kpi.warnings[:5]: warn(w)
        if len(kpi.warnings)>5:
            st.caption(f"...+{len(kpi.warnings)-5} more -- see Warnings tab")


# ──────────────────────────────────────────────────────────────────────────────
# TAB 1 -- RO CONFIGURATION
# ──────────────────────────────────────────────────────────────────────────────
with tabs[1]:
    st.subheader("RO System Configuration")

    # Membrane card
    if membrane:
        c1,c2 = st.columns([1,2])
        with c1:
            spec = membrane.spec_summary()
            st.markdown(f"### {membrane.name}")
            st.markdown(f"**Brand:** {spec['Brand']}")
            st.markdown(f"**Application:** {spec['Application']}")
            st.markdown(f"**Salt rejection:** {spec['Salt rejection (%)']}%")
            st.markdown(f"**Active area:** {spec.get('Active area (m', 'N/A')} m2")
            st.markdown(f"**Typical flux:** {spec['Typical flux (LMH)']} LMH")
            st.markdown(f"**Max pressure:** {spec['Max pressure (bar)']} bar")
        with c2:
            # Compare all models for this brand/application
            others = [m for m in ALL_MEMBRANES.values()
                      if m.brand == mem_brand and m.application == mem_app]
            if others:
                cmp = pd.DataFrame([{
                    "Model": m.name,
                    "Area (m2)": m.area,
                    "Rejection (%)": m.salt_rejection_pct,
                    "Typ. flux (LMH)": m.typical_flux_lmh,
                    "Max P (bar)": m.max_pressure,
                    "Notes": m.notes,
                } for m in others])
                st.markdown("**All models -- this brand & application**")
                st.dataframe(cmp, use_container_width=True, hide_index=True)

    st.divider()

    # Auto-configuration proposals
    if ro_config_mode == "Auto-propose" and auto_proposals:
        st.markdown("### Auto-Configuration Proposals")
        st.caption(f"Feed: {feed_tds:.0f} mg/L TDS, {feed_flow:.0f} m3/h, "
                   f"target recovery: {target_recovery:.0f}%")

        prop_rows = []
        for i, p in enumerate(auto_proposals):
            prop_rows.append({
                "Rank":         f"{'*' if i==0 else i+1}",
                "Array":        p.array_string,
                "Recovery (%)": p.estimated_recovery_pct,
                "Flux (LMH)":   p.estimated_flux_lmh,
                "Feed P (bar)": p.estimated_feed_pressure_bar,
                "Perm. TDS (mg/L)": p.estimated_permeate_tds_mg_L,
                "SEC (kWh/m3)": p.estimated_sec_kwh_m3,
                "CF":           p.concentration_factor,
                "Notes":        "; ".join(p.notes) if p.notes else "OK",
            })
        st.dataframe(pd.DataFrame(prop_rows), use_container_width=True, hide_index=True)

        best = auto_proposals[0]
        st.success(
            f"Recommended array: {best.array_string} -- "
            f"Recovery {best.estimated_recovery_pct}%  |  "
            f"Flux {best.estimated_flux_lmh} LMH  |  "
            f"SEC {best.estimated_sec_kwh_m3} kWh/m3"
        )

        # Req 2: explicit Pass-1 recommendation breakdown.
        st.markdown("#### Recommended Pass-1 configuration")
        df_table([
            {"Item": "Membrane brand / model", "Value": str(mem_model)},
            {"Item": "Number of HP pumps", "Value": 1},
            {"Item": "Number of RO racks", "Value": 1},
            {"Item": "Trains per rack", "Value": 1},
            {"Item": "Vessels per train", "Value": best.s1_vessels},
            {"Item": "Membranes per vessel", "Value": best.s1_elements},
            {"Item": "Feed pressure (bar)", "Value": best.estimated_feed_pressure_bar},
        ], "Automatic recommendation (Pass 1 only -- no 2nd pass in Automatic mode)")
    else:
        st.markdown("### Manual Configuration")
        c1,c2,c3,c4 = st.columns(4)
        with c1: st.metric("Stage 1 vessels", s1v)
        with c2: st.metric("Stage 1 elements/vessel", s1e)
        with c3: st.metric("Stage 2 vessels", s2v)
        with c4: st.metric("Stage 2 elements/vessel", s2e)

    st.divider()
    st.markdown("### RO Simulation Results")
    ro = result.get("ro_result")
    if ro:
        # Stage 1
        s1 = ro.get("stage1", {})
        st.markdown("**Stage 1**")
        c1,c2,c3,c4 = st.columns(4)
        with c1: st.metric("Permeate flow", f"{s1.get('permeate_flow',0):.2f} m3/h")
        with c2: st.metric("Concentrate flow", f"{s1.get('concentrate_flow',0):.2f} m3/h")
        with c3: st.metric("Conc pressure", f"{s1.get('conc_pressure',0):.2f} bar")
        with c4: st.metric("DP total", f"{s1.get('dp_total',0):.2f} bar")

        # Stage 2
        s2 = ro.get("stage2", {})
        if s2:
            st.markdown("**Stage 2**")
            c1,c2,c3,c4 = st.columns(4)
            with c1: st.metric("Permeate flow", f"{s2.get('permeate_flow',0):.2f} m3/h")
            with c2: st.metric("Concentrate flow", f"{s2.get('concentrate_flow',0):.2f} m3/h")
            with c3: st.metric("Conc pressure", f"{s2.get('conc_pressure',0):.2f} bar")
            with c4: st.metric("DP total", f"{s2.get('dp_total',0):.2f} bar")

        # Overall
        st.markdown("**Overall**")
        c1,c2,c3 = st.columns(3)
        with c1: st.metric("Total permeate", f"{ro.get('total_permeate_flow',0):.2f} m3/h")
        with c2: st.metric("Recovery", f"{ro.get('recovery',0):.2f}%")
        with c3: st.metric("Specific energy", f"{ro.get('specific_energy',0):.3f} kWh/m3")

        if ro.get("warnings"):
            st.divider()
            for w in ro["warnings"]:
                warn(w)


# ──────────────────────────────────────────────────────────────────────────────
# TAB 2 -- PRODUCT TARGET
# ──────────────────────────────────────────────────────────────────────────────
with tabs[2]:
    st.subheader("Product Water Quality Targets")
    st.caption("Compare simulated product water against selected standard.")

    standards = list_standards()
    std_name = st.selectbox("Target standard", standards, index=0)
    std = get_standard(std_name)

    product = result.get("product_water")
    if product:
        compliance = check_compliance(product, std)
        if compliance["pass"]:
            st.success(f"Product water **PASSES** {std_name}")
        else:
            st.error(f"Product water **FAILS** {std_name}")

        df_table(compliance["details"], f"Compliance vs {std_name}")

    st.divider()
    st.markdown("### Recommended treatment train for this standard")
    feed_wa = WaterAnalysis(
        temp_C=temp_C, pH=feed_pH, ions=dict(feed_ions), complete=True,
        turbidity_ntu=turbidity, cod_mg_L=cod_mg_L, bod_mg_L=bod_mg_L,
    )
    rec = recommend_train(feed_wa, std_name)
    if rec:
        # Convert TrainRecommendation to displayable format
        rec_dict = {
            "Standard": rec.standard,
            "Feed TDS (mg/L)": rec.feed_tds,
            "Target TDS (mg/L)": rec.target_tds,
            "Screening": rec.enable_screening,
            "Coagulation": rec.enable_coagulation,
            "Clarification": rec.enable_clarification,
            "pH pre-adjust": rec.enable_pH_pre,
            "Biological": rec.enable_bio,
            "Bio mode": rec.bio_mode,
            "Media filter": rec.enable_media_filter,
            "Pressure filter": rec.enable_pressure_filter,
            "Activated carbon": rec.enable_af_filter,
            "UF/MF": rec.enable_uf_mf,
            "UV pre": rec.enable_uv_pre,
            "RO": rec.enable_ro,
            "RO application": rec.ro_application,
            "CIP": rec.enable_cip,
            "Remineralisation": rec.enable_remin,
            "pH post": rec.enable_pH_post,
            "Chlorination": rec.enable_chlorination,
            "UV post": rec.enable_uv_post,
            "Rec. feed pressure (bar)": rec.recommended_feed_pressure_bar,
        }
        df_table([{"Parameter": k, "Value": v} for k, v in rec_dict.items()], "Recommended train configuration")
        if rec.reasoning:
            st.markdown("**Reasoning:**")
            for r in rec.reasoning:
                st.markdown(f"- {r}")
        if rec.warnings:
            st.markdown("**Warnings:**")
            for w in rec.warnings:
                warn(w)


# ──────────────────────────────────────────────────────────────────────────────
# TAB 3 -- WATER QUALITY
# ──────────────────────────────────────────────────────────────────────────────
with tabs[3]:
    st.subheader("Water Quality Profiles")

    streams = [
        ("Feed", result.get("feed_water")),
        ("After Pretreatment", result.get("pretreatment_water")),
        ("After Biological", result.get("bio_water")),
        ("After Filtration", result.get("filtration_water")),
        ("RO Feed", result.get("ro_feed_water")),
        ("RO Permeate", result.get("ro_permeate_water")),
        ("Product", result.get("product_water")),
        ("RO Concentrate", result.get("ro_concentrate_water")),
    ]

    for name, water in streams:
        if water is None:
            continue
        with st.expander(f"{name} (TDS: {water.get_TDS():.0f} mg/L, pH: {water.pH:.2f})"):
            ions = water.ions
            if ions:
                df = pd.DataFrame({
                    "Ion": list(ions.keys()),
                    "Conc. (mg/L)": list(ions.values()),
                })
                st.dataframe(df, use_container_width=True, hide_index=True)
            
            # Non-ionic
            ni = {}
            if water.turbidity_ntu: ni["Turbidity (NTU)"] = water.turbidity_ntu
            if water.tss_mg_L: ni["TSS (mg/L)"] = water.tss_mg_L
            if water.toc_mg_L: ni["TOC (mg/L)"] = water.toc_mg_L
            if water.cod_mg_L: ni["COD (mg/L)"] = water.cod_mg_L
            if water.bod_mg_L: ni["BOD (mg/L)"] = water.bod_mg_L
            if water.sdi is not None: ni["SDI"] = water.sdi
            if ni:
                st.markdown("**Non-ionic**")
                st.json(ni)


# ──────────────────────────────────────────────────────────────────────────────
# TAB 4 -- CHEMICALS
# ──────────────────────────────────────────────────────────────────────────────
with tabs[4]:
    st.subheader("Chemical Dosing Summary")

    chem = result.get("chemical_dosing", {})
    if chem:
        for section, doses in chem.items():
            if not doses:
                continue
            st.markdown(f"### {section}")
            rows = []
            for d in doses:
                rows.append({
                    "Chemical": d.get("chemical", ""),
                    "Dose (mg/L)": d.get("dose_mg_L", 0),
                    "Flow (kg/h)": d.get("flow_kg_h", 0),
                    "Daily (kg/d)": d.get("daily_kg", 0),
                    "Annual (t/yr)": d.get("annual_t", 0),
                    "Unit cost (EUR/t)": d.get("unit_cost_eur_t", 0),
                    "Cost (EUR/d)": d.get("cost_eur_d", 0),
                    "Cost (EUR/m3)": d.get("cost_eur_m3", 0),
                })
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    else:
        st.info("No chemical dosing data available.")


# ──────────────────────────────────────────────────────────────────────────────
# TAB 5 -- EQUIPMENT
# ──────────────────────────────────────────────────────────────────────────────
with tabs[5]:
    st.subheader("Equipment List")

    equip = result.get("equipment", {})
    if equip:
        for cat, items in equip.items():
            if not items:
                continue
            st.markdown(f"### {cat}")
            rows = []
            for it in items:
                rows.append({
                    "Equipment": it.get("name", ""),
                    "Type": it.get("type", ""),
                    "Duty": it.get("duty", ""),
                    "Standby": it.get("standby", ""),
                    "Power (kW)": it.get("power_kW", 0),
                    "Qty": it.get("qty", 1),
                })
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    else:
        st.info("No equipment data available.")


# ──────────────────────────────────────────────────────────────────────────────
# TAB 6 -- BIOLOGICAL
# ──────────────────────────────────────────────────────────────────────────────
with tabs[6]:
    st.subheader("Biological Treatment Results")

    bio = result.get("bio_treatment")
    if bio and bio.enabled:
        st.markdown(f"**Mode:** {bio.mode}")
        if bio.biokinetics:
            bk = bio.biokinetics
            c1,c2,c3,c4 = st.columns(4)
            with c1: st.metric("COD in", f"{bk.cod_influent_mg_L:.0f} mg/L")
            with c2: st.metric("COD out", f"{bk.cod_effluent_mg_L:.1f} mg/L")
            with c3: st.metric("Removal", f"{bk.cod_removal_pct:.1f}%")
            with c4: st.metric("Sludge yield", f"{bk.sludge_kg_d:.1f} kg/d")
            
            st.markdown("**Biokinetic parameters**")
            df_table([{"Parameter": k, "Value": v} for k, v in bk.__dict__.items()])
    else:
        st.info("Biological treatment not enabled.")


# ──────────────────────────────────────────────────────────────────────────────
# TAB 7 -- CIP
# ──────────────────────────────────────────────────────────────────────────────
with tabs[7]:
    st.subheader("Cleaning-in-Place (CIP)")

    cip = result.get("cip")
    if cip:
        st.markdown(f"**Enabled:** {'Yes' if cip.enabled else 'No'}")
        if cip.protocols:
            st.markdown("**Protocols included:**")
            for p in cip.protocols:
                st.markdown(f"- {p.protocol.name} ({p.protocol.chemical})")
        
        if cip.chemical_inventory and cip.chemical_inventory.doses:
            st.markdown("**Chemical consumption per CIP cycle**")
            df_table(cip.chemical_inventory.to_table())
        if cip.warnings:
            st.markdown("**Warnings:**")
            for w in cip.warnings:
                warn(w)
    else:
        st.info("CIP not enabled.")


# ──────────────────────────────────────────────────────────────────────────────
# TAB 8 -- WARNINGS
# ──────────────────────────────────────────────────────────────────────────────
with tabs[8]:
    st.subheader("All Warnings & Advisories")

    all_warnings = []
    # Input validation
    all_warnings.extend(validate_extreme_values(feed_ions, feed_flow, temp_C))
    # KPI warnings
    if kpi.warnings:
        all_warnings.extend(kpi.warnings)
    # RO validation
    if ro_validation and ro_validation.warnings:
        all_warnings.extend([str(w) for w in ro_validation.warnings])
    if ro_validation and ro_validation.errors:
        all_warnings.extend([str(e) for e in ro_validation.errors])

    if all_warnings:
        for i, w in enumerate(all_warnings, 1):
            st.markdown(f"{i}. {w}")
    else:
        st.success("No warnings -- all checks passed.")


# ──────────────────────────────────────────────────────────────────────────────
# TAB 9 -- PDF
# ──────────────────────────────────────────────────────────────────────────────
with tabs[9]:
    st.subheader("PDF Report Export")

    if ro_validation is not None and not ro_validation.ok:
        st.error("Cannot export PDF: RO design has blocking validation errors.")
        st.caption("Resolve all errors in the Warnings tab before exporting.")
    else:
        if st.button("Generate PDF Report", type="primary"):
            with st.spinner("Generating PDF..."):
                try:
                    from pdf_report import generate_pdf
                    pdf_bytes = generate_pdf(
                        result, feed_ions, feed_pH, temp_C, feed_flow,
                        source_type, mem_model, s1v, s1e, s2v, s2e,
                        feed_p, erd, erd_eff, n_trains,
                        enable_two_pass, tp_feed_source, tp_p2, tp_s2v, tp_s2e,
                    )
                    st.download_button(
                        "Download PDF",
                        data=pdf_bytes,
                        file_name=f"WTP_Design_{source_type.replace(' ', '_')}.pdf",
                        mime="application/pdf",
                    )
                    st.success("PDF generated successfully!")
                except Exception as e:
                    st.error(f"PDF generation failed: {e}")
                    st.exception(e)
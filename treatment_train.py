"""
treatment_train.py
------------------
Master orchestrator. Instantiates and runs all selected modules in
sequence, passes WaterAnalysis from one to the next, and returns a
single result dict consumed by the Streamlit UI and KPI builder.

Features:
  - Full pretreatment (screening, coagulation, clarification, pH)
  - Biological treatment (MBR/MMBR with full kinetics)
  - Filtration (media, pressure, AF, UF/MF, UV)
  - Single-pass and two-pass RO (optional)
  - EDI for ultrapure water (optional)
  - CIP and post-treatment
"""

import sys
import os
import math
from dataclasses import dataclass, field
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'core'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'modules'))

# Core
from core.chemical_dosing import ChemicalInventory, estimate_antiscalant_dose, dose_chemical
from core.equipment_sizing import EquipmentSchedule
from core.ro_equipment import build_ro_equipment
from core.ro_package import ROPass, simulate_pass
from core.kpi_report import build_kpi_report, KPIReport
from core.process_guidance import suggest_front_end

# Modules
from modules.pretreatment import (
    PretreatmentConfig, run_pretreatment,
)
from modules.bio_treatment import (
    MBRConfig, run_bio_treatment,
)
from modules.filtration import (
    FiltrationConfig, run_filtration,
)
from modules.cip_module import (
    CIPConfig, run_cip,
)
from modules.post_treatment import (
    PostTreatmentConfig, run_post_treatment,
)

# Optional modules - use try/except to avoid import errors
try:
    from modules.two_pass_ro import (
        TwoPassROConfig, run_two_pass_ro, run_second_pass,
    )
    TWO_PASS_AVAILABLE = True
except ImportError:
    TWO_PASS_AVAILABLE = False
    # Create placeholder if module not available
    class TwoPassROConfig:
        enabled: bool = False
    def run_two_pass_ro(*args, **kwargs):
        class Dummy:
            enabled = False
            warnings = ["Two-pass RO module not installed"]
        return Dummy()
    def run_second_pass(*args, **kwargs):
        class Dummy:
            enabled = False
            warnings = ["Two-pass RO module not installed"]
        return Dummy()

try:
    from modules.edi import EDIConfig, run_edi
    EDI_AVAILABLE = True
except ImportError:
    EDI_AVAILABLE = False
    class EDIConfig:
        enabled: bool = False
    def run_edi(*args, **kwargs):
        class Dummy:
            enabled = False
            warnings = ["EDI module not installed"]
        return Dummy()

# Existing RO engine
from RO_System import ROSystem
from membrane import MembraneElement
from Water_Chemistry import WaterAnalysis


# ---------------------------------------------------------------------------
# Default membrane (can be overridden via TrainConfig)
# ---------------------------------------------------------------------------

DEFAULT_MEMBRANE = MembraneElement(
    name="Generic_SWRO_8040",
    A_ref=3.5e-12,      # m/s/Pa
    B_ref=3.0e-8,       # m/s
    T_ref=25.0,
    area=40.9,          # m²
    max_pressure=83.0,
    max_flux=20.0,
    max_dp=1.0,
    min_brine_flow=15.0,
)


# ---------------------------------------------------------------------------
# Train configuration
# ---------------------------------------------------------------------------

@dataclass
class ROConfig:
    """Thin wrapper for the existing ROSystem parameters."""
    membrane: object = None         # MembraneElement; None → use default
    stage1_vessels: int = 6
    stage1_elements: int = 6
    stage2_vessels: int = 4
    stage2_elements: int = 6
    feed_pressure_bar: float = 55.0
    erd_type: str = "px"            # "none" | "turbo" | "px"
    erd_efficiency: float = 0.95
    pump_efficiency: float = 0.85
    n_trains: int = 1               # parallel identical first-pass trains (RO package)
    n_racks: int = 1
    trains_per_rack: int = 1


@dataclass
class TrainConfig:
    # ── Module enable / disable ──────────────────────────────────────────
    enable_pretreatment: bool = True
    enable_bio:          bool = False
    enable_filtration:   bool = True
    enable_ro:           bool = True
    enable_cip:          bool = True
    enable_post:         bool = True

    # ── New advanced features (optional) ─────────────────────────────────
    enable_two_pass_ro:  bool = False        # legacy two-pass module
    enable_second_pass:  bool = False        # 2nd-pass RO package (series stages, ro_package)
    enable_edi:          bool = False

    # ── Module configurations ────────────────────────────────────────────
    pretreatment: PretreatmentConfig = field(default_factory=PretreatmentConfig)
    bio:          MBRConfig          = field(default_factory=MBRConfig)
    filtration:   FiltrationConfig   = field(default_factory=FiltrationConfig)
    ro:           ROConfig           = field(default_factory=ROConfig)
    two_pass_ro:  TwoPassROConfig    = field(default_factory=TwoPassROConfig)
    second_pass:  object = field(default_factory=lambda: ROPass(
        series=True, n_racks=2, n_per_rack=2, vessels_per=64, elements_per_vessel=6,
        feed_pressure_bar=15.0, pump_efficiency=0.85, tag_prefix="RO2", label="2nd pass"))
    edi:          EDIConfig          = field(default_factory=EDIConfig)
    cip:          CIPConfig          = field(default_factory=CIPConfig)
    post:         PostTreatmentConfig= field(default_factory=PostTreatmentConfig)

    # ── Live parametric overrides (set by Streamlit sliders) ─────────────
    feed_flow_m3h:  float = 100.0
    temp_C:         float = 25.0    # applied to RO membrane + bio kinetics

    # ── Redundancy strategy (applied to all critical equipment) ──────────
    redundancy_strategy: str = "n+1"  # "n", "n+1", "2n", "n+1_per_bank"


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def _validate_feed_water(feed_water: WaterAnalysis, flow_m3h: float) -> list:
    """Validate feed water and return warnings for extreme conditions."""
    warnings = []
    tds = feed_water.get_TDS()

    if tds > 70000:
        warnings.append(f"❌ CRITICAL: TDS {tds:.0f} mg/L exceeds practical RO limit")
    elif tds > 50000:
        warnings.append(f"⚠️ EXTREME: TDS = {tds:.0f} mg/L - validate membrane selection")
    elif tds > 45000:
        warnings.append(f"⚠️ High salinity: {tds:.0f} mg/L TDS")

    if flow_m3h > 5000:
        warnings.append(f"⚠️ Large flow: {flow_m3h:.0f} m³/h - consider multiple trains")

    if feed_water.ions.get('SiO2', 0) > 150:
        warnings.append(f"⚠️ High silica: {feed_water.ions['SiO2']:.0f} mg/L - scaling risk")

    if feed_water.temp_C > 35:
        warnings.append(f"⚠️ High temperature: {feed_water.temp_C}°C reduces membrane life")
    elif feed_water.temp_C < 5:
        warnings.append(f"⚠️ Low temperature: {feed_water.temp_C}°C increases energy use")

    return warnings


# ---------------------------------------------------------------------------
# Treatment Train
# ---------------------------------------------------------------------------


def _ro_concentrate_m3h(result: dict) -> float:
    """Final brine leaving the plant, including a second pass when one ran."""
    reject = 0.0
    ro = result.get("ro_result")
    if ro:
        reject += float(ro.get("stage2", {}).get("concentrate_flow", 0.0) or 0.0)
    tp = result.get("two_pass_ro")
    if tp and getattr(tp, "enabled", False):
        info1 = getattr(tp, "first_pass", None) or {}
        info2 = getattr(tp, "second_pass", None) or {}
        source = (getattr(tp, "feed_source", "") or "").lower()
        if source == "concentrate":
            reject += float(info2.get("concentrate_flow", 0.0) or 0.0)
        else:
            reject += float(info1.get("concentrate_flow", 0.0) or 0.0)
            reject += float(info2.get("concentrate_flow", 0.0) or 0.0)
    sp = result.get("second_pass")
    if isinstance(sp, dict):
        reject += float(sp.get("concentrate_flow_m3h", 0.0) or 0.0)
    return reject


def _plant_balance(feed_m3h: float, product_m3h: float, losses: dict, result: dict) -> dict:
    """feed = product + sludge + backwash + UF reject + RO concentrate."""
    parts = dict(losses)
    parts["ro_concentrate_m3h"] = _ro_concentrate_m3h(result)
    sludge = parts["pretreatment_sludge_m3h"] + parts["bio_sludge_m3h"]
    accounted = product_m3h + sum(parts.values())
    error = feed_m3h - accounted
    return {
        "feed_m3h": feed_m3h,
        "product_m3h": product_m3h,
        "pretreatment_sludge_m3h": parts["pretreatment_sludge_m3h"],
        "bio_sludge_m3h": parts["bio_sludge_m3h"],
        "sludge_m3h": sludge,
        "backwash_m3h": parts["backwash_m3h"],
        "uf_reject_m3h": parts["uf_reject_m3h"],
        "ro_concentrate_m3h": parts["ro_concentrate_m3h"],
        "accounted_m3h": accounted,
        "closure_error_m3h": error,
        "closed": abs(error) <= max(0.05, 0.002 * feed_m3h),
    }


class TreatmentTrain:

    def __init__(self, cfg: TrainConfig):
        self.cfg = cfg
        self.redundancy_strategy = cfg.redundancy_strategy

    def run(self, feed_water) -> dict:
        cfg = self.cfg
        flow = cfg.feed_flow_m3h

        result = {
            'source_water':   feed_water,
            'feed_flow_m3h':  flow,
        }

        all_warnings = []
        current_water = feed_water
        current_flow = flow

        # Validate feed water
        validation_warnings = _validate_feed_water(feed_water, flow)
        all_warnings.extend(validation_warnings)
        result['validation_warnings'] = validation_warnings
        result['suggested_front_end'] = suggest_front_end(
            getattr(feed_water, "turbidity_ntu", 0.0) or 0.0,
            getattr(feed_water, "toc_mg_L", 0.0) or 0.0,
            feed_water.get_TDS() if hasattr(feed_water, "get_TDS") else 0.0,
        )

        # ── 1. PRETREATMENT ───────────────────────────────────────────────
        # Sludge water leaves with the clarifier; it does not continue downstream.
        losses = {
            "pretreatment_sludge_m3h": 0.0,
            "bio_sludge_m3h": 0.0,
            "backwash_m3h": 0.0,
            "uf_reject_m3h": 0.0,
            "ro_concentrate_m3h": 0.0,
        }
        if cfg.enable_pretreatment:
            pre_result = run_pretreatment(current_water, current_flow, cfg.pretreatment)
            result['pretreatment'] = pre_result
            if pre_result and pre_result.water_out:
                current_water = pre_result.water_out
                sludge_m3h = min(current_flow, float(pre_result.sludge_m3_per_day or 0.0) / 24.0)
                losses["pretreatment_sludge_m3h"] = sludge_m3h
                current_flow = current_flow - sludge_m3h
            all_warnings += pre_result.warnings if pre_result else []
        else:
            result['pretreatment'] = None

        # ── 2. BIOLOGICAL TREATMENT ──────────────────────────────────────
        if cfg.enable_bio:
            bio_result = run_bio_treatment(current_water, current_flow, cfg.bio, temp_C=cfg.temp_C)
            result['bio_treatment'] = bio_result
            if bio_result and bio_result.water_out:
                current_water = bio_result.water_out
                bk = getattr(bio_result, "biokinetics", None)
                sludge_m3d = float(getattr(bk, "sludge_volume_m3_per_day", 0.0) or 0.0)
                sludge_m3h = min(current_flow, sludge_m3d / 24.0)
                losses["bio_sludge_m3h"] = sludge_m3h
                current_flow = current_flow - sludge_m3h
            all_warnings += bio_result.warnings if bio_result else []
        else:
            result['bio_treatment'] = None

        # ── 3. FILTRATION ─────────────────────────────────────────────────
        if cfg.enable_filtration:
            filt_result = run_filtration(current_water, current_flow, cfg.filtration)
            result['filtration'] = filt_result
            if filt_result and filt_result.water_out:
                current_water = filt_result.water_out
                # Filtrate is already net of backwash and UF reject.
                losses["backwash_m3h"] = float(filt_result.kpis.get("backwash_flow_m3h", 0.0) or 0.0)
                losses["uf_reject_m3h"] = float(filt_result.kpis.get("uf_reject_m3h", 0.0) or 0.0)
                current_flow = float(filt_result.kpis.get("filtrate_flow_m3h", current_flow))
            all_warnings += filt_result.warnings if filt_result else []
        else:
            result['filtration'] = None

        # SDI warning
        sdi_before_ro = None
        if result.get('filtration') and result['filtration'].final_sdi:
            sdi_before_ro = result['filtration'].final_sdi
            if sdi_before_ro > 5:
                all_warnings.append(f"⚠️ SDI {sdi_before_ro:.1f} >5 - membranes will foul rapidly")

        # ── 4. ANTISCALANT DOSING ─────────────────────────────────────────
        antiscalant = None
        try:
            if hasattr(current_water, 'saturation_indices'):
                sat = current_water.saturation_indices()
                as_dose = estimate_antiscalant_dose(
                    sat.get('LSI', 0) or 0,
                    sat.get('CaSO4_sat', 0) or 0,
                    sat.get('SiO2_sat', 0) or 0,
                )
                antiscalant = dose_chemical("antiscalant", "RO feed antiscalant", as_dose, current_flow)
        except Exception:
            antiscalant = dose_chemical("antiscalant", "RO feed antiscalant", 3.0, current_flow)
        result['antiscalant_dose'] = antiscalant

        # ── 5. RO SYSTEM (Single Pass) ───────────────────────────────────
        if cfg.enable_ro:
            first_pass_feed_flow = float(current_flow)
            membrane = cfg.ro.membrane or DEFAULT_MEMBRANE
            ro_system = ROSystem(
                membrane=membrane,
                temp_C=cfg.temp_C,
                stage1_vessels=cfg.ro.stage1_vessels,
                stage1_elements=cfg.ro.stage1_elements,
                stage2_vessels=cfg.ro.stage2_vessels,
                stage2_elements=cfg.ro.stage2_elements,
                erd_type=cfg.ro.erd_type,
                erd_efficiency=cfg.ro.erd_efficiency,
                pump_efficiency=cfg.ro.pump_efficiency,
            )
            # RO package = N identical parallel trains. Size ONE train at the
            # per-train flow, then scale flows and equipment by the train count.
            n_trains = max(1, int(getattr(cfg.ro, 'n_trains', 1)))
            n_racks = max(1, int(getattr(cfg.ro, 'n_racks', 1)))
            trains_per_rack = max(1, int(getattr(cfg.ro, 'trains_per_rack', 1)))
            per_train_flow = current_flow / n_trains
            ro_result = ro_system.run(per_train_flow, cfg.ro.feed_pressure_bar, current_water)

            # Scale per-train flows up to plant level for reporting.
            if n_trains > 1:
                for _stg in ('stage1', 'stage2'):
                    _info = ro_result.get(_stg)
                    if isinstance(_info, dict):
                        for _k in ('permeate_flow', 'concentrate_flow'):
                            if _k in _info:
                                _info[_k] *= n_trains
                ro_result['total_permeate_flow'] *= n_trains
            ro_result['n_trains'] = n_trains

            # Size equipment by rack: each rack has one HP pump and ERD,
            # with its trains' vessels replicated across all racks.
            try:
                rack_feed_flow = first_pass_feed_flow / n_racks
                concentrate_per_rack = (
                    ro_result.get('stage2', {}).get('concentrate_flow', 0)
                    / max(1, n_trains) * trains_per_rack
                )
                ro_result['equipment'] = build_ro_equipment(
                    feed_flow_m3h=rack_feed_flow,
                    feed_pressure_bar=cfg.ro.feed_pressure_bar,
                    stage1_vessels=cfg.ro.stage1_vessels * trains_per_rack,
                    stage1_elements=cfg.ro.stage1_elements,
                    stage2_vessels=cfg.ro.stage2_vessels * trains_per_rack,
                    stage2_elements=cfg.ro.stage2_elements,
                    erd_type=cfg.ro.erd_type, pump_efficiency=cfg.ro.pump_efficiency,
                    redundancy_strategy=cfg.redundancy_strategy,
                    concentrate_flow_m3h=concentrate_per_rack,
                    n_trains=n_racks,
                )._items
            except Exception:
                ro_result['equipment'] = []
            result['ro_result'] = ro_result
            all_warnings += ro_result.get('warnings', [])
            current_water = ro_result['permeate']
            current_flow = ro_result['total_permeate_flow']
            result['product_flow_m3h'] = current_flow
            result['two_pass_ro'] = None
        else:
            result['ro_result'] = None

        # ── 5b. TWO-PASS RO (optional) ────────────────────────────────────
        if cfg.enable_two_pass_ro and TWO_PASS_AVAILABLE:
            ro_result = result.get('ro_result')
            if ro_result:
                permeate_flow = float(ro_result.get('total_permeate_flow', current_flow))
                concentrate_flow = float(
                    ro_result.get('stage2', {}).get('concentrate_flow', 0.0))
                two_pass_result = run_second_pass(
                    ro_result.get('permeate', current_water),
                    permeate_flow,
                    ro_result.get('concentrate2', current_water),
                    concentrate_flow,
                    first_pass_feed_flow,
                    cfg.two_pass_ro,
                    temp_C=cfg.temp_C,
                )
            else:
                two_pass_result = run_two_pass_ro(
                    current_water, current_flow, cfg.two_pass_ro, temp_C=cfg.temp_C)
            result['two_pass_ro'] = two_pass_result
            if two_pass_result and two_pass_result.enabled:
                # product_water is the correct final product for both topologies
                # (Pass-2 permeate when fed from permeate; Pass-1+Pass-2 blend
                #  when polishing the Pass-1 concentrate).
                if getattr(two_pass_result, 'product_water', None) is not None:
                    current_water = two_pass_result.product_water
                elif hasattr(two_pass_result, 'second_pass') and two_pass_result.second_pass:
                    current_water = two_pass_result.second_pass.get('permeate', current_water)
                current_flow = getattr(two_pass_result, 'total_permeate_flow_m3h', current_flow)
                result['product_flow_m3h'] = current_flow
                all_warnings += two_pass_result.warnings
        elif cfg.enable_two_pass_ro:
            all_warnings.append("Two-pass RO requested but module not available - using single pass")
            result['two_pass_ro'] = None

        # ── 5b2. SECOND-PASS RO PACKAGE (series stages, ro_package) ───────
        # Polishes the 1st-pass permeate through N' racks of M' series stages.
        if cfg.enable_second_pass and current_water is not None and result.get('ro_result'):
            try:
                res2 = simulate_pass(cfg.second_pass, current_flow, current_water, temp_C=cfg.temp_C)
                result['second_pass'] = res2
                current_water = res2['product_water']
                current_flow = res2['product_flow_m3h']
                result['product_flow_m3h'] = current_flow
                all_warnings += res2.get('warnings', [])
            except Exception as _e2:
                result['second_pass'] = None
                all_warnings.append(f"2nd pass error: {_e2}")
        else:
            result['second_pass'] = None

        # ── 5c. EDI (optional) ────────────────────────────────────────────
        if cfg.enable_edi and EDI_AVAILABLE:
            edi_result = run_edi(current_water, current_flow, cfg.edi)
            result['edi'] = edi_result
            if edi_result and edi_result.enabled:
                # Apply 98% ion removal for EDI
                edi_ions = {k: v * 0.02 for k, v in current_water.ions.items()}
                current_water = WaterAnalysis(temp_C=cfg.temp_C, pH=current_water.pH, ions=edi_ions, complete=False)
                all_warnings += edi_result.warnings
        elif cfg.enable_edi:
            all_warnings.append("EDI requested but module not available")
            result['edi'] = None
        else:
            result['edi'] = None

        # ── 6. CIP ────────────────────────────────────────────────────────
        if cfg.enable_cip:
            total_elements = (cfg.ro.stage1_vessels * cfg.ro.stage1_elements +
                              cfg.ro.stage2_vessels * cfg.ro.stage2_elements)
            membrane_area = (cfg.ro.membrane.area if cfg.ro.membrane else DEFAULT_MEMBRANE.area)
            cfg.cip.n_ro_elements = total_elements
            cfg.cip.element_area_m2 = membrane_area
            cfg.cip.n_trains = 1
            cfg.cip.product_flow_m3h = result.get('product_flow_m3h', current_flow)
            cfg.cip.operating_hours_per_year = 8400.0
            cip_result = run_cip(cfg.cip)
            result['cip'] = cip_result
            all_warnings += cip_result.warnings if cip_result else []
        else:
            result['cip'] = None

        # ── 7. POST-TREATMENT ─────────────────────────────────────────────
        if cfg.enable_post:
            post_result = run_post_treatment(current_water, current_flow, cfg.post)
            result['post_treatment'] = post_result
            if post_result and post_result.water_out:
                current_water = post_result.water_out
            all_warnings += post_result.warnings if post_result else []
        else:
            result['post_treatment'] = None

        # Final water. Product is whatever is still flowing after every waste.
        result['product_flow_m3h'] = current_flow
        result['final_water'] = current_water
        result['final_flow_m3h'] = current_flow
        result['all_warnings'] = list(dict.fromkeys(all_warnings))
        result['water_balance'] = _plant_balance(flow, current_flow, losses, result)
        kpi = build_kpi_report(result)
        result['kpi_report'] = kpi

        return result

    def _get_membrane_at_temp(self, membrane, temp_C):
        if membrane is None:
            membrane = DEFAULT_MEMBRANE
        return MembraneElement(
            name=membrane.name,
            A_ref=membrane.A_ref,
            B_ref=membrane.B_ref,
            T_ref=25.0,
            E_A=getattr(membrane, 'E_A', 25000),
            E_B=getattr(membrane, 'E_B', 22000),
            diameter=getattr(membrane, 'diameter', 8.0),
            area=membrane.area,
            max_pressure=membrane.max_pressure,
            max_flux=membrane.max_flux,
            max_dp=membrane.max_dp,
            min_brine_flow=membrane.min_brine_flow,
        )


# ---------------------------------------------------------------------------
# Quick simulation helper
# ---------------------------------------------------------------------------

def quick_simulation(feed_water, feed_flow_m3h, temp_C=25.0, enable_all=True):
    from core.membrane_db import recommend_membrane
    tds = feed_water.get_TDS()
    membranes = recommend_membrane(tds)
    membrane = membranes[0] if membranes else DEFAULT_MEMBRANE

    if tds > 15000:
        feed_pressure = 60.0
        erd_type = "px"
    elif tds > 3000:
        feed_pressure = 18.0
        erd_type = "turbo"
    else:
        feed_pressure = 12.0
        erd_type = "none"

    cfg = TrainConfig(
        feed_flow_m3h=feed_flow_m3h,
        temp_C=temp_C,
        enable_pretreatment=enable_all,
        enable_bio=False,
        enable_filtration=enable_all,
        enable_ro=True,
        enable_cip=enable_all,
        enable_post=enable_all,
        enable_two_pass_ro=False,
        enable_edi=False,
        ro=ROConfig(
            membrane=membrane,
            stage1_vessels=6,
            stage1_elements=7,
            stage2_vessels=3,
            stage2_elements=7,
            feed_pressure_bar=feed_pressure,
            erd_type=erd_type,
            erd_efficiency=0.95,
        ),
    )
    train = TreatmentTrain(cfg)
    return train.run(feed_water)


if __name__ == "__main__":
    from Water_Chemistry import WaterAnalysis
    seawater_ions = {
        'Na': 10700, 'Mg': 1280, 'Ca': 410, 'K': 390,
        'Cl': 19400, 'SO4': 2710, 'HCO3': 140, 'SiO2': 5
    }
    feed = WaterAnalysis(temp_C=25.0, pH=8.1, ions=seawater_ions)
    result = quick_simulation(feed, 1000.0)
    kpi = result['kpi_report']
    print(f"Product flow: {kpi.product_flow_m3h:.1f} m³/h")
    print(f"Product TDS: {kpi.product_tds_mg_L:.0f} mg/L")
    print(f"Warnings: {len(kpi.warnings)}")
"""
RO_System.py
------------
Two-stage RO system with energy recovery.
"""

import sys, os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import math
from Water_Chemistry import WaterAnalysis
from RO_Stage import ROStage


# ── Energy-recovery-device catalogue ────────────────────────────────────────
# Two families:
#   • ISOBARIC   — direct pressure transfer to the feed (very high efficiency)
#   • TURBINE    — recover brine hydraulic energy to a shaft that assists the
#                  HP-pump motor (lower efficiency)
# 'turbo'/'turbocharger' additionally boosts the inter-stage pressure in a
# two-stage system. Typical device efficiencies (used as defaults; the user can
# override in the UI):
# ERD device families and per-device default efficiencies.
ERD_ISOBARIC = {"px", "dweer"}
ERD_TURBINE  = {"pelton", "francis", "turbocharger"}
ERD_DEFAULT_EFF = {
    "none":         0.0,
    "pelton":       0.85,   # Pelton-wheel turbine
    "francis":      0.88,   # Francis turbine
    "turbocharger": 0.80,   # hydraulic turbo booster
    "px":           0.96,   # isobaric pressure exchanger
    "dweer":        0.96,   # dual-work exchanger (isobaric)
}


def _normalise_erd(erd_type):
    """Normalise legacy / alias names to the canonical device key."""
    t = str(erd_type or "none").lower()
    if t == "turbo":
        t = "turbocharger"
    return t


class ROSystem:
    def __init__(self, membrane, temp_C=25.0,
                 stage1_vessels=6, stage1_elements=6,
                 stage2_vessels=4, stage2_elements=6,
                 erd_type='px', erd_efficiency=None,
                 pump_efficiency=0.85):
        """
        erd_type: 'none' | 'pelton' | 'francis' | 'turbocharger' | 'px' | 'dweer'
            (legacy 'turbo' is accepted as an alias for 'turbocharger').
        - turbine family (pelton/francis/turbocharger): recover brine energy to a
          shaft that offsets HP-pump power.
        - isobaric family (px/dweer): transfer brine pressure to the feed.
        - turbocharger also boosts inter-stage pressure in a two-stage system.
        erd_efficiency: None -> use the per-device default in ERD_DEFAULT_EFF.
        """
        self.membrane = membrane
        self.temp_C = temp_C
        self.stage1 = ROStage(membrane, stage1_vessels, stage1_elements, temp_C)
        self.stage2 = ROStage(membrane, stage2_vessels, stage2_elements, temp_C)
        self.erd_type = _normalise_erd(erd_type)
        # Per-device default efficiency unless explicitly provided.
        self.erd_eff = (ERD_DEFAULT_EFF.get(self.erd_type, 0.95)
                        if erd_efficiency is None else erd_efficiency)
        self.pump_eff = pump_efficiency

    def run(self, feed_flow, feed_pressure, feed_water):
        # Stage 1
        perm1, conc1, info1 = self.stage1.solve(feed_flow, feed_pressure, feed_water)

        # Interstage pressure is derived from the ACTUAL Stage-1 concentrate
        # outlet pressure — never an arbitrary fraction of the feed pressure.
        conc_pressure = info1['conc_pressure']
        pressure_warnings = []
        # A single-stage package (no Stage-2 vessels) cannot use an interstage
        # boost — its only ERD benefit is brine-energy recovery to the HP pump.
        single_stage = (self.stage2.num_vessels <= 0
                        or self.stage2.elements_per_vessel <= 0)
        if self.erd_type == 'turbocharger' and not single_stage:
            # A turbocharger converts Stage-1 concentrate hydraulic energy into
            # an interstage boost, lifting the brine back toward feed pressure.
            stage2_pressure = conc_pressure + self.erd_eff * max(0.0, feed_pressure - conc_pressure)
        else:
            # All other devices: Stage 2 runs on the Stage-1 concentrate outlet
            # pressure; the ERD recovers energy from the FINAL brine to the HP
            # pump (see below), not between stages.
            stage2_pressure = conc_pressure

        if stage2_pressure < 1.0:
            pressure_warnings.append(
                "Stage 2 interstage pressure is very low — an interstage booster pump is recommended")
            stage2_pressure = max(stage2_pressure, 1.0)

        # Stage 2 feed = concentrate from Stage 1
        # Stage 2 gets the concentrate flow from stage 1
        stage2_feed_flow = info1['concentrate_flow']

        # Run stage 2 with the concentrate from stage 1
        perm2, conc2, info2 = self.stage2.solve(stage2_feed_flow, stage2_pressure, conc1)

        # Overall totals
        total_permeate = info1['permeate_flow'] + info2['permeate_flow']
        recovery = (total_permeate / feed_flow) * 100 if feed_flow > 0 else 0.0

        # Blend permeates (flow-weighted average)
        blend_ions = {}
        for ion in feed_water.ions:
            mass1 = perm1.ions.get(ion, 0) * info1['permeate_flow']
            mass2 = perm2.ions.get(ion, 0) * info2['permeate_flow']
            blend_ions[ion] = (mass1 + mass2) / total_permeate if total_permeate > 0 else 0.0

        blend_water = WaterAnalysis(temp_C=self.temp_C, pH=6.5,
                                    ions=blend_ions, complete=False)

        # Energy consumption calculation
        Q_feed_m3s = feed_flow / 3600.0
        P_feed_Pa = feed_pressure * 1e5

        # High pressure pump power
        power_hp = (P_feed_Pa * Q_feed_m3s) / (self.pump_eff * 1000.0)

        # Interstage booster pays ONLY for pressure added above the concentrate's
        # existing pressure (a turbocharger supplies it mechanically -> no cost).
        if self.erd_type == 'turbocharger' and not single_stage:
            power_booster = 0.0
        else:
            boost_bar = max(0.0, stage2_pressure - conc_pressure)  # 0 in single stage
            Q_stage2_feed_m3s = stage2_feed_flow / 3600.0
            power_booster = (boost_bar * 1e5 * Q_stage2_feed_m3s) / (self.pump_eff * 1000.0)

        # Energy recovery from the FINAL brine, generalised to every ERD device.
        # Isobaric (px/dweer) and turbine (pelton/francis) always recover here.
        # A turbocharger recovers here ONLY in single-stage mode — in two-stage
        # mode it instead spends the brine energy on the interstage boost above
        # (kept as the legacy behaviour to avoid double counting).
        power_recovered = 0.0
        recovers_to_hp = (
            self.erd_type in ERD_ISOBARIC
            or self.erd_type in ("pelton", "francis")
            or (self.erd_type == "turbocharger" and single_stage)
        )
        if recovers_to_hp:
            Q_brine_m3s = info2['concentrate_flow'] / 3600.0
            P_brine_Pa = info2['conc_pressure'] * 1e5
            power_recovered = (P_brine_Pa * Q_brine_m3s * self.erd_eff) / 1000.0
            power_hp = max(0, power_hp - power_recovered)

        total_power = power_hp + power_booster
        specific_energy = total_power / total_permeate if total_permeate > 0 else 0.0

        # Scaling warnings (+ any interstage pressure warnings)
        warnings = self._check_scaling(conc1, conc2) + pressure_warnings

        result = {
            'stage1': info1,
            'stage2': info2,
            'permeate': blend_water,
            'concentrate1': conc1,
            'concentrate2': conc2,
            'total_permeate_flow': total_permeate,
            'recovery': recovery,
            'specific_energy': specific_energy,
            'stage2_feed_pressure': stage2_pressure,
            'warnings': warnings + info1.get('warnings', []) + info2.get('warnings', [])
        }
        return result

    def _check_scaling(self, conc1, conc2):
        warnings = []
        for label, water in [("Stage 1 concentrate", conc1), ("Stage 2 concentrate", conc2)]:
            try:
                sat = water.saturation_indices()
                lsi = sat.get('LSI')
                if lsi is not None and lsi > 0.5:
                    warnings.append(f"{label}: LSI = {lsi:.2f} (scaling risk)")

                caso4 = sat.get('CaSO4_sat')
                if caso4 is not None and caso4 > 100:
                    warnings.append(f"{label}: CaSO4 saturation = {caso4:.1f}% (scaling risk)")

                sio2 = sat.get('SiO2_sat')
                if sio2 is not None and sio2 > 100:
                    warnings.append(f"{label}: SiO2 saturation = {sio2:.1f}% (scaling risk)")
            except:
                pass
        return warnings
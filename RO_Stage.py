"""
RO_Stage.py
-----------
Simulates one RO stage with multiple parallel vessels,
each containing several membrane elements in series.
"""

import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import math
from Water_Chemistry import WaterAnalysis

class ROStage:
    """
    Simulates one RO stage with multiple parallel vessels,
    each containing several membrane elements in series.
    """
    def __init__(self, membrane, num_vessels, elements_per_vessel, temp_C=25.0):
        self.membrane = membrane
        self.num_vessels = num_vessels
        self.elements_per_vessel = elements_per_vessel
        self.temp_C = temp_C
        self.A = membrane.get_A(temp_C)      # m/s/Pa
        self.B = membrane.get_B(temp_C)      # m/s

        # NF (NF-1): nanofiltration is ion-selective, not a uniform-rejection RO.
        self._nf_mode = str(getattr(membrane, "application", "")).upper() == "NF"
        # Monovalent rejection anchored to the membrane's published NaCl spec
        # (so NF90 ≈ 0.97 differs from NF270 ≈ 0.70); divalents rejected ~20x
        # harder (passage = 5% of the monovalent passage).
        self._R_mono = max(0.0, min(0.995,
                            float(getattr(membrane, "salt_rejection_pct", 90.0)) / 100.0))

        # Channel height for mass transfer (typical 0.8 mm for 8-inch elements)
        self.channel_height = 0.0008  # m

    # Ion valence groups used for NF selectivity.
    _MONOVALENT_IONS = {"Na", "K", "Cl", "NO3", "Br", "F", "NH4", "HCO3", "I", "OH", "H"}
    _DIVALENT_IONS   = {"Ca", "Mg", "SO4", "CO3", "Ba", "Sr", "PO4"}

    def _ion_rejection(self, ion):
        """Observed per-ion rejection (0..1) for NF membranes."""
        passage_mono = 1.0 - self._R_mono
        if ion in self._DIVALENT_IONS:
            return 1.0 - passage_mono * 0.05      # divalents ~20x better rejected
        if ion in self._MONOVALENT_IONS:
            return self._R_mono
        return 1.0 - passage_mono * 0.4           # neutral/other (e.g. SiO2, B)

    def _calculate_k_ms(self, velocity_ms: float) -> float:
        """Calculate mass transfer coefficient."""
        # Water properties at given temperature
        mu = 1.002e-3 * (1.0 - 0.02 * (self.temp_C - 20))
        rho = 1000.0 - 0.02 * (self.temp_C - 20)
        D = 1.5e-9 * (self.temp_C + 273.15) / 298.15

        Re = rho * velocity_ms * self.channel_height / mu if mu > 0 else 0
        Sc = mu / (rho * D) if rho * D > 0 else 0

        if Re > 0 and Sc > 0:
            # Schock & Miquel correlation for spacer-filled channels
            Sh = 0.065 * (Re ** 0.875) * (Sc ** 0.333)
        else:
            Sh = 50

        k_ms = Sh * D / self.channel_height if self.channel_height > 0 else 3e-5
        return min(k_ms, 1e-4)

    def solve(self, feed_flow_m3h, feed_pressure_bar, feed_water):
        """
        Solve RO stage with proper pressure drop calculation.
        """
        warnings = []

        if feed_flow_m3h <= 0:
            empty_ions = {k: 0.0 for k in feed_water.ions}
            return (WaterAnalysis(temp_C=self.temp_C, pH=feed_water.pH, ions=empty_ions, complete=False),
                    WaterAnalysis(temp_C=self.temp_C, pH=feed_water.pH, ions=empty_ions, complete=False),
                    {'permeate_flow': 0.0, 'concentrate_flow': 0.0, 'conc_pressure': 0.0,
                     'dp_total': 0.0, 'average_flux': 0.0, 'warnings': ["Zero feed flow"]})

        if self.num_vessels <= 0 or self.elements_per_vessel <= 0:
            # No-op stage (e.g. a single-stage design with stage-2 vessels = 0):
            # no permeate, the feed passes straight through as concentrate.
            zero_perm = WaterAnalysis(temp_C=self.temp_C, pH=feed_water.pH,
                                      ions={k: 0.0 for k in feed_water.ions}, complete=False)
            passthrough = WaterAnalysis(temp_C=self.temp_C, pH=feed_water.pH,
                                        ions=dict(feed_water.ions), complete=False)
            return (zero_perm, passthrough,
                    {'permeate_flow': 0.0, 'concentrate_flow': feed_flow_m3h,
                     'conc_pressure': feed_pressure_bar, 'dp_total': 0.0,
                     'average_flux': 0.0, 'warnings': []})

        # Flow per vessel
        Q_feed_per_vessel = feed_flow_m3h / self.num_vessels

        # Calculate velocity in feed channel
        element_diameter_m = self.membrane.diameter / 1000.0
        channel_area = self.channel_height * element_diameter_m
        velocity_ms = (Q_feed_per_vessel / 3600.0) / channel_area if channel_area > 0 else 0.2

        # Mass transfer coefficient
        k_ms = self._calculate_k_ms(velocity_ms)

        # Initial conditions
        Q_conc = Q_feed_per_vessel
        P = feed_pressure_bar * 1e5  # Pa

        # Mass flows (g/h)
        ion_keys = list(feed_water.ions.keys())
        conc_mass_flow = {ion: feed_water.ions[ion] * Q_feed_per_vessel for ion in ion_keys}

        total_permeate_flow_vessel = 0.0
        total_permeate_mass = {ion: 0.0 for ion in ion_keys}
        dp_total = 0.0

        # Process each element
        for elem_idx in range(self.elements_per_vessel):
            # Skip if flow is too low
            if Q_conc < 0.1:
                warnings.append(f"Element {elem_idx+1}: flow too low, stopping")
                break

            # Average concentration in this element
            conc_avg_mg_L = sum(conc_mass_flow.values()) / Q_conc if Q_conc > 0 else 0

            # Solve the coupled flux / concentration-polarisation equation
            #
            #     Jw = A · (P − π_wall(Jw)),   π_wall ∝ C_bulk · exp(Jw/k)
            #
            # π_wall rises monotonically with Jw, so the residual
            # f(Jw) = A·(P − π_wall(Jw)) − Jw is strictly DECREASING and has a
            # unique root. A bisection root-find is therefore guaranteed to
            # converge regardless of starting point. (The previous undamped
            # fixed-point iteration could oscillate and terminate on the
            # NDP≤0 branch — returning a non-physical flux=0 that depended on
            # the 15 LMH initial guess, producing recovery "cliffs" where a
            # 0.5 bar change collapsed recovery.)
            def _residual(flux_lmh_):
                Jw_ = flux_lmh_ / (3600.0 * 1000.0)
                CP_ = math.exp(Jw_ / k_ms) if Jw_ > 0 and k_ms > 0 else 1.0
                # Osmotic pressure at wall — van 't Hoff rule of thumb,
                # ~0.8 bar per 1000 mg/L at 25 C, temperature-corrected.
                C_wall_gpl_ = (conc_avg_mg_L * CP_) / 1000.0
                Pi_wall_ = 0.80 * C_wall_gpl_ * (self.temp_C + 273.15) / 298.15
                NDP_ = P - (Pi_wall_ * 1e5)
                return (self.A * NDP_) * 3600.0 * 1000.0 - flux_lmh_

            # If even zero-flux (CP=1, lowest possible osmotic) can't overcome
            # the osmotic pressure, no water permeates this element.
            if _residual(0.0) <= 0.0:
                flux_lmh = 0.0
            else:
                lo, hi = 0.0, float(self.membrane.max_flux)
                # f(lo) > 0 by the check above; ensure f(hi) <= 0 so a root is
                # bracketed (max_flux is the physical ceiling / clamp anyway).
                if _residual(hi) > 0.0:
                    flux_lmh = hi
                else:
                    for _ in range(60):           # 60 halvings → ~1e-18 tol
                        mid = 0.5 * (lo + hi)
                        if _residual(mid) > 0.0:
                            lo = mid
                        else:
                            hi = mid
                    flux_lmh = 0.5 * (lo + hi)

            flux_lmh = max(0, min(flux_lmh, self.membrane.max_flux))
            Jw = flux_lmh / (3600.0 * 1000.0)

            # Permeate flow (m³/h)
            element_area = self.membrane.area
            Q_perm_elem = Jw * element_area * 3600.0

            # Mass conservation: a single element can never permeate more water
            # than is flowing into it. Leave a small minimum concentrate flow so
            # the vessel never produces >100% recovery (previously Q_conc was
            # simply clamped to 0.01 AFTER subtraction, which let cumulative
            # permeate exceed the feed and reported recovery >100%, e.g. 318%).
            Q_min_conc = 0.01
            max_perm = max(0.0, Q_conc - Q_min_conc)
            if Q_perm_elem > max_perm:
                Q_perm_elem = max_perm
                Jw = Q_perm_elem / (element_area * 3600.0) if element_area > 0 else 0.0

            # Salt passage
            for ion in ion_keys:
                C_bulk = conc_mass_flow[ion] / Q_conc if Q_conc > 0 else 0
                CP = math.exp(Jw / k_ms) if Jw > 0 and k_ms > 0 else 1.0
                C_wall = C_bulk * CP

                if self._nf_mode:
                    # NF (NF-1): ion-selective. Real nanofiltration rejects
                    # divalent ions strongly but passes much of the monovalent
                    # load — unlike the uniform solution-diffusion B used for RO.
                    # Use an observed per-ion rejection anchored to the
                    # membrane's NaCl spec (monovalent) with divalents rejected
                    # ~20x harder.
                    C_perm = C_wall * (1.0 - self._ion_rejection(ion))
                elif Jw > 0:
                    C_perm = self.B * C_wall / (Jw + self.B)
                else:
                    C_perm = C_wall

                perm_mass = C_perm * Q_perm_elem
                total_permeate_mass[ion] += perm_mass
                conc_mass_flow[ion] -= perm_mass

            total_permeate_flow_vessel += Q_perm_elem
            Q_conc -= Q_perm_elem

            if Q_conc < 0.01:
                Q_conc = 0.01

            # Pressure drop - CORRECTED: much lower pressure drop
            # Typical pressure drop is 0.3-0.5 bar per element at nominal flow
            # Scale with flow rate: dP = dP_ref * (Q/Q_ref)^1.7
            Q_ref = 15.0  # m³/h reference flow per vessel
            dP_ref = 0.35  # bar per element at reference flow
            Q_avg = Q_conc + Q_perm_elem/2

            if Q_avg > 0:
                dp_elem = dP_ref * (Q_avg / Q_ref) ** 1.7
            else:
                dp_elem = 0
            dp_elem = min(dp_elem, 0.7)  # Cap at 0.7 bar per element
            dp_total += dp_elem
            P -= dp_elem * 1e5

            if P <= 0:
                warnings.append(f"Element {elem_idx+1}: pressure dropped to zero")
                break

        # Scale up to full stage
        stage_permeate_flow = total_permeate_flow_vessel * self.num_vessels
        stage_conc_flow = Q_conc * self.num_vessels

        # Permeate concentrations
        perm_ions = {}
        for ion in ion_keys:
            total_mass = total_permeate_mass[ion] * self.num_vessels
            perm_ions[ion] = total_mass / stage_permeate_flow if stage_permeate_flow > 0 else 0

        # Concentrate concentrations
        conc_ions = {}
        for ion in ion_keys:
            total_mass = conc_mass_flow[ion] * self.num_vessels
            conc_ions[ion] = total_mass / stage_conc_flow if stage_conc_flow > 0 else 0

        permeate = WaterAnalysis(temp_C=self.temp_C, pH=6.5, ions=perm_ions, complete=False)
        concentrate = WaterAnalysis(temp_C=self.temp_C, pH=feed_water.pH, ions=conc_ions, complete=False)
        # Ions are solved above. Suspended solids do not cross the membrane;
        # TOC is only partly rejected. Keep both on the streams so pretreatment
        # is still visible downstream.
        _toc_in = float(getattr(feed_water, "toc_mg_L", 0.0) or 0.0)
        _tss_in = float(getattr(feed_water, "tss_mg_L", 0.0) or 0.0)
        _turb_in = float(getattr(feed_water, "turbidity_ntu", 0.0) or 0.0)
        permeate.tss_mg_L = 0.0
        permeate.turbidity_ntu = 0.0
        permeate.toc_mg_L = _toc_in * 0.10
        permeate.sdi = 0.5 if stage_permeate_flow > 0 else None
        if stage_conc_flow > 0 and feed_flow_m3h > 0:
            concentrate.tss_mg_L = _tss_in * feed_flow_m3h / stage_conc_flow
            concentrate.turbidity_ntu = _turb_in * feed_flow_m3h / stage_conc_flow
            concentrate.toc_mg_L = (
                _toc_in * feed_flow_m3h - permeate.toc_mg_L * stage_permeate_flow
            ) / stage_conc_flow

        total_area = self.num_vessels * self.elements_per_vessel * self.membrane.area
        avg_flux = (stage_permeate_flow / total_area) * 1000.0 if total_area > 0 else 0
        conc_pressure = max(0, P / 1e5)

        info = {
            'permeate_flow': stage_permeate_flow,
            'concentrate_flow': stage_conc_flow,
            'conc_pressure': conc_pressure,
            'dp_total': dp_total,
            'average_flux': avg_flux,
            'warnings': warnings
        }

        return permeate, concentrate, info
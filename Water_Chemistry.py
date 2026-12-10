import csv
import re
import math


class WaterAnalysis:
    """
    Stores water composition (mg/L) and performs calculations.
    All concentrations in mg/L, pressure in bar.
    """
    KNOWN_IONS = {
        'Ca', 'Mg', 'Na', 'K', 'Cl', 'SO4', 'HCO3', 'CO3',
        'NO3', 'PO4', 'F', 'Ba', 'Sr', 'SiO2', 'NH4', 'B',
        'Br', 'I', 'OH', 'H'
    }

    def __init__(self, temp_C=25.0, pH=7.0, ions=None, complete=True,
                 turbidity_ntu=0.0, tss_mg_L=0.0, toc_mg_L=0.0,
                 cod_mg_L=0.0, bod_mg_L=0.0, sdi=None):
        """
        ions: dict of ion concentrations in mg/L.
        If complete=True, missing Na+ is added to balance charge.

        Non-ionic quality state (turbidity, TSS, TOC, COD, BOD, SDI) is now
        first-class so that pretreatment / filtration / disinfection units can
        actually reduce it (ARCH-1). Defaults keep older callers working —
        an RO permeate, for instance, is simply created with all zeros.
        """
        self.temp_C = temp_C
        self.T = temp_C + 273.15  # Kelvin
        self.pH = pH
        self.ions = ions.copy() if ions else {}

        # Non-ionic water quality properties
        self.turbidity_ntu = float(turbidity_ntu)
        self.tss_mg_L = float(tss_mg_L)
        self.toc_mg_L = float(toc_mg_L)
        self.cod_mg_L = float(cod_mg_L)
        self.bod_mg_L = float(bod_mg_L)
        self.sdi = sdi

        # Microbiology
        self.bacteria_cfu_ml = 0.0
        self.virus_cfu_ml = 0.0

        # Disinfection: cumulative pathogen log-reduction credit achieved so far,
        # and the free-chlorine residual carried by the water.
        self.log_credit = 0.0
        self.free_chlorine_mg_L = 0.0

        # Electrical properties (lazy)
        self.conductivity_uScm = None
        self.resistivity_MOhm_cm = None


        # Atomic masses and charges
        self.molar_mass = {
            'Ca': 40.08, 'Mg': 24.305, 'Na': 22.99, 'K': 39.098,
            'Cl': 35.45, 'SO4': 96.06, 'HCO3': 61.016, 'CO3': 60.01,
            'NO3': 62.005, 'F': 19.0, 'Ba': 137.33, 'Sr': 87.62,
            'SiO2': 60.08, 'B': 10.81, 'NH4': 18.04, 'PO4': 94.97,
            'Br': 79.904, 'I': 126.90
        }
        self.charge = {
            'Ca': 2, 'Mg': 2, 'Na': 1, 'K': 1,
            'Cl': -1, 'SO4': -2, 'HCO3': -1, 'CO3': -2,
            'NO3': -1, 'F': -1, 'OH': -1, 'H': 1, 'NH4': 1,
            'Ba': 2, 'Sr': 2, 'PO4': -3, 'Br': -1, 'I': -1
        }
        if complete:
            self._complete_ions()
        self._check_balance()

        # Validation for extreme values
        self._validate_extreme_values()

    def _validate_extreme_values(self):
        """Check for extreme ion concentrations that may cause issues."""
        self.extreme_warnings = []
        tds = self.get_TDS()

        if tds > 50000:
            self.extreme_warnings.append(
                f"⚠️ EXTREME: TDS = {tds:.0f} mg/L exceeds typical seawater (35,000-45,000 mg/L)"
            )
        if self.ions.get('SiO2', 0) > 150:
            self.extreme_warnings.append(
                f"⚠️ High silica: {self.ions['SiO2']:.0f} mg/L - significant scaling risk"
            )
        if self.ions.get('Ba', 0) > 10:
            self.extreme_warnings.append(
                f"⚠️ Barium detected: {self.ions['Ba']:.1f} mg/L - sulfate scaling risk"
            )
        if self.ions.get('Sr', 0) > 20:
            self.extreme_warnings.append(
                f"⚠️ High strontium: {self.ions['Sr']:.1f} mg/L - scaling risk with sulfate"
            )

    def concentration_mol(self, ion):
        """Convert mg/L to mol/L"""
        if ion not in self.ions:
            return 0.0
        mg_L = self.ions[ion]
        M = self.molar_mass.get(ion, 1.0)
        return mg_L / (1000 * M)

    def ionic_strength(self):
        """Ionic strength (mol/L) based on individual ions."""
        I = 0.0
        for ion, mg in self.ions.items():
            if ion in self.charge:
                c = self.concentration_mol(ion)
                z = self.charge[ion]
                I += 0.5 * c * z ** 2
        # Add contribution from H+ and OH- (very small)
        I += 0.5 * (10 ** (-self.pH) + 10 ** (-(14 - self.pH))) * 1 ** 2
        return I

    def osmotic_pressure(self):
        """
        Calculate osmotic pressure (bar) using sum of molar concentrations
        and an osmotic coefficient that depends on ionic strength.
        """
        R = 0.083144626  # L·bar/(mol·K)
        total_mol = 0.0
        for ion, mg in self.ions.items():
            if ion in self.charge:
                total_mol += self.concentration_mol(ion)
            elif ion == 'SiO2':
                total_mol += self.concentration_mol(ion)
        I = self.ionic_strength()
        phi = max(0.85, 1.0 - 0.2 * math.sqrt(I))
        Pi_bar = phi * total_mol * R * self.T
        return Pi_bar

    def _complete_ions(self):
        """Add Na+ to balance charges if not already present."""
        cat_sum = 0.0  # meq/L
        an_sum = 0.0
        for ion, mg in self.ions.items():
            if ion in self.charge:
                c = self.concentration_mol(ion)
                eq = c * abs(self.charge[ion]) * 1000  # meq/L
                if self.charge[ion] > 0:
                    cat_sum += eq
                else:
                    an_sum += eq
        diff = an_sum - cat_sum
        if diff > 0.1:  # threshold to avoid tiny numerical additions
            na_mg = diff * 22.99  # mg/L
            self.ions['Na'] = self.ions.get('Na', 0.0) + na_mg
        elif diff < -0.1:
            cl_mg = -diff * 35.45
            self.ions['Cl'] = self.ions.get('Cl', 0.0) + cl_mg

    def _check_balance(self):
        """Compute cation-anion balance error (%)"""
        cat_sum = 0.0  # meq/L
        an_sum = 0.0
        for ion, mg in self.ions.items():
            if ion in self.charge:
                c = self.concentration_mol(ion)
                eq = c * abs(self.charge[ion]) * 1000  # meq/L
                if self.charge[ion] > 0:
                    cat_sum += eq
                else:
                    an_sum += eq
        total = cat_sum + an_sum
        self.balance_error = 100.0 * (cat_sum - an_sum) / total if total > 0 else 0.0

    def get_TDS(self):
        """Total dissolved solids (sum of all ions)"""
        return sum(self.ions.values())

    def conductivity(self):
        """Very rough conductivity (µS/cm) estimate from TDS (~0.65 factor)."""
        return self.get_TDS() / 0.65

    def resistivity(self):
        """Resistivity in MΩ·cm (capped at ultrapure ~18.2)."""
        cond = self.conductivity()
        if cond <= 0:
            return 18.2
        return min(18.2, 1000.0 / cond)

    @staticmethod
    def sdi_from_turbidity(turbidity_ntu):
        """Estimated SDI band from turbidity. Not a laboratory SDI15.

        Below 0.1 NTU → 1.2, below 0.3 → 2.5, below 1 → 4.0, otherwise 5.5.
        """
        t = max(0.0, float(turbidity_ntu))
        if t <= 0.0:
            return 0.0
        if t <= 0.1:
            return 1.2
        if t <= 0.3:
            return 2.5
        if t <= 1.0:
            return 4.0
        return 5.5

    def saturation_indices(self):
        """
        Calculate scaling indices with safe handling of zero values.
        Returns dict with: LSI, CaSO4_sat (%), SiO2_sat (%)
        """
        results = {}

        # --- LSI (Langelier Saturation Index) ---
        tds = self.get_TDS()
        if tds > 0 and 'Ca' in self.ions and 'HCO3' in self.ions:
            try:
                A = (math.log10(tds) - 1) / 10.0
                B = -13.12 * math.log10(self.temp_C + 273.15) + 34.55
                # Ca as CaCO3 (mg/L): Ca (mg/L) * (MW CaCO3 / MW Ca)
                ca_caco3 = self.ions.get('Ca', 0) * (100.09 / 40.08)
                C = math.log10(max(0.001, ca_caco3)) - 0.4
                # Alkalinity as CaCO3 (mg/L): HCO3 * (MW CaCO3 / MW HCO3)
                alk_caco3 = self.ions.get('HCO3', 0) * (100.09 / 61.016)
                alk_caco3 = max(0.001, alk_caco3)  # FIX: Prevent log10(0)
                D = math.log10(alk_caco3)
                pHs = (9.3 + A + B) - (C + D)
                results['LSI'] = self.pH - pHs
            except (ValueError, ZeroDivisionError):
                results['LSI'] = None
        else:
            results['LSI'] = None

        # --- CaSO4 saturation (% of Ksp) ---
        if 'Ca' in self.ions and 'SO4' in self.ions:
            try:
                ca_mol = self.concentration_mol('Ca')
                so4_mol = self.concentration_mol('SO4')
                I = self.ionic_strength()
                # Davies equation for activity coefficients (z=2)
                term = math.sqrt(I) / (1 + math.sqrt(I)) - 0.3 * I
                gamma = 10 ** (-0.51 * 4 * term)
                Ksp_25 = 2.4e-5  # mol²/L² at 25 °C
                T = self.temp_C + 273.15
                # Temperature correction (dissolution is endothermic)
                Ksp = Ksp_25 * math.exp(6000 / 8.314 * (1 / T - 1 / 298.15))
                IAP = (ca_mol * gamma) * (so4_mol * gamma)
                results['CaSO4_sat'] = (IAP / Ksp) * 100 if Ksp > 0 else 0.0
            except (ValueError, ZeroDivisionError):
                results['CaSO4_sat'] = None
        else:
            results['CaSO4_sat'] = None

        # --- SiO2 saturation (% of solubility) ---
        if 'SiO2' in self.ions:
            try:
                # Amorphous SiO2 solubility ~120 mg/L at 25 °C, increases with T
                sol_mgL = 120.0 * (1.0 + 0.01 * (self.temp_C - 25.0))
                sol_mgL = max(sol_mgL, 50.0)  # floor at 50 mg/L
                results['SiO2_sat'] = (self.ions['SiO2'] / sol_mgL) * 100
            except (ValueError, ZeroDivisionError):
                results['SiO2_sat'] = None
        else:
            results['SiO2_sat'] = None

        return results


    @staticmethod
    def estimate_missing_ions(ions_dict, tds_target):
        """
        Estimate concentrations for missing major ions based on typical
        fractional composition of natural waters.
        Returns a dict of {ion: estimated_mg_L}.
        """
        estimates = {}
        if tds_target > 0:
            if 'Ca' not in ions_dict:
                estimates['Ca'] = 0.09 * tds_target
            if 'Mg' not in ions_dict:
                estimates['Mg'] = 0.035 * tds_target
            if 'HCO3' not in ions_dict:
                estimates['HCO3'] = 0.15 * tds_target
        return estimates

    @classmethod
    def from_csv(cls, filepath, temp_C=25.0):
        with open(filepath, newline='', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            rows = list(reader)

        ions = {}
        pH = None
        TDS_target = None

        for row in rows:
            param = row['Parameter'].strip()
            avg_str = row['Average'].strip().lstrip('~')
            try:
                avg_val = float(avg_str)
            except ValueError:
                continue

            # pH
            if param.lower() == 'ph':
                pH = avg_val
                continue

            # TDS
            if 'tds' in param.lower():
                TDS_target = avg_val
                continue

            # (1) inside parentheses
            m = re.search(r'\(([^)]+)\)', param)
            if m:
                inside = m.group(1).strip()
                if inside in cls.KNOWN_IONS:
                    ions[inside] = avg_val
                    continue

            # (2) before parentheses (the useful part)
            base = re.sub(r'\(.*?\)', '', param).strip()
            if base in cls.KNOWN_IONS:
                ions[base] = avg_val
                continue

            # (3) whole-word scan
            for sym in cls.KNOWN_IONS:
                if re.search(rf'\b{re.escape(sym)}\b', param, re.IGNORECASE):
                    ions[sym] = avg_val
                    break

        if pH is None:
            raise ValueError("pH not found in CSV")
        if TDS_target is None:
            raise ValueError("TDS not found in CSV")

        # Build partial object, fill missing ions, scale, balance...
        obj = cls(temp_C=temp_C, pH=pH, ions=ions, complete=False)

        # Estimate missing major ions
        estimates = cls.estimate_missing_ions(obj.ions, TDS_target)
        obj.ions.update(estimates)

        current_sum = sum(obj.ions.values())
        if current_sum > 0:
            factor = TDS_target / current_sum
            for ion in obj.ions:
                obj.ions[ion] *= factor

        obj = cls(temp_C=temp_C, pH=pH, ions=obj.ions, complete=True)
        return obj

    def __repr__(self):
        return (f"WaterAnalysis(T={self.temp_C}°C, pH={self.pH}, "
                f"TDS={self.get_TDS():.0f} mg/L, balance err={self.balance_error:.2f}%)")

    def scaling_risk(self):
        sat = self.saturation_indices()

        lsi = sat.get("LSI")
        silica = sat.get("SiO2_sat")
        caso4 = sat.get("CaSO4_sat")

        risk = []

        if lsi is not None:
            if lsi > 1:
                risk.append("High CaCO3 scaling risk")
            elif lsi > 0:
                risk.append("Moderate CaCO3 scaling risk")

        if silica is not None:
            if silica > 100:
                risk.append("High silica scaling risk")
            elif silica > 80:
                risk.append("Moderate silica scaling risk")

        if caso4 is not None:
            if caso4 > 100:
                risk.append("High CaSO4 scaling risk")
            elif caso4 > 80:
                risk.append("Moderate CaSO4 scaling risk")

        return risk

    def scaling_recommendations(self):
        rec = []

        sat = self.saturation_indices()

        lsi = sat.get("LSI")
        silica = sat.get("SiO2_sat")
        caso4 = sat.get("CaSO4_sat")

        if lsi and lsi > 0:
            rec.append(
                "Reduce feed pH to 6.2-6.8 with sulfuric acid or HCl."
            )
            rec.append(
                "Increase antiscalant dose."
            )

        if silica and silica > 80:
            rec.append(
                "Reduce RO recovery or use two-pass configuration."
            )
            rec.append(
                "Consider softening or silica removal."
            )

        if caso4 and caso4 > 80:
            rec.append(
                "Increase antiscalant dosage and reduce concentrate factor."
            )

        return rec

    def copy(self):
        import copy

        new = copy.copy(self)
        new.ions = self.ions.copy()

        return new



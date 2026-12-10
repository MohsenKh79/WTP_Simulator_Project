import csv
import math

class MembraneElement:
    """
    Represents a commercial membrane element with performance parameters.
    Includes temperature correction via Arrhenius relationship.
    """
    def __init__(self, name, A_ref, B_ref, T_ref=25.0, E_A=25000, E_B=22000,
                 diameter=8.0, area=40.9, max_pressure=41.0, max_flux=35.0,
                 max_dp=1.5, min_brine_flow=15.0, spacer_thickness=None):
        """
        A_ref: water permeability at T_ref (m/s/Pa)
        B_ref: salt permeability (m/s)
        """
        self.name = name
        self.A_ref = A_ref
        self.B_ref = B_ref
        self.T_ref = T_ref + 273.15  # Kelvin
        self.E_A = E_A
        self.E_B = E_B
        self.diameter = diameter
        self.area = area
        self.max_pressure = max_pressure
        self.max_flux = max_flux
        self.max_dp = max_dp
        self.min_brine_flow = min_brine_flow
        self.spacer_thickness = spacer_thickness

    def get_A(self, temp_C):
        T = temp_C + 273.15
        R = 8.314
        return self.A_ref * math.exp((self.E_A / R) * (1/self.T_ref - 1/T))

    def get_B(self, temp_C):
        T = temp_C + 273.15
        R = 8.314
        return self.B_ref * math.exp((self.E_B / R) * (1/self.T_ref - 1/T))

    def __repr__(self):
        return f"Membrane({self.name}, A={self.A_ref:.2e}, B={self.B_ref:.2e})"


class MembraneDB:
    def __init__(self, csv_path=None):
        self.membranes = {}
        if csv_path:
            self.load_csv(csv_path)

    def load_csv(self, filepath):
        with open(filepath, 'r') as f:
            reader = csv.DictReader(f)
            for row in reader:
                name = row['name']
                A_ref = float(row['A_ref'])
                B_ref = float(row['B_ref'])
                T_ref = float(row.get('T_ref', 25))
                E_A = float(row.get('E_A', 25000))
                E_B = float(row.get('E_B', 22000))
                diameter = float(row.get('diameter', 8))
                area = float(row.get('area', 40.9))
                max_pressure = float(row.get('max_pressure', 41))
                max_flux = float(row.get('max_flux', 35))
                max_dp = float(row.get('max_dp', 1.5))
                min_brine_flow = float(row.get('min_brine_flow', 15))
                self.membranes[name] = MembraneElement(
                    name, A_ref, B_ref, T_ref, E_A, E_B,
                    diameter, area, max_pressure, max_flux, max_dp, min_brine_flow
                )

    def add_membrane(self, membrane):
        self.membranes[membrane.name] = membrane

    def get(self, name):
        return self.membranes.get(name)
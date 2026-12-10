# Save as correct_config.py
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from Water_Chemistry import WaterAnalysis
from RO_System import ROSystem
from core.membrane_db import get

# Create seawater
seawater_ions = {
    'Na': 10700, 'Mg': 1280, 'Ca': 410, 'K': 390,
    'Cl': 19400, 'SO4': 2710, 'HCO3': 140, 'SiO2': 5
}
feed = WaterAnalysis(temp_C=25.0, pH=8.1, ions=seawater_ions)

# Get membrane
membrane = get("SW30HR-380")
print(f"Membrane: {membrane.name}")
print(f"Area per element: {membrane.area} m²")
print(f"Max flux: {membrane.max_flux} LMH")

# Calculate required configuration for 1000 m³/h at 45% recovery
target_permeate = 450  # m³/h
target_flux = 15  # LMH (typical for SWRO)

required_area_m2 = (target_permeate * 1000) / target_flux  # 30,000 m²
elements_needed = required_area_m2 / membrane.area  # ~850 elements
vessels_needed = elements_needed / 7  # ~121 vessels (assuming 7 elements/vessel)

print(f"\nRequired calculations for 450 m³/h permeate:")
print(f"  Required membrane area: {required_area_m2:.0f} m²")
print(f"  Elements needed: {elements_needed:.0f}")
print(f"  Vessels needed: {vessels_needed:.0f}")

# Practical configuration: 80:40 array (120 vessels)
configs = [
    {"name": "80:40 array, 7 elements", "s1v": 80, "s1e": 7, "s2v": 40, "s2e": 7, "pressure": 65},
    {"name": "70:35 array, 7 elements", "s1v": 70, "s1e": 7, "s2v": 35, "s2e": 7, "pressure": 65},
    {"name": "60:30 array, 7 elements", "s1v": 60, "s1e": 7, "s2v": 30, "s2e": 7, "pressure": 65},
]

for cfg in configs:
    print(f"\n{'=' * 60}")
    print(f"Testing: {cfg['name']}")
    print(f"Stage 1: {cfg['s1v']} vessels × {cfg['s1e']} elements")
    print(f"Stage 2: {cfg['s2v']} vessels × {cfg['s2e']} elements")

    total_elements = (cfg['s1v'] * cfg['s1e'] + cfg['s2v'] * cfg['s2e'])
    total_area = total_elements * membrane.area
    print(f"Total elements: {total_elements}")
    print(f"Total area: {total_area:.0f} m²")
    print(f"Theoretical permeate at 15 LMH: {total_area * 15 / 1000:.0f} m³/h")

    ro_system = ROSystem(
        membrane=membrane,
        temp_C=25.0,
        stage1_vessels=cfg['s1v'],
        stage1_elements=cfg['s1e'],
        stage2_vessels=cfg['s2v'],
        stage2_elements=cfg['s2e'],
        erd_type='px',
        erd_efficiency=0.95,
        pump_efficiency=0.85,
    )

    result = ro_system.run(1000, cfg['pressure'], feed)

    print(f"\nRESULTS:")
    print(f"  Permeate flow: {result['total_permeate_flow']:.1f} m³/h")
    print(f"  Recovery: {result['recovery']:.1f}%")
    print(f"  Specific energy: {result['specific_energy']:.3f} kWh/m³")
    print(f"  Stage 1 flux: {result['stage1']['average_flux']:.1f} LMH")
    print(f"  Stage 2 flux: {result['stage2']['average_flux']:.1f} LMH")
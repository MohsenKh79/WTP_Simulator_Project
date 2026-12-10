# Save as diagnose_ro.py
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
print(f"Max pressure: {membrane.max_pressure} bar")

# Test different configurations
configs = [
    {"name": "6:3 array, 7 elements", "s1v": 6, "s1e": 7, "s2v": 3, "s2e": 7, "pressure": 65},
    {"name": "7:4 array, 7 elements", "s1v": 7, "s1e": 7, "s2v": 4, "s2e": 7, "pressure": 65},
    {"name": "8:4 array, 7 elements", "s1v": 8, "s1e": 7, "s2v": 4, "s2e": 7, "pressure": 70},
]

for cfg in configs:
    print(f"\n{'=' * 60}")
    print(f"Testing: {cfg['name']}")
    print(f"Stage 1: {cfg['s1v']} vessels × {cfg['s1e']} elements")
    print(f"Stage 2: {cfg['s2v']} vessels × {cfg['s2e']} elements")
    print(f"Feed pressure: {cfg['pressure']} bar")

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

    print(f"Permeate flow: {result['total_permeate_flow']:.1f} m³/h")
    print(f"Recovery: {result['recovery']:.1f}%")
    print(f"Specific energy: {result['specific_energy']:.3f} kWh/m³")
    print(f"Stage 1 flux: {result['stage1']['average_flux']:.1f} LMH")
    print(f"Stage 2 flux: {result['stage2']['average_flux']:.1f} LMH")

    total_area = (cfg['s1v'] * cfg['s1e'] + cfg['s2v'] * cfg['s2e']) * membrane.area
    print(f"Total membrane area: {total_area:.0f} m²")
    print(f"Theoretical max permeate at 15 LMH: {total_area * 15 / 1000:.0f} m³/h")
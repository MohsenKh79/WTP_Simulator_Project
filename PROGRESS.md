# WTP Simulator — progress log

_Last updated: 2026-06-20_

## Backlog (all 7 cleared)

| # | Request | Status |
|---|---------|--------|
| 1 | Min / max / average chemical inputs (parameter shock) | Done — three editable cells per parameter; average auto-fills from min & max; a "Calculation basis" selector picks min/avg/max |
| 2 | Pass-2 feed source (Pass-1 permeate vs. brine) + auto flow correction | Done — real `modules/two_pass_ro.py` engine |
| 3 | Independent Pass-2 pump | Done — own pressure + efficiency, costed separately |
| 4 | Calculate-on-button only | Already delivered in an earlier pass (confirmed) |
| 5 | Persian Gulf water preset | Done — added summer (~48,000 mg/L) and winter (~43,600 mg/L) presets to the Source type dropdown (earlier "already done" note was from stale memory; it was missing from this repo) |
| 6 | PDF unreadable characters | Done — subscripts/symbols sanitised; `m³`/`°C`/`€` preserved |
| 7 | Complete equipment list (pumps + purification) | Done — RO HP pump + pressure vessels + ERD, both two-pass pumps, aggregated into list & PDF |

## Bonus fixes

- Closed the RO **configurator ↔ engine** recovery gap (configurator now drives the real `ROSystem`).
- Cleaned up `RO_System.py`: removed debug `print()`s and the stray `太低` string; stage-2 pressure now derives from the real Stage-1 concentrate pressure (removed an energy double-count).
- Cleared stray-character faults: non-breaking hyphen, console-unsafe `✓`/`⚠️` in `optimize_ro.py`, and invisible look-alikes (zero re-scan hits).
- Fixed an osmotic-pressure bug: `_osmotic_pressure_bar` was ~10× too low for seawater; corrected to the van 't Hoff rule (~0.8 bar/1000 mg/L) and fixed the wrong test value.
- Removed two dead placeholder tests (no more skips).

## Architecture (new, pluggable)

- `docs/ADR-001-pluggable-pipeline.md` — the design decision.
- `core/streams.py`, `core/unit_registry.py`, `core/pipeline.py` — Stream, TreatmentUnit + auto-registration, the engine with a mass-balance ledger.
- `core/conformance.py` — every registered unit must conserve flow (and solute if it claims to).
- `core/legacy_adapter.py` — wraps existing `run_X` modules as units for incremental migration.
- `units/__init__.py` — auto-discovers any `unit_*.py` (drop a file = add a process).
- `units/unit_demo.py`, `units/unit_ro.py` — worked examples + the native RO reference unit.

## Test status

**73 passed, 0 skipped.** Test files: `test_wtp_starter.py`, `test_wtp_integration.py`,
`test_two_pass_ro.py`, `test_ro_system_cleanup.py`, `test_pdf_report.py`,
`test_equipment_completeness.py`, `test_pipeline_scaffold.py`, `test_unit_ro.py`,
`test_legacy_adapter.py`, `Tests/test_water_chemistry.py`.

## Open items (deliberate, not faults)

1. **RO engine osmotic model** under-predicts at high salinity (`RO_Stage.py` gives ~14 bar
   for seawater vs ~28 real) — over-predicts recovery / under-predicts required pressure.
   **PRIORITY (tomorrow).** Symptom now surfacing:
   `Tests/test_water_chemistry.py::TestROSpecific::test_recovery_limits` FAILS —
   the configurator proposes 60% seawater recovery (test expects ≤50%, real SWRO single-pass
   limit ~45%). Root cause: with the new flow-aware vessel sweep the engine has enough area
   to "reach" 60%, but only because its wall osmotic pressure is too low. Fix: correct the
   high-salinity branch in `RO_Stage.solve` (target ~28 bar at 35,000 mg/L, ~56 at 70,000),
   verify against a known SWRO datapoint (~55–70 bar feed for ~45% recovery), then re-baseline
   any recovery-range assertions. This single fix should turn the suite fully green again.
2. **UV reactors and EDI stacks** don't register equipment yet (only RO/two-pass do).
3. **Port remaining processes natively** (start with `unit_filtration.py` for the backwash
   stream), then add the new treatment types one `unit_*.py` at a time.

## Later (2026-10-07, code)

- SW30HR-380 A/B/max_flux calibrated to FilmTec PDS 45-D00971. Suite was 84 passed, 1 skipped.
- Pretreatment dose follows turbidity/TOC. Sludge, backwash, UF reject and RO concentrate leave the forward flow (`water_balance`).
- The old open item 1 (osmotic "14 bar") was stale: the stage rule was already ~0.8 bar per g/L. Remaining osmotic fault is that `WaterAnalysis.osmotic_pressure()` disagrees with the stage solver.

## Decisions locked 2026-10-07 (owner review)

Target: preliminary full-train simulator that gets as close as practical to vendor tools (WAVE / ROSA class). Not a warranty stamp, but the same physics where we can.

- Engine stays metric. UI must also offer imperial at the boundary.
- Water balance stays closed. The ~49% example is not the desired plant number: default filters and backwash rates must be realistic.
- One RO train, or two. If two: second train on the permeate line (parallel) or on the brine line (series). Selectable tanks: filtered water, permeate, blend.
- Redundancy modes: N+1, 2×100%, 3×50%.
- Default membrane suggested from feed type and flow; user can override.
- One osmotic model for the solver and for scaling indices.
- Calibrate every seawater element the way SW30HR-380 was calibrated.
- Real feed-channel velocity and polarization.
- Removals depend on dose, temperature and raw water.
- SDI from actual filtered quality.
- pH dosing adds ions and converts HCO3 to CO2.
- UV / chlorine check delivered dose. EDI calculates or is not offered as working.
- Isobaric ERD: HP pump on the unrecovered fraction; PX/DWEER booster and circulation pump included.
- One second-pass path only.

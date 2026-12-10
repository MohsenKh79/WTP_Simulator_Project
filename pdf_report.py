"""
pdf_report.py
-------------
Generates a multi-section engineering PDF report using ReportLab.

Sections:
  1. Cover / summary
  2. Feed water quality
  3. Treatment train overview (flow balance)
  4. Water quality journey
  5. Chemical dosing inventory
  6. Equipment schedule
  7. Biological treatment (if active)
  8. RO system details
  9. CIP schedule
  10. Warnings & recommendations
"""

import io
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, PageBreak,
)
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT


# ── Colour palette ────────────────────────────────────────────────────────────
BLUE       = colors.HexColor("#1565C0")
LIGHT_BLUE = colors.HexColor("#E3F2FD")
TEAL       = colors.HexColor("#00796B")
AMBER      = colors.HexColor("#F57F17")
RED        = colors.HexColor("#C62828")
GREY       = colors.HexColor("#546E7A")
LIGHT_GREY = colors.HexColor("#F5F5F5")
WHITE      = colors.white
BLACK      = colors.black


# ── Styles ────────────────────────────────────────────────────────────────────

def _styles():
    base = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle("title", fontSize=22, textColor=WHITE,
                                 spaceAfter=4, alignment=TA_CENTER, fontName="Helvetica-Bold"),
        "subtitle": ParagraphStyle("subtitle", fontSize=12, textColor=LIGHT_BLUE,
                                    spaceAfter=2, alignment=TA_CENTER),
        "h1": ParagraphStyle("h1", fontSize=14, textColor=BLUE,
                               spaceBefore=12, spaceAfter=4, fontName="Helvetica-Bold"),
        "h2": ParagraphStyle("h2", fontSize=11, textColor=TEAL,
                               spaceBefore=8, spaceAfter=3, fontName="Helvetica-Bold"),
        "body": ParagraphStyle("body", fontSize=9, textColor=BLACK,
                                spaceAfter=3, leading=13),
        "small": ParagraphStyle("small", fontSize=8, textColor=GREY, spaceAfter=2),
        "warn":  ParagraphStyle("warn",  fontSize=9, textColor=RED,  spaceAfter=2),
        "kpi_label": ParagraphStyle("kpi_label", fontSize=8, textColor=GREY),
        "kpi_value": ParagraphStyle("kpi_value", fontSize=13, textColor=BLACK,
                                     fontName="Helvetica-Bold"),
    }
    return styles


# ── Unicode sanitiser ───────────────────────────────────────────────────────
# The standard Helvetica font (WinAnsi encoding) has no glyphs for subscript
# digits or these symbols, so they print as blank boxes. Map them to safe
# equivalents that render correctly while keeping the existing font.
_CHAR_FIXES = {
    "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4",
    "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9",
    "✓": "Y", "✗": "N", "✅": "Y", "❌": "N",
    "⚠️": "!", "⚠": "!", "→": "->", "≈": "~", "•": "-",
}


def _san(x):
    """Replace characters Helvetica cannot render with safe equivalents."""
    s = str(x)
    for bad, good in _CHAR_FIXES.items():
        if bad in s:
            s = s.replace(bad, good)
    return s


# ── Table helper ──────────────────────────────────────────────────────────────

_CELL_STYLES = None


def _cell_styles():
    """Cell paragraph styles so long text wraps inside its column."""
    global _CELL_STYLES
    if _CELL_STYLES is None:
        _CELL_STYLES = {
            "h": ParagraphStyle("cell_h", fontSize=8, textColor=WHITE,
                                 fontName="Helvetica-Bold", alignment=TA_CENTER, leading=10),
            "l": ParagraphStyle("cell_l", fontSize=8, textColor=BLACK,
                                 alignment=TA_LEFT, leading=10),
            "r": ParagraphStyle("cell_r", fontSize=8, textColor=BLACK,
                                 alignment=TA_RIGHT, leading=10),
        }
    return _CELL_STYLES


def _cell(text, kind):
    return Paragraph(_san("" if text is None else str(text)), _cell_styles()[kind])


def _table(data, col_widths=None, header=True):
    """Build a styled ReportLab Table. Every text cell is wrapped in a Paragraph
    so long values wrap inside the column instead of overflowing into the next."""
    wrapped = []
    for r, row in enumerate(data):
        cells = []
        for c, val in enumerate(row):
            if isinstance(val, Paragraph):
                cells.append(val)
            elif header and r == 0:
                cells.append(_cell(val, "h"))
            else:
                cells.append(_cell(val, "l" if c == 0 else "r"))
        wrapped.append(cells)
    t = Table(wrapped, colWidths=col_widths, repeatRows=1 if header else 0)
    t.setStyle(TableStyle([
        ("BACKGROUND",     (0, 0), (-1, 0), BLUE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, LIGHT_GREY]),
        ("GRID",           (0, 0), (-1, -1), 0.3, colors.HexColor("#B0BEC5")),
        ("VALIGN",         (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",     (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING",  (0, 0), (-1, -1), 3),
        ("LEFTPADDING",    (0, 0), (-1, -1), 5),
        ("RIGHTPADDING",   (0, 0), (-1, -1), 5),
    ]))
    return t


def _kpi_row(pairs, styles):
    """Build a 2-column KPI summary table: [(label, value), ...]"""
    data = []
    row = []
    for i, (label, value) in enumerate(pairs):
        cell = [Paragraph(_san(label), styles["kpi_label"]),
                Paragraph(_san(value), styles["kpi_value"])]
        row.append(cell)
        if len(row) == 3 or i == len(pairs) - 1:
            while len(row) < 3:
                row.append("")
            data.append(row)
            row = []

    t = Table(data, colWidths=[5.8*cm, 5.8*cm, 5.8*cm])
    t.setStyle(TableStyle([
        ("BOX",         (0, 0), (-1, -1), 0.5, LIGHT_BLUE),
        ("BACKGROUND",  (0, 0), (-1, -1), LIGHT_BLUE),
        ("TOPPADDING",  (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return t


# ══════════════════════════════════════════════════════════════════════════════
# MAIN GENERATOR
# ══════════════════════════════════════════════════════════════════════════════

def generate_pdf(kpi, result, feed_ions, feed_pH,
                 source_type, feed_flow, temp_C) -> bytes:
    """
    Generate a complete engineering PDF report.
    Returns raw PDF bytes suitable for st.download_button().
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=1.8*cm, rightMargin=1.8*cm,
        topMargin=2.0*cm,  bottomMargin=2.0*cm,
    )
    S = _styles()
    story = []
    W = A4[0] - 3.6*cm   # usable width

    # ── COVER ─────────────────────────────────────────────────────────────────
    cover_data = [[
        Paragraph("WATER TREATMENT DESIGN REPORT", S["title"]),
    ]]
    cover = Table(cover_data, colWidths=[W])
    cover.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BLUE),
        ("TOPPADDING",  (0, 0), (-1, -1), 20),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 20),
        ("ROUNDEDCORNERS", [6]),
    ]))
    story.append(cover)
    story.append(Spacer(1, 0.4*cm))

    meta_rows = [
        ["Source type",    source_type,  "Date", datetime.now().strftime("%Y-%m-%d %H:%M")],
        ["Feed flow",      f"{feed_flow} m³/h", "Temperature", f"{temp_C} °C"],
        ["Product flow",   f"{kpi.product_flow_m3h:.1f} m³/h",
         "Overall recovery", f"{kpi.overall_recovery_pct:.1f} %"],
    ]
    _cs = _cell_styles()
    _meta_h = ParagraphStyle("meta_h", parent=_cs["l"], fontName="Helvetica-Bold", textColor=WHITE)
    _meta_lbl = ParagraphStyle("meta_lbl", parent=_cs["l"], fontName="Helvetica-Bold")

    def _mc(text, style):
        return Paragraph(_san(str(text)), style)

    meta_table = [[_mc(h, _meta_h) for h in ("Project parameter", "Value", "Parameter", "Value")]]
    for lbl, val, lbl2, val2 in meta_rows:
        meta_table.append([_mc(lbl, _meta_lbl), _mc(val, _cs["l"]),
                           _mc(lbl2, _meta_lbl), _mc(val2, _cs["l"])])
    t = Table(meta_table, colWidths=[3.4*cm, 5.5*cm, 3.5*cm, 5.0*cm])
    t.setStyle(TableStyle([
        ("BACKGROUND",  (0, 0), (-1, 0), GREY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, LIGHT_GREY]),
        ("GRID",        (0, 0), (-1, -1), 0.3, colors.HexColor("#CFD8DC")),
        ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",  (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(t)
    story.append(Spacer(1, 0.5*cm))

    # ── SECTION 1 — SYSTEM KPIs ───────────────────────────────────────────────
    story.append(Paragraph("1. System Performance Summary", S["h1"]))
    story.append(HRFlowable(width=W, thickness=1, color=BLUE, spaceAfter=6))

    story.append(_kpi_row([
        ("Feed TDS (mg/L)",         f"{kpi.feed_tds_mg_L:.0f}"),
        ("Product TDS (mg/L)",      f"{kpi.product_tds_mg_L:.0f}"),
        ("Overall recovery (%)",    f"{kpi.overall_recovery_pct:.1f}"),
        ("RO recovery (%)",         f"{kpi.ro_recovery_pct:.1f}"),
        ("Total SEC (kWh/m³)",      f"{kpi.total_sec_kwh_m3:.3f}"),
        ("Energy/day (kWh)",        f"{kpi.total_energy_kwh_per_day:.0f}"),
        ("Chemical cost (€/day)",   f"{kpi.total_chemical_cost_eur_per_day:.0f}"),
        ("Chem cost (€/m³)",        f"{kpi.total_chemical_cost_eur_per_m3*100:.4f}¢"),
        ("Sludge (m³/day)",         f"{kpi.total_sludge_m3_per_day:.2f}"),
    ], S))
    story.append(Spacer(1, 0.4*cm))

    # ── SECTION 2 — FEED WATER ────────────────────────────────────────────────
    story.append(Paragraph("2. Feed Water Composition", S["h1"]))
    story.append(HRFlowable(width=W, thickness=1, color=BLUE, spaceAfter=6))

    ion_rows = [["Ion", "Concentration (mg/L)"]]
    for ion, val in sorted(feed_ions.items()):
        ion_rows.append([ion, f"{val:.1f}"])
    ion_rows.append(["pH", f"{feed_pH}"])
    ion_rows.append(["TDS (sum)", f"{kpi.feed_tds_mg_L:.1f}"])
    story.append(_table(ion_rows, col_widths=[6*cm, 6*cm]))
    story.append(Spacer(1, 0.4*cm))

    # ── SECTION 3 — WATER QUALITY JOURNEY ────────────────────────────────────
    story.append(Paragraph("3. Water Quality Through the Treatment Train", S["h1"]))
    story.append(HRFlowable(width=W, thickness=1, color=BLUE, spaceAfter=6))

    def _ion(w, key):
        if w is None: return "—"
        return f"{w.ions.get(key, 0):.1f}" if hasattr(w, 'ions') else "—"

    wq_header = ["Stage", "pH", "TDS", "Ca", "Mg", "Na", "HCO₃", "Cl", "SO₄", "SiO₂"]
    wq_rows   = [wq_header]

    def _wq_row(label, w):
        if w is None: return
        wq_rows.append([
            label,
            f"{w.pH:.2f}",
            f"{w.get_TDS():.0f}",
            _ion(w, "Ca"), _ion(w, "Mg"), _ion(w, "Na"),
            _ion(w, "HCO3"), _ion(w, "Cl"), _ion(w, "SO4"), _ion(w, "SiO2"),
        ])

    pre  = result.get("pretreatment")
    bio  = result.get("bio_treatment")
    filt = result.get("filtration")
    ro   = result.get("ro_result")
    post = result.get("post_treatment")

    if pre  and pre.water_out:   _wq_row("After Pretreatment", pre.water_out)
    if bio  and bio.enabled and bio.water_out: _wq_row("After Bio", bio.water_out)
    if filt and filt.water_out:  _wq_row("After Filtration",  filt.water_out)
    if ro   and ro.get("permeate"): _wq_row("RO Permeate",    ro["permeate"])
    if post and post.water_out:  _wq_row("Product Water",     post.water_out)

    cw = [3.2*cm] + [1.7*cm]*9
    story.append(_table(wq_rows, col_widths=cw))
    story.append(Spacer(1, 0.4*cm))

    # ── SECTION 4 — CHEMICAL DOSING ───────────────────────────────────────────
    story.append(Paragraph("4. Chemical Dosing Inventory", S["h1"]))
    story.append(HRFlowable(width=W, thickness=1, color=BLUE, spaceAfter=6))

    if kpi.chemical_table:
        ch_header = ["Chemical", "Application", "mg/L", "kg/h", "kg/day", "t/year", "€/day"]
        ch_rows   = [ch_header]
        for row in kpi.chemical_table:
            ch_rows.append([
                row.get("chemical", ""),
                row.get("application", ""),
                f"{row.get('dose_mg_L', 0):.2f}",
                f"{row.get('kg_per_h', 0):.3f}",
                f"{row.get('kg_per_day', 0):.2f}",
                f"{row.get('t_per_year', 0):.2f}",
                f"{row.get('cost_eur_day', 0):.2f}",
            ])
        # Totals row
        ch_rows.append([
            "TOTAL", "", "", "",
            f"{sum(r.get('kg_per_day',0) for r in kpi.chemical_table):.2f}",
            f"{sum(r.get('t_per_year',0) for r in kpi.chemical_table):.2f}",
            f"{kpi.total_chemical_cost_eur_per_day:.2f}",
        ])
        cw_ch = [3.0*cm, 3.5*cm, 1.5*cm, 1.5*cm, 1.7*cm, 1.5*cm, 1.7*cm]
        t = _table(ch_rows, col_widths=cw_ch)
        # Highlight totals row
        t.setStyle(TableStyle([
            ("BACKGROUND",  (0, -1), (-1, -1), LIGHT_BLUE),
            ("FONTNAME",    (0, -1), (-1, -1), "Helvetica-Bold"),
        ]))
        story.append(t)
    else:
        story.append(Paragraph("No chemicals dosed.", S["body"]))
    story.append(Spacer(1, 0.4*cm))

    # ── SECTION 5 — EQUIPMENT SCHEDULE ───────────────────────────────────────
    story.append(PageBreak())
    story.append(Paragraph("5. Equipment Schedule", S["h1"]))
    story.append(HRFlowable(width=W, thickness=1, color=BLUE, spaceAfter=6))

    if kpi.equipment_list:
        eq_header = ["Tag", "Description", "Duty", "Standby", "Total", "Cap (m³/h)", "Load%", "Crit."]
        eq_rows   = [eq_header]
        for eq in kpi.equipment_list:
            eq_rows.append([
                eq.get("tag", ""),
                eq.get("description", ""),
                str(eq.get("n_duty", "")),
                str(eq.get("n_standby", "")),
                str(eq.get("n_total", "")),
                f"{eq.get('unit_capacity_m3h', 0):.1f}",
                f"{eq.get('utilisation_pct', 0):.0f}%",
                "✓" if eq.get("critical") else "",
            ])
        cw_eq = [2.2*cm, 5.0*cm, 1.2*cm, 1.5*cm, 1.2*cm, 2.0*cm, 1.5*cm, 1.2*cm]
        story.append(_table(eq_rows, col_widths=cw_eq))
    else:
        story.append(Paragraph("No equipment sized.", S["body"]))
    story.append(Spacer(1, 0.4*cm))

    # ── SECTION 6 — RO DETAILS ────────────────────────────────────────────────
    story.append(Paragraph("6. RO System Details", S["h1"]))
    story.append(HRFlowable(width=W, thickness=1, color=BLUE, spaceAfter=6))

    ro_rows = [
        ["Parameter", "Stage 1", "Stage 2"],
        ["Permeate flow (m³/h)",
         f"{ro['stage1'].get('permeate_flow',0):.2f}" if ro else "—",
         f"{ro['stage2'].get('permeate_flow',0):.2f}" if ro else "—"],
        ["Concentrate flow (m³/h)",
         f"{ro['stage1'].get('concentrate_flow',0):.2f}" if ro else "—",
         f"{ro['stage2'].get('concentrate_flow',0):.2f}" if ro else "—"],
        ["Average flux (LMH)",
         f"{kpi.ro_stage1_flux_lmh:.1f}", f"{kpi.ro_stage2_flux_lmh:.1f}"],
        ["Pressure drop (bar)",
         f"{ro['stage1'].get('dp_total',0):.3f}" if ro else "—",
         f"{ro['stage2'].get('dp_total',0):.3f}" if ro else "—"],
        ["Outlet pressure (bar)",
         f"{ro['stage1'].get('conc_pressure',0):.2f}" if ro else "—",
         f"{ro['stage2'].get('conc_pressure',0):.2f}" if ro else "—"],
        ["LSI concentrate",
         f"{kpi.ro_lsi_conc1:.3f}" if kpi.ro_lsi_conc1 is not None else "—",
         f"{kpi.ro_lsi_conc2:.3f}" if kpi.ro_lsi_conc2 is not None else "—"],
    ]
    story.append(_table(ro_rows, col_widths=[6*cm, 4*cm, 4*cm]))
    story.append(Spacer(1, 0.3*cm))
    story.append(Paragraph(
        f"RO Recovery: <b>{kpi.ro_recovery_pct:.1f}%</b>  |  "
        f"Specific energy: <b>{kpi.ro_specific_energy_kwh_m3:.3f} kWh/m³</b>  |  "
        f"Permeate TDS: <b>{kpi.ro_permeate_tds_mg_L:.0f} mg/L</b>",
        S["body"]
    ))
    story.append(Spacer(1, 0.4*cm))

    # ── SECTION 7 — BIOLOGICAL (if active) ────────────────────────────────────
    bio_res = result.get("bio_treatment")
    if bio_res and bio_res.enabled and bio_res.biokinetics:
        story.append(Paragraph(f"7. Biological Treatment — {bio_res.mode}", S["h1"]))
        story.append(HRFlowable(width=W, thickness=1, color=BLUE, spaceAfter=6))
        bk = bio_res.biokinetics
        bio_rows = [
            ["Parameter", "Value", "Parameter", "Value"],
            ["COD removal (%)", f"{bk.cod_removal_pct:.1f}",
             "COD effluent (mg/L)", f"{bk.cod_effluent_mg_L:.1f}"],
            ["NH₄ effluent (mg/L)", f"{bk.nh4_effluent_mg_L:.2f}",
             "Nitrification (%)", f"{bk.nitrification_pct:.1f}"],
            ["Reactor volume (m³)", f"{bk.reactor_volume_m3:.0f}",
             "MLSS (mg/L)", f"{bk.mlss_mg_L:.0f}"],
            ["Design SRT (days)", f"{bk.srt_design_days:.1f}",
             "Min SRT nitrif. (days)", f"{bk.srt_min_days:.1f}"],
            ["O₂ demand (kg/day)", f"{bk.o2_demand_kg_per_day:.0f}",
             "Air flow (m³/h)", f"{bk.airflow_m3h:.0f}"],
            ["VSS (kg/day)", f"{bk.px_vss_kg_per_day:.1f}",
             "Sludge TSS (kg/day)", f"{bk.sludge_dry_kg_per_day:.1f}"],
        ]
        story.append(_table(bio_rows, col_widths=[4*cm, 3*cm, 4.5*cm, 3*cm]))
        story.append(Spacer(1, 0.4*cm))

    # ── SECTION 8 — CIP ───────────────────────────────────────────────────────
    cip_res = result.get("cip")
    if cip_res and cip_res.enabled:
        story.append(Paragraph("8. CIP — Cleaning-in-Place", S["h1"]))
        story.append(HRFlowable(width=W, thickness=1, color=BLUE, spaceAfter=6))
        kpis_cip = cip_res.kpis
        story.append(Paragraph(
            f"Total CIP cost: <b>€{kpis_cip.get('total_cip_cost_eur_per_year',0):.0f}/year</b>  |  "
            f"Flush water: <b>{kpis_cip.get('flush_water_m3_per_year',0):.0f} m³/year</b>",
            S["body"]
        ))

        events = kpis_cip.get("events", [])
        if events:
            ev_header = ["Type", "Chemical", "Strength (%)", "Vol/event (L)",
                         "kg/event", "Events/year", "kg/year", "€/year"]
            ev_rows   = [ev_header]
            for ev in events:
                ev_rows.append([
                    ev.get("type",""),
                    ev.get("chemical",""),
                    f"{ev.get('strength_pct',0):.2f}",
                    f"{ev.get('solution_vol_L',0):.0f}",
                    f"{ev.get('chemical_kg_per_event',0):.2f}",
                    f"{ev.get('events_per_year',0):.1f}",
                    f"{ev.get('chemical_kg_per_year',0):.1f}",
                    f"{ev.get('cost_eur_per_year',0):.0f}",
                ])
            cw_ev = [1.8*cm, 2.2*cm, 1.8*cm, 2.0*cm, 1.6*cm, 1.8*cm, 1.6*cm, 1.6*cm]
            story.append(Spacer(1, 0.2*cm))
            story.append(_table(ev_rows, col_widths=cw_ev))
        story.append(Spacer(1, 0.4*cm))

    # ── SECTION 9 — WARNINGS ─────────────────────────────────────────────────
    story.append(PageBreak())
    story.append(Paragraph("9. Warnings & Recommendations", S["h1"]))
    story.append(HRFlowable(width=W, thickness=1, color=RED, spaceAfter=6))

    if kpi.warnings:
        for w in kpi.warnings:
            story.append(Paragraph(_san(f"!  {w}"), S["warn"]))
    else:
        story.append(Paragraph("No warnings — all parameters within normal operating ranges.", S["body"]))

    story.append(Spacer(1, 1.0*cm))
    story.append(Paragraph(
        f"Report generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  "
        "Water Treatment Design Tool",
        S["small"]
    ))

    # ── BUILD ─────────────────────────────────────────────────────────────────
    doc.build(story)
    buf.seek(0)
    return buf.read()

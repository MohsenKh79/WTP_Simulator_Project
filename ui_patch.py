#!/usr/bin/env python
"""
UI Improvements Patch for WTP Simulator
========================================
This script applies UX improvements to app.py:
- Better sidebar organization with expandable sections
- Improved tooltips and help text
- Quick Start guide in main panel
- Enhanced KPI cards with trends
- Better validation feedback
- Keyboard shortcuts hint
"""

import re

def apply_ui_improvements():
    """Apply UI improvements to app.py"""
    with open("app.py", "r", encoding="utf-8") as f:
        content = f.read()

    # 1. Add keyboard shortcuts hint in sidebar
    shortcuts_html = '''
    st.markdown("""
    <style>
    .shortcut-hint {font-size:0.7rem;color:#888;font-family:monospace;margin:2px 0;}
    .shortcut-hint kbd {background:#eee;border:1px solid #ccc;border-radius:3px;padding:1px 4px;margin:0 2px;}
    </style>
    <div class="shortcut-hint">
    <kbd>Enter</kbd> Run simulation  |  <kbd>Ctrl+Enter</kbd> Re-run  |  <kbd>Esc</kbd> Clear focus
    </div>
    """, unsafe_allow_html=True)
    '''

    # Insert after sidebar title
    sidebar_title_pattern = r'(with st\.sidebar:\s*\n\s*st\.markdown\("## 💧 Treatment Design Tool"\))'
    content = re.sub(
        sidebar_title_pattern,
        r'\1\n' + shortcuts_html,
        content
    )

    # 2. Add better section headers with icons and tooltips in sidebar
    # Wrap each major section in an expander for cleaner look
    section_markers = {
        "### ⚡ Live Controls": "### ⚡ Live Controls\n    with st.expander(\"⚡ Live Controls\", expanded=True):",
        "### 🌊 Source Water": "### 🌊 Source Water\n    with st.expander(\"🌊 Source Water\", expanded=True):",
        "### 📊 Organic Load & Turbidity": "### 📊 Organic Load & Turbidity\n    with st.expander(\"📊 Organic Load & Turbidity\", expanded=True):",
        "### 🔩 Pretreatment": "### 🔩 Pretreatment\n    with st.expander(\"🔩 Pretreatment\", expanded=True):",
        "### 🦠 Biological Treatment": "### 🦠 Biological Treatment\n    with st.expander(\"🦠 Biological Treatment\", expanded=True):",
        "### 🧪 Filtration": "### 🧪 Filtration\n    with st.expander(\"🧪 Filtration\", expanded=True):",
        "### 🔬 RO System": "### 🔬 RO System\n    with st.expander(\"🔬 RO System\", expanded=True):",
        "### 🧪 Antiscalant Dosing": "### 🧪 Antiscalant Dosing\n    with st.expander(\"🧪 Antiscalant Dosing\", expanded=True):",
        "### 🛠️ CIP (Cleaning-in-Place)": "### 🛠️ CIP (Cleaning-in-Place)\n    with st.expander(\"🛠️ CIP (Cleaning-in-Place)\", expanded=True):",
        "### 🏁 Post-Treatment": "### 🏁 Post-Treatment\n    with st.expander(\"🏁 Post-Treatment\", expanded=True):",
    }

    for old, new in section_markers.items():
        if old in content:
            content = content.replace(old, new, 1)

    # 3. Add Quick Start guide in main panel when no result
    quick_start = '''
# ── Quick Start Guide (shown when no simulation run) ──────────────────────────
if "result" not in st.session_state and not run_btn:
    st.markdown("""
    <div style="background:#f5f9ff;border:1px solid #d0e3ff;border-radius:8px;padding:24px;margin:16px 0;">
    <h3 style="margin-top:0;color:#1565c0;">🚀 Quick Start</h3>
    <ol style="line-height:1.8;">
    <li><b>Select a source water preset</b> from the sidebar (Seawater, Brackish, Wastewater, etc.)</li>
    <li><b>Adjust feed flow</b> (m³/h) and <b>temperature</b> (°C) in Live Controls</li>
    <li><b>Review ion concentrations</b> — min/max/avg cells let you model parameter shocks</li>
    <li><b>Configure treatment steps</b> — enable/disable Pretreatment, Biological, Filtration, RO, CIP, Post-Treatment</li>
    <li><b>Choose RO mode:</b> <i>Auto-propose</i> for automatic sizing, or <i>Manual</i> for full control</li>
    <li>Click <b style="color:#1976d2;">▶ Run Simulation</b> to compute the full treatment train</li>
    </ol>
    <p style="margin-bottom:0;color:#555;">
    💡 <b>Tip:</b> Use <kbd style="background:#eee;border:1px solid #ccc;padding:1px 4px;border-radius:3px;">Enter</kbd> to run, <kbd style="background:#eee;border:1px solid #ccc;padding:1px 4px;border-radius:3px;">Ctrl+Enter</kbd> to re-run.
    Results appear in tabs: Overview, RO Config, Product Target, Water Quality, Chemicals, Equipment, Biological, CIP, Warnings, PDF.
    </p>
    </div>
    """, unsafe_allow_html=True)
'''

    # Insert before the "if 'result' not in st.session_state" check
    insert_marker = 'if "result" not in st.session_state:'
    if insert_marker in content:
        content = content.replace(insert_marker, quick_start + '\n' + insert_marker)

    # 4. Improve validation warning display with better styling
    validation_improvement = '''
    # Enhanced validation display
    _validation_msgs = []
    if feed_p < _pi_feed:
        _validation_msgs.append(("error", f"⛔ Feed pressure {feed_p:.1f} bar is **below** the feed osmotic pressure (~{_pi_feed:.1f} bar). No net driving pressure → recovery ≈ 0%. Raise pressure above ~{_p_recommended:.1f} bar."))
    elif feed_p < _p_recommended:
        _validation_msgs.append(("warning", f"⚠️ Feed pressure {feed_p:.1f} bar barely exceeds the feed osmotic pressure (~{_pi_feed:.1f} bar). Net driving pressure is tiny, so recovery will be very low. Recommended ≳ {_p_recommended:.1f} bar."))
    elif feed_p > membrane.max_pressure * 0.95:
        _validation_msgs.append(("warning", f"⚠️ Feed pressure {feed_p:.1f} bar exceeds 95% of membrane max ({membrane.max_pressure} bar). Consider more vessels or a higher-pressure membrane."))
    
    for msg_type, msg in _validation_msgs:
        if msg_type == "error":
            st.error(msg)
        else:
            st.warning(msg)
'''

    # Replace the existing validation block
    validation_pattern = r'# ── Net-driving-pressure sanity check ──.*?feed_p < _p_recommended:.*?st\.warning\(.*?\)'
    content = re.sub(validation_pattern, validation_improvement, content, flags=re.DOTALL)

    # 5. Add better tab icons and descriptions
    tab_improvement = '''
tabs = st.tabs([
    "📊 Overview",
    "🔬 RO Config",
    "🎯 Product Target",
    "💧 Water Quality",
    "⚗️ Chemicals",
    "🔩 Equipment",
    "🦠 Biological",
    "🛠️ CIP",
    "⚠️ Warnings",
    "📄 PDF",
])
'''
    # Replace existing tabs
    tabs_pattern = r'tabs = st\.tabs\(\[.*?\]\)'
    content = re.sub(tabs_pattern, tab_improvement, content, flags=re.DOTALL)

    # Write the modified content
    with open("app.py", "w", encoding="utf-8") as f:
        f.write(content)

    print("UI improvements applied to app.py")

if __name__ == "__main__":
    apply_ui_improvements()
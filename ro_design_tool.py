import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QTabWidget, QWidget, QVBoxLayout, QHBoxLayout,
    QTableWidget, QTableWidgetItem, QLabel, QSpinBox, QDoubleSpinBox,
    QComboBox, QPushButton, QGroupBox, QGridLayout, QHeaderView, QMessageBox,
    QTextEdit, QFileDialog, QFrame, QLineEdit, QStyledItemDelegate
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont, QColor
import matplotlib.pyplot as plt
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg
import numpy as np

from Water_Chemistry import WaterAnalysis
from membrane import MembraneDB
from RO_System import ROSystem

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet

# ------------------------------------------------------------------------------
# Modern style sheet (updated for tab widget)
# ------------------------------------------------------------------------------
MODERN_STYLE = """
QMainWindow {
    background-color: #f0f2f5;
    font-family: "Segoe UI", "Arial", sans-serif;
}
QWidget {
    background-color: #f0f2f5;
}
QGroupBox {
    font-weight: bold;
    border: 1px solid #d0d7de;
    border-radius: 8px;
    margin-top: 12px;
    padding-top: 12px;
    background-color: #ffffff;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 8px 0 8px;
    color: #1f6f8b;
}
QPushButton {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                      stop:0 #2c7da0, stop:1 #1f6f8b);
    border: none;
    border-radius: 6px;
    color: white;
    font-weight: bold;
    padding: 8px 16px;
    font-size: 12px;
}
QPushButton:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                      stop:0 #3a8cb0, stop:1 #2c7da0);
}
QPushButton:pressed {
    background-color: #1a5d76;
}
QPushButton#runButton {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                      stop:0 #2e8b57, stop:1 #1e6e46);
    font-size: 14px;
}
QPushButton#runButton:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                      stop:0 #3ca06e, stop:1 #2e8b57);
}
QPushButton#resetButton {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                      stop:0 #e67e22, stop:1 #d35400);
}
QPushButton#resetButton:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                      stop:0 #f39c12, stop:1 #e67e22);
}
QPushButton#exitButton {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                      stop:0 #c0392b, stop:1 #a93226);
}
QPushButton#exitButton:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                      stop:0 #e74c3c, stop:1 #c0392b);
}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 5px;
    background-color: white;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1px solid #2c7da0;
}
QTableWidget {
    background-color: white;
    alternate-background-color: #f8f9fc;
    gridline-color: #e2e8f0;
    border: 1px solid #d0d7de;
    border-radius: 8px;
    font-size: 12px;
}
QTableWidget::item {
    padding: 4px;
}
QHeaderView::section {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                      stop:0 #e9ecef, stop:1 #dee2e6);
    border: none;
    border-bottom: 1px solid #cbd5e1;
    font-weight: bold;
    padding: 6px;
    color: #1e2a3a;
}
QTabWidget::pane {
    border: 1px solid #d0d7de;
    border-radius: 8px;
    background-color: white;
}
QTabBar::tab {
    background-color: #e9ecef;
    border: 1px solid #d0d7de;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 8px 16px;
    margin-right: 2px;
    font-weight: bold;
    font-size: 12px;
}
QTabBar::tab:selected {
    background-color: white;
    border-bottom: 1px solid white;
}
QTabBar::tab:hover {
    background-color: #dee2e6;
}
QTextEdit {
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    background-color: #1e2a3a;
    color: #f0f2f5;
    font-family: monospace;
    font-size: 11px;
}
QLabel {
    color: #1e2a3a;
    font-size: 12px;
}
QLabel[heading="true"] {
    font-size: 16px;
    font-weight: bold;
    color: #1f6f8b;
}
QStatusBar {
    background-color: #e9ecef;
    color: #1e2a3a;
}
"""

# ------------------------------------------------------------------------------
# Numeric delegate
# ------------------------------------------------------------------------------
class NumericDelegate(QStyledItemDelegate):
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if index.column() >= 1:
            option.displayAlignment = Qt.AlignRight | Qt.AlignVCenter

# ==============================================================================
# Water Input Tab
# ==============================================================================
class WaterInputTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.autofill_notes = []
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        layout.setSpacing(12)

        top_group = QGroupBox("Water Parameters")
        top_layout = QGridLayout()
        top_layout.setVerticalSpacing(8)
        top_layout.setHorizontalSpacing(15)

        top_layout.addWidget(QLabel("Temperature (°C):"), 0, 0)
        self.temp_input = QDoubleSpinBox()
        self.temp_input.setRange(0, 45)
        self.temp_input.setValue(25.0)
        self.temp_input.setDecimals(1)
        top_layout.addWidget(self.temp_input, 0, 1)

        top_layout.addWidget(QLabel("pH:"), 0, 2)
        self.ph_input = QDoubleSpinBox()
        self.ph_input.setRange(0, 14)
        self.ph_input.setValue(7.2)
        self.ph_input.setDecimals(1)
        top_layout.addWidget(self.ph_input, 0, 3)

        top_layout.addWidget(QLabel("Target TDS (mg/L):"), 1, 0)
        self.tds_input = QDoubleSpinBox()
        self.tds_input.setRange(0, 500000)
        self.tds_input.setValue(2967)
        self.tds_input.setDecimals(0)
        top_layout.addWidget(self.tds_input, 1, 1)

        btn_layout = QHBoxLayout()
        self.load_csv_btn = QPushButton("📂 Load CSV")
        self.load_csv_btn.clicked.connect(self.load_csv)
        btn_layout.addWidget(self.load_csv_btn)

        self.auto_balance_btn = QPushButton("⚖️ Auto-Balance")
        self.auto_balance_btn.clicked.connect(self.auto_balance)
        btn_layout.addWidget(self.auto_balance_btn)

        self.validate_btn = QPushButton("✓ Validate & Fill")
        self.validate_btn.clicked.connect(self.validate_and_fill)
        btn_layout.addWidget(self.validate_btn)

        self.add_ion_btn = QPushButton("➕ Add Ion")
        self.add_ion_btn.clicked.connect(self.add_ion_row)
        btn_layout.addWidget(self.add_ion_btn)

        self.del_ion_btn = QPushButton("➖ Remove Ion")
        self.del_ion_btn.clicked.connect(self.del_ion_row)
        btn_layout.addWidget(self.del_ion_btn)

        self.clear_btn = QPushButton("🗑️ Clear All")
        self.clear_btn.clicked.connect(self.clear_all)
        btn_layout.addWidget(self.clear_btn)

        top_layout.addLayout(btn_layout, 2, 0, 1, 4)
        top_group.setLayout(top_layout)
        layout.addWidget(top_group)

        table_label = QLabel("Ion Concentrations (mg/L)")
        table_label.setProperty("heading", "true")
        layout.addWidget(table_label)

        self.ion_table = QTableWidget()
        self.ion_table.setAlternatingRowColors(True)
        self.ion_table.setMaximumHeight(300)
        self.ion_table.setColumnCount(2)
        self.ion_table.setHorizontalHeaderLabels(["Ion", "Concentration (mg/L)"])
        self.ion_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.ion_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.ion_table.setItemDelegateForColumn(1, NumericDelegate(self))

        self.default_ions = {
            'Ca': 0, 'Mg': 0, 'Na': 0, 'K': 0,
            'Cl': 0, 'SO4': 0, 'HCO3': 0, 'CO3': 0,
            'NO3': 0, 'PO4': 0, 'F': 0, 'Ba': 0,
            'Sr': 0, 'SiO2': 0, 'NH4': 0, 'B': 0
        }
        self.populate_table()
        layout.addWidget(self.ion_table)
        self.setLayout(layout)
        self.ion_table.cellChanged.connect(self.validate_cell)

    def validate_cell(self, row, col):
        if col != 1:
            return
        item = self.ion_table.item(row, col)
        if item is None:
            return
        try:
            val = float(item.text())
            item.setBackground(QColor(255, 255, 255) if val >= 0 else QColor(255, 200, 200))
        except ValueError:
            item.setBackground(QColor(255, 200, 200))

    def add_ion_row(self):
        row = self.ion_table.rowCount()
        self.ion_table.blockSignals(True)
        self.ion_table.insertRow(row)
        self.ion_table.setItem(row, 0, QTableWidgetItem("New"))
        self.ion_table.setItem(row, 1, QTableWidgetItem("0.0"))
        self.ion_table.blockSignals(False)

    def del_ion_row(self):
        current = self.ion_table.currentRow()
        if current >= 0:
            self.ion_table.removeRow(current)

    def populate_table(self, ions=None):
        if ions is None:
            ions = self.default_ions.copy()
        self.ion_table.blockSignals(True)
        self.ion_table.setRowCount(len(ions))
        for i, (ion, val) in enumerate(ions.items()):
            self.ion_table.setItem(i, 0, QTableWidgetItem(ion))
            self.ion_table.setItem(i, 1, QTableWidgetItem(f"{val:.1f}"))
        self.ion_table.blockSignals(False)

    def clear_all(self):
        self.ion_table.blockSignals(True)
        self.populate_table()
        self.tds_input.setValue(0)
        self.ion_table.blockSignals(False)

    def get_ions(self):
        ions = {}
        for i in range(self.ion_table.rowCount()):
            ion_item = self.ion_table.item(i, 0)
            val_item = self.ion_table.item(i, 1)
            if ion_item is None or val_item is None:
                continue
            ion = ion_item.text().strip()
            if not ion:
                continue
            try:
                val = float(val_item.text())
            except ValueError:
                val = 0.0
            ions[ion] = val
        return ions

    def load_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open CSV", "", "CSV Files (*.csv)")
        if path:
            try:
                water = WaterAnalysis.from_csv(path, temp_C=self.temp_input.value())
                self.temp_input.setValue(water.temp_C)
                self.ph_input.setValue(water.pH)
                self.tds_input.setValue(water.get_TDS())
                self.populate_table(water.ions)
                QMessageBox.information(self, "Success", f"Loaded TDS={water.get_TDS():.0f} mg/L")
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))

    def auto_balance(self):
        ions = self.get_ions()
        temp = self.temp_input.value()
        pH = self.ph_input.value()
        tds_target = self.tds_input.value()
        water = WaterAnalysis(temp_C=temp, pH=pH, ions=ions, complete=True)
        if tds_target > 0 and water.get_TDS() > 0 and abs(water.get_TDS() - tds_target) > 1:
            factor = tds_target / water.get_TDS()
            for ion in water.ions:
                water.ions[ion] *= factor
            water = WaterAnalysis(temp_C=temp, pH=pH, ions=water.ions, complete=True)
        self.populate_table(water.ions)

    def validate_and_fill(self):
        self.autofill_notes = []
        has_error = False
        for i in range(self.ion_table.rowCount()):
            name_item = self.ion_table.item(i, 0)
            val_item = self.ion_table.item(i, 1)
            if name_item is None or name_item.text().strip() == "":
                has_error = True
                if name_item:
                    name_item.setBackground(QColor(255, 200, 200))
            else:
                if name_item:
                    name_item.setBackground(QColor(255, 255, 255))
            if val_item is not None:
                try:
                    val = float(val_item.text())
                    if val < 0:
                        has_error = True
                        val_item.setBackground(QColor(255, 200, 200))
                    else:
                        val_item.setBackground(QColor(255, 255, 255))
                except ValueError:
                    has_error = True
                    val_item.setBackground(QColor(255, 200, 200))
        if has_error:
            QMessageBox.warning(self, "Validation Error", "Please correct red cells.")
            return False

        tds_target = self.tds_input.value()
        current_names = set()
        for i in range(self.ion_table.rowCount()):
            name = self.ion_table.item(i, 0).text().strip()
            if name:
                current_names.add(name)
        missing = [ion for ion in self.default_ions.keys() if ion not in current_names]
        if missing:
            self.ion_table.blockSignals(True)
            for ion in missing:
                row = self.ion_table.rowCount()
                self.ion_table.insertRow(row)
                self.ion_table.setItem(row, 0, QTableWidgetItem(ion))
                estimates = WaterAnalysis.estimate_missing_ions({}, tds_target)
                val = estimates.get(ion, 0.0)
                if val > 0:
                    self.autofill_notes.append(f"{ion} auto-filled as {val:.1f} mg/L")
                else:
                    self.autofill_notes.append(f"{ion} auto-filled as 0.0 mg/L")
                self.ion_table.setItem(row, 1, QTableWidgetItem(f"{val:.1f}"))
            self.ion_table.blockSignals(False)
            for i in range(self.ion_table.rowCount()):
                self.validate_cell(i, 1)
            notes_text = "\n".join(self.autofill_notes)
            QMessageBox.information(self, "Auto-Fill Complete", f"Added {len(missing)} missing ions:\n\n{notes_text}")
        else:
            QMessageBox.information(self, "Validation OK", "All expected ions present.")
        return True

    def get_water(self):
        self.autofill_notes = []
        tds_target = self.tds_input.value()
        current_names = set()
        for i in range(self.ion_table.rowCount()):
            item = self.ion_table.item(i, 0)
            if item:
                current_names.add(item.text().strip())
        missing = [ion for ion in self.default_ions.keys() if ion not in current_names]
        if missing:
            self.ion_table.blockSignals(True)
            for ion in missing:
                row = self.ion_table.rowCount()
                self.ion_table.insertRow(row)
                self.ion_table.setItem(row, 0, QTableWidgetItem(ion))
                estimates = WaterAnalysis.estimate_missing_ions({}, tds_target)
                val = estimates.get(ion, 0.0)
                if val > 0:
                    self.autofill_notes.append(f"{ion} auto-filled as {val:.1f} mg/L")
                else:
                    self.autofill_notes.append(f"{ion} auto-filled as 0.0 mg/L")
                self.ion_table.setItem(row, 1, QTableWidgetItem(f"{val:.1f}"))
            self.ion_table.blockSignals(False)
        ions = self.get_ions()
        temp = self.temp_input.value()
        pH = self.ph_input.value()
        water = WaterAnalysis(temp_C=temp, pH=pH, ions=ions, complete=True)
        if tds_target > 0 and water.get_TDS() > 0 and abs(water.get_TDS() - tds_target) > 1:
            factor = tds_target / water.get_TDS()
            for ion in water.ions:
                water.ions[ion] *= factor
            water = WaterAnalysis(temp_C=temp, pH=pH, ions=water.ions, complete=True)
        return water

    def reset(self):
        self.temp_input.setValue(25.0)
        self.ph_input.setValue(7.2)
        self.tds_input.setValue(2967)
        self.populate_table(self.default_ions.copy())

# ==============================================================================
# Configuration Tab
# ==============================================================================
class ConfigTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.membrane_db = MembraneDB('membrane.csv')
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        layout.setSpacing(15)

        g1 = QGroupBox("Membrane Element")
        g1l = QGridLayout()
        g1l.addWidget(QLabel("Type:"), 0, 0)
        self.mem_combo = QComboBox()
        self.mem_combo.addItems(list(self.membrane_db.membranes.keys()))
        g1l.addWidget(self.mem_combo, 0, 1)
        g1l.addWidget(QLabel("Temperature (°C):"), 1, 0)
        self.mem_temp = QDoubleSpinBox()
        self.mem_temp.setRange(0, 45)
        self.mem_temp.setValue(25.0)
        g1l.addWidget(self.mem_temp, 1, 1)
        g1.setLayout(g1l)
        layout.addWidget(g1)

        g2 = QGroupBox("Stage 1 Configuration")
        g2l = QGridLayout()
        g2l.addWidget(QLabel("Number of Pressure Vessels:"), 0, 0)
        self.s1_vessels = QSpinBox()
        self.s1_vessels.setRange(1, 50)
        self.s1_vessels.setValue(6)
        g2l.addWidget(self.s1_vessels, 0, 1)
        g2l.addWidget(QLabel("Elements per Vessel:"), 1, 0)
        self.s1_elements = QSpinBox()
        self.s1_elements.setRange(1, 8)
        self.s1_elements.setValue(6)
        g2l.addWidget(self.s1_elements, 1, 1)
        g2.setLayout(g2l)
        layout.addWidget(g2)

        g3 = QGroupBox("Stage 2 Configuration")
        g3l = QGridLayout()
        g3l.addWidget(QLabel("Number of Pressure Vessels:"), 0, 0)
        self.s2_vessels = QSpinBox()
        self.s2_vessels.setRange(1, 50)
        self.s2_vessels.setValue(4)
        g3l.addWidget(self.s2_vessels, 0, 1)
        g3l.addWidget(QLabel("Elements per Vessel:"), 1, 0)
        self.s2_elements = QSpinBox()
        self.s2_elements.setRange(1, 8)
        self.s2_elements.setValue(6)
        g3l.addWidget(self.s2_elements, 1, 1)
        g3.setLayout(g3l)
        layout.addWidget(g3)

        g4 = QGroupBox("Operating Conditions")
        g4l = QGridLayout()
        g4l.addWidget(QLabel("Feed Flow (m³/h):"), 0, 0)
        self.feed_flow = QDoubleSpinBox()
        self.feed_flow.setRange(1, 1000)
        self.feed_flow.setValue(56.0)
        g4l.addWidget(self.feed_flow, 0, 1)
        g4l.addWidget(QLabel("Feed Pressure (bar):"), 1, 0)
        self.feed_pressure = QDoubleSpinBox()
        self.feed_pressure.setRange(1, 100)
        self.feed_pressure.setValue(9.8)
        g4l.addWidget(self.feed_pressure, 1, 1)
        g4l.addWidget(QLabel("ERD Type:"), 2, 0)
        self.erd_combo = QComboBox()
        self.erd_combo.addItems(['none', 'turbo', 'px'])
        g4l.addWidget(self.erd_combo, 2, 1)
        g4l.addWidget(QLabel("ERD Efficiency:"), 3, 0)
        self.erd_eff = QDoubleSpinBox()
        self.erd_eff.setRange(0.1, 1.0)
        self.erd_eff.setValue(0.8)
        self.erd_eff.setSingleStep(0.05)
        g4l.addWidget(self.erd_eff, 3, 1)
        g4.setLayout(g4l)
        layout.addWidget(g4)

        layout.addStretch()
        self.setLayout(layout)

    def get_config(self):
        return {
            'membrane_name': self.mem_combo.currentText(),
            'temp_C': self.mem_temp.value(),
            's1_vessels': self.s1_vessels.value(),
            's1_elements': self.s1_elements.value(),
            's2_vessels': self.s2_vessels.value(),
            's2_elements': self.s2_elements.value(),
            'feed_flow': self.feed_flow.value(),
            'feed_pressure': self.feed_pressure.value(),
            'erd_type': self.erd_combo.currentText(),
            'erd_eff': self.erd_eff.value()
        }

    def reset(self):
        self.mem_combo.setCurrentIndex(0)
        self.mem_temp.setValue(25.0)
        self.s1_vessels.setValue(6)
        self.s1_elements.setValue(6)
        self.s2_vessels.setValue(4)
        self.s2_elements.setValue(6)
        self.feed_flow.setValue(56.0)
        self.feed_pressure.setValue(9.8)
        self.erd_combo.setCurrentIndex(0)
        self.erd_eff.setValue(0.8)

# ==============================================================================
# Results Tab (with tables)
# ==============================================================================
class ResultsTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        self.tab_widget = QTabWidget()
        self.flow_table = QTableWidget()
        self.flow_table.setAlternatingRowColors(True)
        self.flow_table.setColumnCount(7)
        self.flow_table.setHorizontalHeaderLabels(
            ["Stage", "Flow (m³/h)", "Flux (LMH)", "dP (bar)", "Pressure (bar)", "TDS (mg/L)", "Status"]
        )
        self.flow_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tab_widget.addTab(self.flow_table, "Flow Summary")

        self.ion_table = QTableWidget()
        self.ion_table.setAlternatingRowColors(True)
        self.ion_table.setColumnCount(5)
        self.ion_table.setHorizontalHeaderLabels(
            ["Ion", "Feed", "Permeate", "Conc. Stage 1", "Conc. Stage 2"]
        )
        self.ion_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tab_widget.addTab(self.ion_table, "Ion Analysis")

        self.sat_table = QTableWidget()
        self.sat_table.setAlternatingRowColors(True)
        self.sat_table.setColumnCount(4)
        self.sat_table.setHorizontalHeaderLabels(
            ["Index", "Feed", "Concentrate 1", "Concentrate 2"]
        )
        self.sat_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tab_widget.addTab(self.sat_table, "Saturation Indices")

        layout.addWidget(self.tab_widget)
        self.setLayout(layout)

    def update_results(self, result, feed_water):
        # Flow summary
        self.flow_table.setRowCount(2)
        s1 = result['stage1']
        s2 = result['stage2']
        for row, (info, conc) in enumerate([
            (s1, result['concentrate1']),
            (s2, result['concentrate2'])
        ]):
            items = [
                f"Stage {row+1}",
                f"{info['permeate_flow']:.1f}",
                f"{info['average_flux']:.1f}",
                f"{info['dp_total']:.2f}",
                f"{info['conc_pressure']:.2f}",
                f"{conc.get_TDS():.0f}",
                "; ".join(info.get('warnings', [])) or "OK"
            ]
            for j, val in enumerate(items):
                self.flow_table.setItem(row, j, QTableWidgetItem(val))
        self.flow_table.resizeRowsToContents()

        # Ion analysis
        ions = sorted(feed_water.ions.keys())
        self.ion_table.setRowCount(len(ions))
        for i, ion in enumerate(ions):
            self.ion_table.setItem(i, 0, QTableWidgetItem(ion))
            self.ion_table.setItem(i, 1, QTableWidgetItem(f"{feed_water.ions[ion]:.1f}"))
            self.ion_table.setItem(i, 2, QTableWidgetItem(f"{result['permeate'].ions.get(ion, 0):.1f}"))
            self.ion_table.setItem(i, 3, QTableWidgetItem(f"{result['concentrate1'].ions.get(ion, 0):.1f}"))
            self.ion_table.setItem(i, 4, QTableWidgetItem(f"{result['concentrate2'].ions.get(ion, 0):.1f}"))
        self.ion_table.resizeRowsToContents()

        # Saturation indices
        sat_rows = [("LSI", "LSI"), ("CaSO₄ (% sat)", "CaSO4_sat"), ("SiO₂ (% sat)", "SiO2_sat")]
        self.sat_table.setRowCount(len(sat_rows))
        for i, (label, key) in enumerate(sat_rows):
            self.sat_table.setItem(i, 0, QTableWidgetItem(label))
            for j, water in enumerate([feed_water, result['concentrate1'], result['concentrate2']], 1):
                sat = water.saturation_indices()
                val = sat.get(key)
                text = f"{val:.2f}" if val is not None else "N/A"
                self.sat_table.setItem(i, j, QTableWidgetItem(text))
        self.sat_table.resizeRowsToContents()

    def reset(self):
        self.flow_table.setRowCount(0)
        self.ion_table.setRowCount(0)
        self.sat_table.setRowCount(0)

# ==============================================================================
# System Tab (Reset & Exit)
# ==============================================================================
class SystemTab(QWidget):
    def __init__(self, main_window=None):
        super().__init__()
        self.main_window = main_window
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        layout.setSpacing(30)
        layout.setAlignment(Qt.AlignCenter)

        self.reset_btn = QPushButton("🔄 Reset All Settings")
        self.reset_btn.setObjectName("resetButton")
        self.reset_btn.setFixedSize(250, 60)
        self.reset_btn.clicked.connect(self.perform_reset)
        layout.addWidget(self.reset_btn, alignment=Qt.AlignCenter)

        self.exit_btn = QPushButton("🚪 Exit Application")
        self.exit_btn.setObjectName("exitButton")
        self.exit_btn.setFixedSize(250, 60)
        self.exit_btn.clicked.connect(self.perform_exit)
        layout.addWidget(self.exit_btn, alignment=Qt.AlignCenter)

        layout.addStretch()
        self.setLayout(layout)

    def perform_reset(self):
        reply = QMessageBox.question(self, "Confirm Reset", "Reset all inputs and clear results?",
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            if hasattr(self.main_window, 'water_tab'):
                self.main_window.water_tab.reset()
            if hasattr(self.main_window, 'config_tab'):
                self.main_window.config_tab.reset()
            if hasattr(self.main_window, 'results_tab'):
                self.main_window.results_tab.reset()
            if hasattr(self.main_window, 'log_text'):
                self.main_window.log_text.clear()
            self.main_window.last_result = None
            if hasattr(self.main_window, 'proj_name'):
                self.main_window.proj_name.setText("Salaleh Project")
            if hasattr(self.main_window, 'proj_date'):
                self.main_window.proj_date.setText("2026-05-09")
            if hasattr(self.main_window, 'trend_chart'):
                self.main_window.trend_chart.ax.clear()
                self.main_window.trend_chart.ax.set_title("No simulation run yet")
                self.main_window.trend_chart.canvas.draw()
            QMessageBox.information(self, "Reset Complete", "All settings reset.")

    def perform_exit(self):
        reply = QMessageBox.question(self, "Confirm Exit", "Exit application?",
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            QApplication.quit()

# ==============================================================================
# Trend Chart Widget
# ==============================================================================
class TrendChart(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameStyle(QFrame.StyledPanel)
        self.figure, self.ax = plt.subplots(figsize=(6, 2.8), dpi=100)
        self.figure.patch.set_facecolor('#f0f2f5')
        self.canvas = FigureCanvasQTAgg(self.figure)
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.canvas)
        self.setLayout(layout)
        self.ax.set_title("No simulation run yet")
        self.canvas.draw()

    def update_chart(self, result):
        self.ax.clear()
        stages = ['Stage 1', 'Stage 2']
        perm = [result['stage1']['permeate_flow'], result['stage2']['permeate_flow']]
        conc = [result['stage1']['concentrate_flow'], result['stage2']['concentrate_flow']]
        x = np.arange(len(stages))
        width = 0.35
        bars1 = self.ax.bar(x - width/2, perm, width, label='Permeate (m³/h)', color='#2c7da0', edgecolor='white')
        bars2 = self.ax.bar(x + width/2, conc, width, label='Concentrate (m³/h)', color='#e9c46a', edgecolor='white')
        self.ax.set_xticks(x)
        self.ax.set_xticklabels(stages)
        self.ax.set_ylabel('Flow (m³/h)', fontsize=10)
        self.ax.legend(loc='upper right', frameon=True)
        self.ax.grid(axis='y', linestyle='--', alpha=0.5)
        self.ax.set_facecolor('#f8f9fa')
        for bar in bars1:
            h = bar.get_height()
            self.ax.text(bar.get_x() + bar.get_width()/2., h + 0.5, f'{h:.1f}', ha='center', va='bottom', fontsize=9)
        for bar in bars2:
            h = bar.get_height()
            self.ax.text(bar.get_x() + bar.get_width()/2., h + 0.5, f'{h:.1f}', ha='center', va='bottom', fontsize=9)
        self.figure.tight_layout()
        self.canvas.draw()

# ==============================================================================
# Main Window with QTabWidget
# ==============================================================================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("RO Design Tool – IMS Simulator")
        self.setGeometry(50, 50, 1100, 800)
        self.last_result = None
        self.init_ui()
        self.apply_styles()

    def apply_styles(self):
        self.setStyleSheet(MODERN_STYLE)
        plt.style.use('seaborn-v0_8-darkgrid')

    def init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(12)

        # Top tab bar
        self.tab_widget = QTabWidget()
        self.water_tab = WaterInputTab()
        self.config_tab = ConfigTab()
        self.results_container = QWidget()  # holds results + chart + log
        self.init_results_container()
        self.system_tab = SystemTab(main_window=self)

        self.tab_widget.addTab(self.water_tab, "💧 Water Chemistry")
        self.tab_widget.addTab(self.config_tab, "⚙️ Configuration")
        self.tab_widget.addTab(self.results_container, "📊 Results")
        self.tab_widget.addTab(self.system_tab, "🔧 System")

        main_layout.addWidget(self.tab_widget)
        central.setLayout(main_layout)

        # Status bar
        self.statusBar().showMessage("Ready")

    def init_results_container(self):
        """Create a container for results tab containing tables, chart, log, and run/pdf buttons."""
        container = QWidget()
        layout = QVBoxLayout()
        layout.setSpacing(12)

        # Project info
        proj_group = QGroupBox("Project Information")
        proj_layout = QHBoxLayout()
        proj_layout.addWidget(QLabel("Project Name:"))
        self.proj_name = QLineEdit("Salaleh Project")
        proj_layout.addWidget(self.proj_name)
        proj_layout.addWidget(QLabel("Date:"))
        self.proj_date = QLineEdit("2026-05-09")
        proj_layout.addWidget(self.proj_date)
        proj_group.setLayout(proj_layout)
        layout.addWidget(proj_group)

        # Results tab widget (flow, ion, sat tables)
        self.results_tab = ResultsTab()
        layout.addWidget(self.results_tab, 2)

        # Trend chart
        self.trend_chart = TrendChart()
        layout.addWidget(self.trend_chart, 1)

        # Log
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(100)
        self.log_text.setPlaceholderText("Simulation log...")
        layout.addWidget(self.log_text)

        # Buttons
        btn_layout = QHBoxLayout()
        self.run_btn = QPushButton("▶ Run Simulation")
        self.run_btn.setObjectName("runButton")
        self.run_btn.clicked.connect(self.run_simulation)
        btn_layout.addWidget(self.run_btn)

        self.pdf_btn = QPushButton("📄 Export PDF Report")
        self.pdf_btn.clicked.connect(self.export_pdf)
        btn_layout.addWidget(self.pdf_btn)
        layout.addLayout(btn_layout)

        container.setLayout(layout)
        self.results_container = container

    def log(self, msg):
        self.log_text.append(msg)
        self.statusBar().showMessage(msg[:80])

    def run_simulation(self):
        try:
            self.log_text.clear()
            self.log("Starting simulation...")
            water = self.water_tab.get_water()
            if self.water_tab.autofill_notes:
                self.log("Auto-filled missing ions:")
                for note in self.water_tab.autofill_notes:
                    self.log(f"  • {note}")

            self.log(f"Feed TDS = {water.get_TDS():.0f} mg/L, pH = {water.pH}")
            config = self.config_tab.get_config()
            db = MembraneDB('membrane.csv')
            mem = db.get(config['membrane_name'])
            if mem is None:
                raise ValueError(f"Membrane {config['membrane_name']} not found")
            system = ROSystem(mem, temp_C=config['temp_C'],
                              stage1_vessels=config['s1_vessels'], stage1_elements=config['s1_elements'],
                              stage2_vessels=config['s2_vessels'], stage2_elements=config['s2_elements'],
                              erd_type=config['erd_type'], erd_efficiency=config['erd_eff'])
            result = system.run(config['feed_flow'], config['feed_pressure'], water)
            self.last_result = result
            self.results_tab.update_results(result, water)
            self.trend_chart.update_chart(result)
            self.log(f"Total permeate: {result['total_permeate_flow']:.1f} m³/h")
            self.log(f"Overall recovery: {result['recovery']:.1f} %")
            self.log(f"Specific energy: {result['specific_energy']:.3f} kWh/m³")
            for w in result['warnings']:
                self.log(f"⚠ WARNING: {w}")
            if not result['warnings']:
                self.log("Simulation completed successfully.")
        except Exception as e:
            self.log(f"❌ ERROR: {e}")
            QMessageBox.critical(self, "Error", str(e))

    def export_pdf(self):
        if self.last_result is None:
            QMessageBox.warning(self, "No Data", "Please run a simulation first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save PDF Report", "", "PDF Files (*.pdf)")
        if not path:
            return
        try:
            water = self.water_tab.get_water()
            config = self.config_tab.get_config()
            result = self.last_result
            doc = SimpleDocTemplate(path, pagesize=A4, leftMargin=40, rightMargin=40)
            elems = []
            styles = getSampleStyleSheet()
            title_style = styles['Title']
            title_style.textColor = colors.HexColor('#1f6f8b')
            elems.append(Paragraph("RO System Design Report", title_style))
            elems.append(Spacer(1, 12))

            info_data = [
                ["Project:", self.proj_name.text()],
                ["Date:", self.proj_date.text()],
                ["Membrane:", config['membrane_name']],
                ["Feed flow:", f"{config['feed_flow']:.2f} m³/h"],
                ["Feed pressure:", f"{config['feed_pressure']:.1f} bar"],
                ["Temperature:", f"{config['temp_C']:.1f} °C"],
                ["Feed pH:", f"{water.pH:.2f}"],
                ["ERD type:", config['erd_type']],
                ["Specific energy:", f"{result['specific_energy']:.3f} kWh/m³"],
            ]
            info_tbl = Table(info_data, colWidths=[100, 250])
            info_tbl.setStyle(TableStyle([
                ('FONTNAME', (0,0), (-1,-1), 'Helvetica-Bold'),
                ('BACKGROUND', (0,0), (0,-1), colors.Color(0.95, 0.95, 0.95)),
                ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
                ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ]))
            elems.append(info_tbl)
            elems.append(Spacer(1, 20))

            # Flow summary
            elems.append(Paragraph("Flow Summary", styles['Heading2']))
            flow_data = [["Stage", "Permeate (m³/h)", "Concentrate (m³/h)", "Flux (LMH)", "dP (bar)", "TDS (mg/L)"]]
            for i, (info, conc) in enumerate([(result['stage1'], result['concentrate1']),
                                              (result['stage2'], result['concentrate2'])]):
                flow_data.append([
                    f"Stage {i+1}",
                    f"{info['permeate_flow']:.1f}",
                    f"{info['concentrate_flow']:.1f}",
                    f"{info['average_flux']:.1f}",
                    f"{info['dp_total']:.2f}",
                    f"{conc.get_TDS():.0f}"
                ])
            ft = Table(flow_data, colWidths=[60, 80, 80, 60, 50, 70])
            ft.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,0), colors.Color(0.8, 0.8, 0.8)),
                ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
                ('ALIGN', (1,1), (-1,-1), 'RIGHT'),
            ]))
            elems.append(ft)
            elems.append(Spacer(1, 20))

            # Ion analysis
            elems.append(Paragraph("Ion Analysis (mg/L)", styles['Heading2']))
            ions = sorted(water.ions.keys())
            ion_data = [["Ion", "Feed", "Permeate", "Conc. Stage 1", "Conc. Stage 2"]]
            for ion in ions:
                ion_data.append([
                    ion,
                    f"{water.ions[ion]:.1f}",
                    f"{result['permeate'].ions.get(ion,0):.1f}",
                    f"{result['concentrate1'].ions.get(ion,0):.1f}",
                    f"{result['concentrate2'].ions.get(ion,0):.1f}"
                ])
            it = Table(ion_data, colWidths=[60, 60, 60, 80, 80])
            it.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,0), colors.Color(0.8, 0.8, 0.8)),
                ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
                ('ALIGN', (1,1), (-1,-1), 'RIGHT'),
            ]))
            elems.append(it)
            elems.append(Spacer(1, 20))

            # Saturation indices
            elems.append(Paragraph("Saturation Indices", styles['Heading2']))
            sat_data = [["Index", "Feed", "Conc. Stage 1", "Conc. Stage 2"]]
            for label, key in [("LSI", "LSI"), ("CaSO₄ (% sat)", "CaSO4_sat"), ("SiO₂ (% sat)", "SiO2_sat")]:
                row = [label]
                for w in [water, result['concentrate1'], result['concentrate2']]:
                    val = w.saturation_indices().get(key)
                    row.append(f"{val:.2f}" if val is not None else "N/A")
                sat_data.append(row)
            st = Table(sat_data, colWidths=[100, 80, 80, 80])
            st.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,0), colors.Color(0.8, 0.8, 0.8)),
                ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
                ('ALIGN', (1,1), (-1,-1), 'RIGHT'),
            ]))
            elems.append(st)

            if result['warnings']:
                elems.append(Spacer(1, 20))
                elems.append(Paragraph("Warnings", styles['Heading2']))
                for w in result['warnings']:
                    elems.append(Paragraph(f"⚠ {w}", styles['Normal']))

            doc.build(elems)
            self.log("PDF report exported successfully.")
            QMessageBox.information(self, "Export Successful", f"PDF saved to:\n{path}")
        except Exception as e:
            self.log(f"PDF export error: {e}")
            QMessageBox.critical(self, "Export Error", str(e))

# ==============================================================================
def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())

if __name__ == '__main__':
    main()
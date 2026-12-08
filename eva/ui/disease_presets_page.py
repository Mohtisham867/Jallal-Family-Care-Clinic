"""
Disease presets: save common multi-drug regimens and auto-load them
when a matching diagnosis is typed on the prescription page.
"""

from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QCompleter, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QTableWidget, QVBoxLayout, QWidget,
)

from eva.core.config import DRUG_TYPE_OPTIONS
from eva.core.database import DiseasePreset, Drug, SessionLocal
from eva.core.settings import SettingsManager
from eva.core.styles import style_completer_popup
from eva.ui.widgets import enable_custom_drug_type

class DiseasePresetsPage(QWidget):
    def __init__(self, settings: SettingsManager):
        super().__init__()
        self.settings = settings
        self.session = SessionLocal()
        self.preset_rows = []   # parallel list of row-widget bundles
        self.setup_ui()

    def setup_ui(self):
        presets_layout = QVBoxLayout(self)
        presets_layout.setContentsMargins(20, 16, 20, 16)
        presets_layout.setSpacing(14)

        dp_title = QLabel("Disease Presets")
        dp_title.setObjectName("PageTitle")
        presets_layout.addWidget(dp_title)

        preset_top = QHBoxLayout()
        self.disease_combo = QComboBox()
        self.disease_combo.setEditable(True)
        self.disease_combo.setMinimumWidth(300)
        self.disease_combo.setMinimumHeight(42)
        self.disease_combo.setPlaceholderText("Select or type disease...")
        self.load_disease_list()
        self.disease_combo.currentTextChanged.connect(self.load_preset_for_disease)
        preset_top.addWidget(QLabel("Disease:"))
        preset_top.addWidget(self.disease_combo)
        preset_top.addStretch()
        presets_layout.addLayout(preset_top)

        self.preset_drugs_table = QTableWidget(0, 8)
        self.preset_drugs_table.setHorizontalHeaderLabels(
            ["Type", "Drug Name", "Dosage", "Times/Day", "Time", "Meal", "Duration (days)", "N"])
        self.preset_drugs_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.preset_drugs_table.setMinimumHeight(220)
        presets_layout.addWidget(self.preset_drugs_table, 1)

        preset_btn_layout = QHBoxLayout()
        add_row_btn = QPushButton("Add Drug Row")
        add_row_btn.setMinimumHeight(42)
        add_row_btn.clicked.connect(self.add_preset_drug_row)
        save_preset_btn = QPushButton("Save Preset")
        save_preset_btn.setMinimumHeight(42)
        save_preset_btn.clicked.connect(self.save_preset)
        preset_btn_layout.addWidget(add_row_btn)
        preset_btn_layout.addWidget(save_preset_btn)
        preset_btn_layout.addStretch()
        presets_layout.addLayout(preset_btn_layout)

    def load_disease_list(self):
        self.disease_combo.clear()
        diseases = self.session.query(DiseasePreset.disease_name).distinct().all()
        self.session.commit()  # close the read transaction — see PharmacyPage.load_drugs() note
        for d in diseases:
            self.disease_combo.addItem(d[0])

    def get_drug_names(self):
        names = [d.name for d in self.session.query(Drug).all()]
        self.session.commit()  # close the read transaction — see PharmacyPage.load_drugs() note
        return names

    def load_preset_for_disease(self, disease_name):
        self.preset_drugs_table.setRowCount(0)
        self.preset_rows = []
        if not disease_name:
            return
        preset = self.session.query(DiseasePreset).filter_by(disease_name=disease_name).first()
        self.session.commit()  # close the read transaction — see PharmacyPage.load_drugs() note
        if preset:
            try:
                drugs = json.loads(preset.drugs_json)
            except (json.JSONDecodeError, TypeError):
                drugs = []
            for drug in drugs:
                self._add_preset_row(drug)
    def _add_preset_row(self, drug_dict=None):
        row_idx = self.preset_drugs_table.rowCount()
        self.preset_drugs_table.insertRow(row_idx)
        self.preset_drugs_table.setRowHeight(row_idx, 36)
        type_combo = QComboBox()
        type_combo.addItems(DRUG_TYPE_OPTIONS)
        enable_custom_drug_type(type_combo)

        name_combo = QComboBox()
        name_combo.setEditable(True)
        name_combo.addItems(self.get_drug_names())
        name_combo.setCurrentText("")
        name_combo.setInsertPolicy(QComboBox.NoInsert)
        name_combo.completer().setCompletionMode(QCompleter.PopupCompletion)
        name_combo.completer().setFilterMode(Qt.MatchContains)
        name_combo.completer().setCaseSensitivity(Qt.CaseInsensitive)
        style_completer_popup(name_combo.completer(), self.settings)

        dosage_edit = QLineEdit()
        times_spin = QSpinBox()
        times_spin.setRange(1, 10)

        time_combo = QComboBox()
        time_combo.addItems(["Morning", "Afternoon", "Evening", "As needed", "."])

        meal_combo = QComboBox()
        meal_combo.addItems(["before meal", "after meal", "with meal", "either"])

        duration_spin = QSpinBox()
        duration_spin.setRange(1, 9999)
        duration_spin.setValue(7)

        N_spin = QSpinBox()
        N_spin.setRange(1, 1000)
        N_spin.setValue(1)

        bundle = {
            "type": type_combo,
            "name": name_combo,
            "dosage": dosage_edit,
            "times": times_spin,
            "time": time_combo,
            "meal": meal_combo,
            "duration": duration_spin,
            "N": N_spin
        }

        def do_autofill():
            self._autofill_preset_row(bundle)

        name_combo.activated.connect(lambda _: do_autofill())
        name_combo.lineEdit().editingFinished.connect(do_autofill)

        self.preset_drugs_table.setCellWidget(row_idx, 0, type_combo)
        self.preset_drugs_table.setCellWidget(row_idx, 1, name_combo)
        self.preset_drugs_table.setCellWidget(row_idx, 2, dosage_edit)
        self.preset_drugs_table.setCellWidget(row_idx, 3, times_spin)
        self.preset_drugs_table.setCellWidget(row_idx, 4, time_combo)
        self.preset_drugs_table.setCellWidget(row_idx, 5, meal_combo)
        self.preset_drugs_table.setCellWidget(row_idx, 6, duration_spin)
        self.preset_drugs_table.setCellWidget(row_idx, 7, N_spin)

        if drug_dict:
            t_idx = type_combo.findText(drug_dict.get("type", ""))
            if t_idx >= 0:
                type_combo.setCurrentIndex(t_idx)
            elif drug_dict.get("type"):
                type_combo.setCurrentText(drug_dict.get("type"))
            else:
                type_combo.setCurrentIndex(0)
            name_combo.setCurrentText(drug_dict.get("name", ""))
            dosage_edit.setText(drug_dict.get("dosage", ""))
            times_spin.setValue(drug_dict.get("times", 1))

            time_idx = time_combo.findText(drug_dict.get("time", "Morning"))
            if time_idx >= 0:
                time_combo.setCurrentIndex(time_idx)

            meal_combo.setCurrentText(drug_dict.get("meal", "either"))
            duration_spin.setValue(drug_dict.get("duration", 7))
            N_spin.setValue(drug_dict.get("N", 1))

        self.preset_rows.append(bundle)
        self.preset_drugs_table.setRowHeight(row_idx, 36)
    def _autofill_preset_row(self, bundle):
        drug_name = bundle["name"].currentText().strip()
        if not drug_name:
            return
        drug = self.session.query(Drug).filter(Drug.name.ilike(drug_name)).first()
        self.session.commit()  # close the read transaction — see PharmacyPage.load_drugs() note
        if not drug:
            return
        t_idx = bundle["type"].findText(drug.drug_type or "")
        if t_idx >= 0:
            bundle["type"].setCurrentIndex(t_idx)
        elif drug.drug_type:
            bundle["type"].setCurrentText(drug.drug_type)
        else:
            bundle["type"].setCurrentIndex(0)
        bundle["dosage"].setText(drug.dosage or "")
        tl = getattr(drug, "times_left", None) or drug.times_per_day or 1
        bundle["times"].setValue(tl)
        tod = getattr(drug, "time_of_day", None) or "Morning"
        t_idx = bundle["time"].findText(tod)
        if t_idx >= 0:
            bundle["time"].setCurrentIndex(t_idx)
        m_idx = bundle["meal"].findText(drug.before_after_meal or "either")
        if m_idx >= 0:
            bundle["meal"].setCurrentIndex(m_idx)
        if drug.duration_days:
            bundle["duration"].setValue(drug.duration_days)
        if getattr(drug, "N", None):
            bundle["N"].setValue(drug.N)

    def add_preset_drug_row(self):
        self._add_preset_row()

    def save_preset(self):
        disease = self.disease_combo.currentText().strip()
        if not disease:
            QMessageBox.warning(self, "Missing", "Enter a disease name.")
            return
        rows = []
        for bundle in self.preset_rows:
            name = bundle["name"].currentText().strip()
            if not name:
                continue
            rows.append({
                "type": bundle["type"].currentText(),
                "name": name,
                "dosage": bundle["dosage"].text(),
                "times": bundle["times"].value(),
                "time": bundle["time"].currentText(),
                "meal": bundle["meal"].currentText(),
                "duration": bundle["duration"].value(),
                "N": bundle["N"].value()
            })
        preset = self.session.query(DiseasePreset).filter_by(disease_name=disease).first()
        if not preset:
            preset = DiseasePreset(disease_name=disease)
            self.session.add(preset)
        preset.drugs_json = json.dumps(rows)
        self.session.commit()
        QMessageBox.information(self, "Saved", f"Preset for '{disease}' saved.")
        self.load_disease_list()
        self.disease_combo.setCurrentText(disease)
# ----------------------------------------------------------------------

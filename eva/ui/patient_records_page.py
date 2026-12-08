"""
Patient Records & Visit History page.

Allows searching patients by name, phone number, or patient ID (JFC-xxxx),
viewing full visit history, editing patient demographics without altering
previous consultations, creating new consultations for existing patients,
and previewing/reprinting/exporting any past prescription slip.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from sqlalchemy import func

from eva.core.config import AGE_UNIT_OPTIONS, BLOOD_GROUP_OPTIONS, GENDER_OPTIONS
from eva.core.database import (
    Patient,
    PrescriptionRecord,
    SessionLocal,
    format_age,
)
from eva.core.settings import SettingsManager
from eva.core.slip_renderer import (
    SlipData,
    export_slip_via_dialog,
    print_slip_via_dialog,
)
from eva.core.utils import log_error
from eva.ui.slip_preview import SlipPreviewDialog


class EditPatientDialog(QDialog):
    """Modal editor for updating registered patient details safely."""

    def __init__(self, patient_db_id: int, parent=None) -> None:
        super().__init__(parent)
        self.patient_db_id = patient_db_id
        self.setWindowTitle("Edit Patient Information")
        self.setModal(True)
        self.setMinimumWidth(440)

        session = SessionLocal()
        try:
            patient = session.get(Patient, patient_db_id)
        finally:
            session.close()
        if patient is None:
            raise ValueError("Patient record not found.")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.pid_edit = QLineEdit(patient.patient_id)
        self.pid_edit.setReadOnly(True)
        self.pid_edit.setToolTip("Unique Patient ID cannot be duplicated or reassigned.")

        self.name_edit = QLineEdit(patient.full_name or "")
        age_wrap = QWidget()
        age_lay = QHBoxLayout(age_wrap)
        age_lay.setContentsMargins(0, 0, 0, 0)
        age_lay.setSpacing(6)
        self.age_spin = QSpinBox()
        self.age_spin.setRange(0, 150)
        self.age_spin.setSpecialValueText("—")
        self.age_spin.setValue(int(patient.age_value or 0))
        self.age_unit_combo = QComboBox()
        self.age_unit_combo.addItems(AGE_UNIT_OPTIONS)
        self.age_unit_combo.setCurrentText(patient.age_unit or "Years")
        age_lay.addWidget(self.age_spin, 1)
        age_lay.addWidget(self.age_unit_combo, 1)

        self.gender_combo = QComboBox()
        self.gender_combo.addItems(GENDER_OPTIONS)
        self.gender_combo.setCurrentText(patient.gender or "Male")

        self.cnic_edit = QLineEdit(patient.cnic or "")
        self.phone_edit = QLineEdit(patient.phone or "")
        self.blood_combo = QComboBox()
        self.blood_combo.addItems(BLOOD_GROUP_OPTIONS)
        self.blood_combo.setCurrentText(patient.blood_group or "")
        self.address_edit = QLineEdit(patient.address or "")

        form.addRow("Patient ID:", self.pid_edit)
        form.addRow("Full Name *:", self.name_edit)
        form.addRow("Age:", age_wrap)
        form.addRow("Gender:", self.gender_combo)
        form.addRow("Phone:", self.phone_edit)
        form.addRow("CNIC (Optional):", self.cnic_edit)
        form.addRow("Blood Group:", self.blood_combo)
        form.addRow("Address:", self.address_edit)
        layout.addLayout(form)

        note = QLabel(
            "Note: Updating patient information preserves all previously saved consultation records."
        )
        note.setObjectName("MutedLabel")
        note.setWordWrap(True)
        layout.addWidget(note)

        btns = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save Changes")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._save)
        btns.addStretch()
        btns.addWidget(cancel_btn)
        btns.addWidget(save_btn)
        layout.addLayout(btns)

    def _save(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Validation Error", "Patient full name is required.")
            return
        session = SessionLocal()
        try:
            patient = session.get(Patient, self.patient_db_id)
            if patient is None:
                QMessageBox.critical(self, "Error", "Patient record not found.")
                return
            patient.full_name = name
            patient.age_value = self.age_spin.value() or None
            patient.age_unit = self.age_unit_combo.currentText()
            patient.gender = self.gender_combo.currentText()
            patient.cnic = self.cnic_edit.text().strip()
            patient.phone = self.phone_edit.text().strip()
            patient.blood_group = self.blood_combo.currentText().strip()
            patient.address = self.address_edit.text().strip()
            patient.updated_at = datetime.now().isoformat()
            session.commit()
            self.accept()
        except Exception as e:
            session.rollback()
            log_error("EditPatientDialog._save failed", e)
            QMessageBox.critical(self, "Error", f"Could not update patient:\n{e}")
        finally:
            session.close()


class PatientRecordsPage(QWidget):
    start_consultation_for_patient = Signal(int)

    def __init__(self, settings: SettingsManager) -> None:
        super().__init__()
        self.settings = settings
        self._patient_ids: List[int] = []
        self._visit_ids: List[int] = []
        self._selected_patient_db_id: Optional[int] = None
        self._setup_ui()
        self.refresh_patients()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(9)

        # Top header + search
        top = QHBoxLayout()
        top.setSpacing(12)
        title = QLabel("Patient Records")
        title.setObjectName("PageTitle")
        top.addWidget(title)
        top.addStretch()

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search by name, phone or patient ID")
        self.search_edit.setAccessibleName("Search patient records")
        self.search_edit.setMinimumWidth(220)
        self.search_edit.setMinimumHeight(34)
        self.search_edit.textChanged.connect(self.refresh_patients)
        top.addWidget(self.search_edit)

        clear_search = QPushButton("Clear")
        clear_search.setMinimumHeight(34)
        clear_search.clicked.connect(lambda: self.search_edit.clear())
        top.addWidget(clear_search)
        root.addLayout(top)

        splitter = QSplitter(Qt.Vertical)

        # Top half: Registered Patients table
        patients_card = QFrame()
        patients_card.setObjectName("CardPanel")
        pl = QVBoxLayout(patients_card)
        pl.setContentsMargins(14, 12, 14, 12)
        pl.setSpacing(8)

        ph = QHBoxLayout()
        p_lbl = QLabel("Registered Patients")
        p_lbl.setObjectName("SectionTitle")
        ph.addWidget(p_lbl)
        self.count_label = QLabel("0 patients")
        self.count_label.setObjectName("MutedLabel")
        ph.addWidget(self.count_label)
        ph.addStretch()

        self.edit_patient_btn = QPushButton("Edit Patient")
        self.edit_patient_btn.clicked.connect(self._edit_selected_patient)

        self.new_visit_btn = QPushButton("+ New Consultation")
        self.new_visit_btn.setObjectName("PrimaryButton")
        self.new_visit_btn.clicked.connect(self._start_new_consultation)

        ph.addWidget(self.edit_patient_btn)
        ph.addWidget(self.new_visit_btn)
        pl.addLayout(ph)

        self.patients_table = QTableWidget(0, 7)
        self.patients_table.setHorizontalHeaderLabels(
            ["Patient ID", "Full Name", "Age / Gender", "Phone", "CNIC", "Blood", "Visits"]
        )
        self.patients_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.patients_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.patients_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.patients_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.patients_table.setAlternatingRowColors(True)
        self.patients_table.verticalHeader().setVisible(False)
        self.patients_table.itemSelectionChanged.connect(self._on_patient_selected)
        pl.addWidget(self.patients_table, 1)
        self.no_patients_lbl = QLabel()
        self.no_patients_lbl.setObjectName("MutedLabel")
        self.no_patients_lbl.setAlignment(Qt.AlignCenter)
        pl.addWidget(self.no_patients_lbl, 1)
        splitter.addWidget(patients_card)

        # Bottom half: Selected patient's consultation history
        history_card = QFrame()
        history_card.setObjectName("CardPanel")
        hl = QVBoxLayout(history_card)
        hl.setContentsMargins(14, 12, 14, 12)
        hl.setSpacing(8)

        hh = QHBoxLayout()
        self.history_title = QLabel("Consultation History")
        self.history_title.setObjectName("SectionTitle")
        self.history_title.setTextFormat(Qt.PlainText)
        self.history_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        hh.addWidget(self.history_title, 1)

        self.preview_btn = QPushButton("Preview Slip")
        self.preview_btn.setObjectName("SecondaryAccentButton")
        self.preview_btn.clicked.connect(self._preview_selected_visit)

        self.reprint_btn = QPushButton("Reprint")
        self.reprint_btn.setObjectName("PrimaryButton")
        self.reprint_btn.clicked.connect(self._reprint_selected_visit)

        self.pdf_btn = QPushButton("Export PDF")
        self.pdf_btn.clicked.connect(self._export_selected_visit_pdf)

        hh.addWidget(self.preview_btn)
        hh.addWidget(self.reprint_btn)
        hh.addWidget(self.pdf_btn)
        hl.addLayout(hh)

        self.visits_table = QTableWidget(0, 5)
        self.visits_table.setHorizontalHeaderLabels(
            ["Visit Date", "Clinical Diagnosis", "Vitals", "Medications", "Lab Tests"]
        )
        self.visits_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.visits_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.visits_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.visits_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.visits_table.setAlternatingRowColors(True)
        self.visits_table.verticalHeader().setVisible(False)
        self.visits_table.doubleClicked.connect(lambda _: self._preview_selected_visit())
        self.visits_table.itemSelectionChanged.connect(self._update_action_buttons)
        hl.addWidget(self.visits_table, 1)
        self.no_visits_lbl = QLabel("Select a patient to view their consultations.")
        self.no_visits_lbl.setObjectName("MutedLabel")
        self.no_visits_lbl.setAlignment(Qt.AlignCenter)
        hl.addWidget(self.no_visits_lbl, 1)
        splitter.addWidget(history_card)

        splitter.setSizes([340, 300])
        root.addWidget(splitter, 1)

    def refresh_patients(self) -> None:
        query = self.search_edit.text().strip()
        session = SessionLocal()
        try:
            q = session.query(Patient)
            if query:
                like = f"%{query}%"
                q = q.filter(
                    (Patient.full_name.ilike(like))
                    | (Patient.phone.ilike(like))
                    | (Patient.patient_id.ilike(like))
                )
            patients = q.order_by(Patient.id.desc()).limit(500).all()
            patient_ids = [p.id for p in patients]
            visit_counts = {}
            if patient_ids:
                rows = (
                    session.query(
                        PrescriptionRecord.patient_db_id,
                        func.count(PrescriptionRecord.id),
                    )
                    .filter(PrescriptionRecord.patient_db_id.in_(patient_ids))
                    .group_by(PrescriptionRecord.patient_db_id)
                    .all()
                )
                visit_counts = {pid: int(cnt) for pid, cnt in rows if pid is not None}
        finally:
            session.close()

        selected_id = self._selected_patient_db_id
        self.patients_table.blockSignals(True)
        self._patient_ids = [p.id for p in patients]
        self.count_label.setText(f"({len(patients)} shown)")
        self.patients_table.setVisible(bool(patients))
        self.no_patients_lbl.setText("No patients match your search." if query else "No patients registered yet.")
        self.no_patients_lbl.setVisible(not patients)
        self.patients_table.setRowCount(len(patients))
        for i, p in enumerate(patients):
            age_s = format_age(p.age_value, p.age_unit or "Years") or "—"
            self.patients_table.setItem(i, 0, QTableWidgetItem(p.patient_id))
            self.patients_table.setItem(i, 1, QTableWidgetItem(p.full_name))
            self.patients_table.setItem(i, 2, QTableWidgetItem(f"{age_s} / {p.gender}"))
            self.patients_table.setItem(i, 3, QTableWidgetItem(p.phone or "—"))
            self.patients_table.setItem(i, 4, QTableWidgetItem(p.cnic or "—"))
            self.patients_table.setItem(i, 5, QTableWidgetItem(p.blood_group or "—"))
            self.patients_table.setItem(i, 6, QTableWidgetItem(str(visit_counts.get(p.id, 0))))

        # Re-select active patient if present, else select first
        if selected_id in self._patient_ids:
            idx = self._patient_ids.index(selected_id)
            self.patients_table.selectRow(idx)
        elif patients:
            self.patients_table.selectRow(0)
        self.patients_table.blockSignals(False)
        self._on_patient_selected()

    def _on_patient_selected(self) -> None:
        rows = self.patients_table.selectionModel().selectedRows()
        if not rows:
            self._selected_patient_db_id = None
            self.history_title.setText("Consultation History")
            self.history_title.setToolTip("")
            self.visits_table.setRowCount(0)
            self._visit_ids = []
            self.visits_table.hide()
            self.no_visits_lbl.setText("Select a patient to view their consultations.")
            self.no_visits_lbl.show()
        else:
            self._selected_patient_db_id = self._patient_ids[rows[0].row()]
            self._load_visits_for_patient(self._selected_patient_db_id)
        self._update_action_buttons()

    def _update_action_buttons(self) -> None:
        has_patient = self._selected_patient_db_id is not None
        self.edit_patient_btn.setEnabled(has_patient)
        self.new_visit_btn.setEnabled(has_patient)
        has_visit = bool(self.visits_table.selectionModel().selectedRows())
        for button in (self.preview_btn, self.reprint_btn, self.pdf_btn):
            button.setEnabled(has_visit)

    def _load_visits_for_patient(self, patient_db_id: int) -> None:
        session = SessionLocal()
        try:
            patient = session.get(Patient, patient_db_id)
            visits = (
                session.query(PrescriptionRecord)
                .filter(PrescriptionRecord.patient_db_id == patient_db_id)
                .order_by(PrescriptionRecord.date.desc(), PrescriptionRecord.id.desc())
                .all()
            )
        finally:
            session.close()

        if patient:
            title = f"Consultation History · {patient.full_name} ({patient.patient_id})"
            self.history_title.setText(title)
            self.history_title.setToolTip(title)
        self._visit_ids = [v.id for v in visits]
        self.visits_table.setRowCount(len(visits))
        for i, v in enumerate(visits):
            vitals_parts = []
            if v.vital_bp:
                vitals_parts.append(f"BP:{v.vital_bp}")
            if v.vital_temp:
                vitals_parts.append(f"T:{v.vital_temp}")
            if getattr(v, "vital_weight", ""):
                vitals_parts.append(f"Wt:{v.vital_weight}")
            if getattr(v, "vital_bsr", ""):
                vitals_parts.append(f"BSR:{v.vital_bsr}")
            if v.vital_hr:
                vitals_parts.append(f"P:{v.vital_hr}")
            vitals_str = " | ".join(vitals_parts) if vitals_parts else "—"

            meds_count = 0
            meds_preview = "—"
            try:
                meds = json.loads(v.drugs_json or "[]")
                if isinstance(meds, list) and meds:
                    meds_count = len(meds)
                    names = [str(m.get("name", "")).strip() for m in meds if m.get("name")]
                    meds_preview = f"{meds_count}: " + ", ".join(names[:3])
                    if len(names) > 3:
                        meds_preview += "..."
            except Exception:
                pass

            self.visits_table.setItem(i, 0, QTableWidgetItem(v.date or "—"))
            self.visits_table.setItem(
                i, 1, QTableWidgetItem((v.diagnosis or "—").splitlines()[0])
            )
            self.visits_table.setItem(i, 2, QTableWidgetItem(vitals_str))
            self.visits_table.setItem(i, 3, QTableWidgetItem(meds_preview))
            self.visits_table.setItem(
                i, 4, QTableWidgetItem((getattr(v, "lab_tests", "") or "—").splitlines()[0])
            )
        if visits:
            self.visits_table.selectRow(0)
        self.visits_table.setVisible(bool(visits))
        self.no_visits_lbl.setText("No consultations recorded for this patient.")
        self.no_visits_lbl.setVisible(not visits)

    def _edit_selected_patient(self) -> None:
        if self._selected_patient_db_id is None:
            QMessageBox.information(self, "No Selection", "Please select a patient first.")
            return
        dlg = EditPatientDialog(self._selected_patient_db_id, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self.refresh_patients()

    def _start_new_consultation(self) -> None:
        if self._selected_patient_db_id is None:
            QMessageBox.information(self, "No Selection", "Please select a patient first.")
            return
        self.start_consultation_for_patient.emit(self._selected_patient_db_id)

    def _get_selected_visit(self) -> Optional[PrescriptionRecord]:
        rows = self.visits_table.selectionModel().selectedRows()
        if not rows:
            QMessageBox.information(
                self, "No Consultation Selected", "Select a consultation record from the history list."
            )
            return None
        vid = self._visit_ids[rows[0].row()]
        session = SessionLocal()
        try:
            return session.get(PrescriptionRecord, vid)
        finally:
            session.close()

    def _preview_selected_visit(self) -> None:
        rec = self._get_selected_visit()
        if rec is None:
            return
        data = SlipData.from_record(rec, self.settings)
        dlg = SlipPreviewDialog(data, self.settings, parent=self)
        dlg.exec()

    def _reprint_selected_visit(self) -> None:
        rec = self._get_selected_visit()
        if rec is None:
            return
        data = SlipData.from_record(rec, self.settings)
        if print_slip_via_dialog(self, data, self.settings):
            QMessageBox.information(self, "Printed", "Prescription slip sent to printer.")

    def _export_selected_visit_pdf(self) -> None:
        rec = self._get_selected_visit()
        if rec is None:
            return
        data = SlipData.from_record(rec, self.settings)
        export_slip_via_dialog(self, data, self.settings)

"""
New Consultation & Patient Registration page.

Supports registering a new patient (auto-generating JFC-1001+) or loading
an existing patient, entering optional vital signs, manual clinical notes
and medications (no automated medicine recommendations), previewing,
printing, and saving to the local SQLite database.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import List, Optional

from PySide6.QtCore import QDate, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from eva.core.config import (
    AGE_UNIT_OPTIONS,
    BLOOD_GROUP_OPTIONS,
    DRAFT_PATH,
    DRUG_FORM_OPTIONS,
    DURATION_SUGGESTIONS,
    FREQUENCY_SUGGESTIONS,
    GENDER_OPTIONS,
)
from eva.core.database import (
    Patient,
    PrescriptionRecord,
    SessionLocal,
    format_age,
    generate_next_patient_id,
)
from eva.core.settings import SettingsManager
from eva.core.slip_renderer import MedicationLine, SlipData, print_slip_via_dialog
from eva.core.utils import log_error
from eva.ui.slip_preview import SlipPreviewDialog


class ExistingPatientPickerDialog(QDialog):
    """Fast modal picker to load an existing patient by name, phone, or ID."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Select Existing Patient")
        self.setModal(True)
        self.resize(700, 460)
        self.selected_patient_db_id: Optional[int] = None
        self._row_ids: List[int] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(
            "Search by Patient Name, Phone Number, or Patient ID (e.g. JFC-1001)..."
        )
        self.search_edit.setMinimumHeight(38)
        self.search_edit.textChanged.connect(self._load_rows)
        layout.addWidget(self.search_edit)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Patient ID", "Full Name", "Age / Gender", "Phone", "CNIC"]
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(self._accept_selected)
        layout.addWidget(self.table, 1)

        btns = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        select_btn = QPushButton("Load Patient")
        select_btn.setObjectName("PrimaryButton")
        select_btn.clicked.connect(self._accept_selected)
        btns.addStretch()
        btns.addWidget(cancel_btn)
        btns.addWidget(select_btn)
        layout.addLayout(btns)

        self._load_rows("")
        self.search_edit.setFocus()

    def _load_rows(self, query: str) -> None:
        qtext = (query or "").strip()
        session = SessionLocal()
        try:
            q = session.query(Patient)
            if qtext:
                like = f"%{qtext}%"
                q = q.filter(
                    (Patient.full_name.ilike(like))
                    | (Patient.phone.ilike(like))
                    | (Patient.patient_id.ilike(like))
                )
            patients = q.order_by(Patient.id.desc()).limit(200).all()
        finally:
            session.close()

        self._row_ids = [p.id for p in patients]
        self.table.setRowCount(len(patients))
        for i, p in enumerate(patients):
            age_s = format_age(p.age_value, p.age_unit or "Years") or "—"
            self.table.setItem(i, 0, QTableWidgetItem(p.patient_id))
            self.table.setItem(i, 1, QTableWidgetItem(p.full_name))
            self.table.setItem(i, 2, QTableWidgetItem(f"{age_s} / {p.gender}"))
            self.table.setItem(i, 3, QTableWidgetItem(p.phone or "—"))
            self.table.setItem(i, 4, QTableWidgetItem(p.cnic or "—"))

    def _accept_selected(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._row_ids):
            QMessageBox.information(self, "No Selection", "Please select a patient first.")
            return
        self.selected_patient_db_id = self._row_ids[row]
        self.accept()


class MedicationRowWidget(QFrame):
    """Single manually-entered medication row (zero auto-recommendations)."""

    remove_requested = Signal(object)

    def __init__(self, data: Optional[dict] = None) -> None:
        super().__init__()
        self.setObjectName("MedicineRow")
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(6)

        self.type_combo = QComboBox()
        self.type_combo.setEditable(True)
        self.type_combo.addItems(DRUG_FORM_OPTIONS)
        self.type_combo.setFixedWidth(72)
        self.type_combo.setToolTip("Form (e.g. TAB, SYP, CAP)")

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Medicine name *")

        self.dosage_edit = QLineEdit()
        self.dosage_edit.setPlaceholderText("Dosage (e.g. 500mg)")
        self.dosage_edit.setFixedWidth(94)

        self.freq_combo = QComboBox()
        self.freq_combo.setEditable(True)
        self.freq_combo.addItems(FREQUENCY_SUGGESTIONS)
        self.freq_combo.setFixedWidth(88)
        if self.freq_combo.lineEdit():
            self.freq_combo.lineEdit().setPlaceholderText("Freq (1+0+1)")

        self.duration_combo = QComboBox()
        self.duration_combo.setEditable(True)
        self.duration_combo.addItems(DURATION_SUGGESTIONS)
        self.duration_combo.setFixedWidth(95)
        if self.duration_combo.lineEdit():
            self.duration_combo.lineEdit().setPlaceholderText("Duration")

        self.notes_edit = QLineEdit()
        self.notes_edit.setPlaceholderText("Notes (optional)")
        self.notes_edit.setMinimumWidth(88)

        del_btn = QToolButton()
        del_btn.setText("✕")
        del_btn.setToolTip("Remove medicine")
        del_btn.setFixedSize(28, 28)
        del_btn.setStyleSheet(
            "QToolButton { border: 1px solid #fecaca; border-radius: 6px; "
            "color: #dc2626; background: #ffffff; font-weight: 700; }"
            "QToolButton:hover { background: #fef2f2; }"
        )
        del_btn.clicked.connect(lambda: self.remove_requested.emit(self))

        row.addWidget(self.type_combo)
        row.addWidget(self.name_edit, 2)
        row.addWidget(self.dosage_edit)
        row.addWidget(self.freq_combo)
        row.addWidget(self.duration_combo)
        row.addWidget(self.notes_edit, 1)
        row.addWidget(del_btn)

        if data:
            self.type_combo.setCurrentText(str(data.get("type", "") or ""))
            self.name_edit.setText(str(data.get("name", "") or ""))
            self.dosage_edit.setText(str(data.get("dosage", "") or ""))
            self.freq_combo.setCurrentText(
                str(data.get("frequency") or data.get("times") or "")
            )
            self.duration_combo.setCurrentText(str(data.get("duration", "") or ""))
            self.notes_edit.setText(str(data.get("notes") or data.get("meal") or ""))

    def to_dict(self) -> dict:
        return {
            "type": self.type_combo.currentText().strip(),
            "name": self.name_edit.text().strip(),
            "dosage": self.dosage_edit.text().strip(),
            "frequency": self.freq_combo.currentText().strip(),
            "duration": self.duration_combo.currentText().strip(),
            "notes": self.notes_edit.text().strip(),
        }


class PrescriptionPage(QWidget):
    """New Consultation & Patient Registration page."""

    record_saved = Signal()

    def __init__(self, settings: SettingsManager) -> None:
        super().__init__()
        self.settings = settings
        self.active_patient_db_id: Optional[int] = None
        self.med_rows: List[MedicationRowWidget] = []
        self._setup_ui()
        self.start_new_patient(confirm=False, discard_draft=False)

        self._draft_timer = QTimer(self)
        self._draft_timer.timeout.connect(self.save_draft)
        self._draft_timer.start(15 * 1000)

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # Header & patient mode bar
        top = QHBoxLayout()
        top.setSpacing(10)
        title = QLabel("New Consultation")
        title.setObjectName("PageTitle")
        top.addWidget(title)

        self.mode_badge = QLabel("New Patient")
        self.mode_badge.setObjectName("BadgeLabel")
        top.addWidget(self.mode_badge)
        top.addStretch()
        root.addLayout(top)
        patient_actions = QHBoxLayout()

        pick_btn = QPushButton("Find Existing Patient")
        pick_btn.setObjectName("SecondaryAccentButton")
        pick_btn.setMinimumHeight(36)
        pick_btn.clicked.connect(self._open_patient_picker)

        new_btn = QPushButton("New Patient / Reset")
        new_btn.setMinimumHeight(36)
        new_btn.clicked.connect(lambda: self.start_new_patient(confirm=True))

        patient_actions.addWidget(pick_btn)
        patient_actions.addWidget(new_btn)
        patient_actions.addStretch()
        root.addLayout(patient_actions)

        # Scrollable workspace body
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body_widget = QWidget()
        body = QVBoxLayout(body_widget)
        body.setContentsMargins(2, 2, 6, 8)
        body.setSpacing(12)

        # 1. Patient Registration Card
        patient_group = QGroupBox("Patient Registration && Demographics")
        pg = QGridLayout()
        pg.setContentsMargins(14, 14, 14, 10)
        pg.setHorizontalSpacing(12)
        pg.setVerticalSpacing(8)

        self.patient_id_edit = QLineEdit()
        self.patient_id_edit.setReadOnly(True)
        self.patient_id_edit.setMinimumHeight(34)

        self.full_name_edit = QLineEdit()
        self.full_name_edit.setPlaceholderText("Full patient name *")
        self.full_name_edit.setMinimumHeight(34)

        age_wrap = QWidget()
        age_lay = QHBoxLayout(age_wrap)
        age_lay.setContentsMargins(0, 0, 0, 0)
        age_lay.setSpacing(6)
        self.age_spin = QSpinBox()
        self.age_spin.setRange(0, 150)
        self.age_spin.setSpecialValueText("—")
        self.age_spin.setMinimumHeight(34)
        self.age_unit_combo = QComboBox()
        self.age_unit_combo.addItems(AGE_UNIT_OPTIONS)
        self.age_unit_combo.setMinimumHeight(34)
        age_lay.addWidget(self.age_spin, 1)
        age_lay.addWidget(self.age_unit_combo, 1)

        self.gender_combo = QComboBox()
        self.gender_combo.addItems(GENDER_OPTIONS)
        self.gender_combo.setMinimumHeight(34)

        self.cnic_edit = QLineEdit()
        self.cnic_edit.setPlaceholderText("Optional (e.g. 35202-1234567-1)")
        self.cnic_edit.setMinimumHeight(34)

        self.phone_edit = QLineEdit()
        self.phone_edit.setPlaceholderText("03XX-XXXXXXX")
        self.phone_edit.setMinimumHeight(34)

        self.blood_combo = QComboBox()
        self.blood_combo.addItems(BLOOD_GROUP_OPTIONS)
        self.blood_combo.setMinimumHeight(34)

        self.address_edit = QLineEdit()
        self.address_edit.setPlaceholderText("Residential address")
        self.address_edit.setMinimumHeight(34)

        self.visit_date_edit = QDateEdit()
        self.visit_date_edit.setCalendarPopup(True)
        self.visit_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.visit_date_edit.setDate(QDate.currentDate())
        self.visit_date_edit.setMinimumHeight(34)

        # Labels above inputs provide more width for real names and addresses.
        fields = [
            ("Patient ID", self.patient_id_edit),
            ("Full Name *", self.full_name_edit),
            ("Visit Date", self.visit_date_edit),
            ("Age", age_wrap),
            ("Gender", self.gender_combo),
            ("Blood Group", self.blood_combo),
            ("Phone", self.phone_edit),
            ("CNIC (Optional)", self.cnic_edit),
            ("Address", self.address_edit),
        ]
        for index, (label, widget) in enumerate(fields):
            row, column = divmod(index, 3)
            caption = QLabel(label)
            caption.setBuddy(widget)
            caption.setObjectName("MutedLabel")
            pg.addWidget(caption, row * 2, column)
            pg.addWidget(widget, row * 2 + 1, column)
        for column in range(3):
            pg.setColumnStretch(column, 1)
        patient_group.setLayout(pg)
        body.addWidget(patient_group)

        # 2. Vital Signs (All Optional)
        vitals_group = QGroupBox("Vital Signs (Optional)")
        vg = QHBoxLayout()
        vg.setContentsMargins(14, 14, 14, 10)
        vg.setSpacing(10)

        def _vital_field(lbl_txt: str, ph: str) -> QLineEdit:
            col = QVBoxLayout()
            col.setSpacing(3)
            lbl = QLabel(lbl_txt)
            lbl.setObjectName("MutedLabel")
            edit = QLineEdit()
            edit.setPlaceholderText(ph)
            edit.setMinimumHeight(34)
            col.addWidget(lbl)
            col.addWidget(edit)
            vg.addLayout(col, 1)
            return edit

        self.bp_edit = _vital_field("Blood Pressure (BP)", "e.g. 120/80")
        self.temp_edit = _vital_field("Temperature (°F)", "e.g. 98.6")
        self.weight_edit = _vital_field("Weight (kg)", "e.g. 65")
        self.bsr_edit = _vital_field("Blood Sugar (BSR)", "e.g. 110 mg/dL")
        self.pulse_edit = _vital_field("Pulse Rate (bpm)", "e.g. 78")
        vitals_group.setLayout(vg)
        body.addWidget(vitals_group)

        # 3. Clinical Assessment & Diagnosis
        clinical_group = QGroupBox("Clinical Consultation")
        cl = QGridLayout()
        cl.setContentsMargins(14, 16, 14, 12)
        cl.setSpacing(10)

        self.assessment_edit = QPlainTextEdit()
        self.assessment_edit.setTabChangesFocus(True)
        self.assessment_edit.setPlaceholderText(
            "Presenting complaints, history of illness, clinical findings..."
        )
        self.assessment_edit.setMinimumHeight(82)
        self.assessment_edit.setMaximumHeight(110)

        self.diagnosis_edit = QPlainTextEdit()
        self.diagnosis_edit.setTabChangesFocus(True)
        self.diagnosis_edit.setPlaceholderText(
            "Enter clinical diagnosis manually (no automatic medicine suggestions)..."
        )
        self.diagnosis_edit.setMinimumHeight(82)
        self.diagnosis_edit.setMaximumHeight(110)

        cl.addWidget(QLabel("Clinical Assessment & Presenting Symptoms:"), 0, 0)
        cl.addWidget(QLabel("Clinical Diagnosis:"), 0, 1)
        cl.addWidget(self.assessment_edit, 1, 0)
        cl.addWidget(self.diagnosis_edit, 1, 1)
        cl.setColumnStretch(0, 3)
        cl.setColumnStretch(1, 2)
        clinical_group.setLayout(cl)
        body.addWidget(clinical_group)

        # 4. Prescribed Medications & Dosages
        rx_group = QGroupBox("Rx — Prescribed Medications && Dosages (Manual Entry)")
        rx_lay = QVBoxLayout()
        rx_lay.setContentsMargins(14, 16, 14, 12)
        rx_lay.setSpacing(8)

        # Column headers hint
        hdr = QHBoxLayout()
        hdr.setContentsMargins(8, 0, 42, 0)
        hdr.setSpacing(6)
        for text, stretch, width in [
            ("Form", 0, 72),
            ("Medicine Name", 2, None),
            ("Dosage", 0, 94),
            ("Frequency", 0, 88),
            ("Duration", 0, 95),
            ("Instructions / Notes", 1, None),
        ]:
            l = QLabel(text)
            l.setObjectName("MutedLabel")
            if width:
                l.setFixedWidth(width)
            hdr.addWidget(l, stretch)
        rx_lay.addLayout(hdr)

        self.meds_container = QVBoxLayout()
        self.meds_container.setSpacing(6)
        rx_lay.addLayout(self.meds_container)

        add_med_row = QHBoxLayout()
        add_med_btn = QPushButton("+ Add Medicine")
        add_med_btn.setObjectName("SecondaryAccentButton")
        add_med_btn.setMinimumHeight(34)
        add_med_btn.clicked.connect(lambda: self.add_medication_row(focus=True))
        add_med_row.addWidget(add_med_btn)
        add_med_row.addStretch()
        rx_lay.addLayout(add_med_row)

        rx_group.setLayout(rx_lay)
        body.addWidget(rx_group)

        # 5. Doctor's Advice & Recommended Lab Tests
        extra_group = QGroupBox("Advice && Laboratory Investigations")
        el = QGridLayout()
        el.setContentsMargins(14, 16, 14, 12)
        el.setSpacing(10)

        self.advice_edit = QPlainTextEdit()
        self.advice_edit.setTabChangesFocus(True)
        self.advice_edit.setPlaceholderText("Dietary advice, follow-up instructions, precautions...")
        self.advice_edit.setMinimumHeight(68)
        self.advice_edit.setMaximumHeight(100)

        self.labs_edit = QPlainTextEdit()
        self.labs_edit.setTabChangesFocus(True)
        self.labs_edit.setPlaceholderText("e.g. CBC, ESR, RBS, LFTs, Urine R/E...")
        self.labs_edit.setMinimumHeight(68)
        self.labs_edit.setMaximumHeight(100)

        el.addWidget(QLabel("Doctor's Advice & Instructions:"), 0, 0)
        el.addWidget(QLabel("Recommended Laboratory Tests:"), 0, 1)
        el.addWidget(self.advice_edit, 1, 0)
        el.addWidget(self.labs_edit, 1, 1)
        extra_group.setLayout(el)
        body.addWidget(extra_group)
        body.addStretch()

        scroll.setWidget(body_widget)
        root.addWidget(scroll, 1)

        # Prominent Action Bar (Save Record | Print Preview | Save & Print)
        action_bar = QFrame()
        action_bar.setObjectName("CardPanel")
        ab = QHBoxLayout(action_bar)
        ab.setContentsMargins(16, 10, 16, 10)
        ab.setSpacing(12)

        ab.addStretch()

        self.save_record_btn = QPushButton("Save Record")
        self.save_record_btn.setObjectName("SecondaryAccentButton")
        self.save_record_btn.setMinimumSize(116, 42)
        self.save_record_btn.clicked.connect(self.save_record)

        self.preview_btn = QPushButton("Print Preview")
        self.preview_btn.setMinimumSize(116, 42)
        self.preview_btn.clicked.connect(self.show_print_preview)

        self.save_print_btn = QPushButton("Save && Print")
        self.save_print_btn.setObjectName("PrimaryButton")
        self.save_print_btn.setMinimumSize(128, 42)
        self.save_print_btn.clicked.connect(self.save_and_print)
        self.save_record_btn.setToolTip("Save the consultation without printing")
        self.preview_btn.setToolTip("Review the prescription before printing")
        self.save_print_btn.setToolTip("Save once and open the Windows printer dialog")

        ab.addWidget(self.save_record_btn)
        ab.addWidget(self.preview_btn)
        ab.addWidget(self.save_print_btn)
        root.addWidget(action_bar)

    # ------------------------------------------------------------------
    # Medication rows
    # ------------------------------------------------------------------
    def add_medication_row(self, data: Optional[dict] = None, focus: bool = False) -> MedicationRowWidget:
        row = MedicationRowWidget(data=data)
        row.remove_requested.connect(self.remove_medication_row)
        self.meds_container.addWidget(row)
        self.med_rows.append(row)
        if focus:
            row.name_edit.setFocus()
        return row

    def remove_medication_row(self, row: MedicationRowWidget) -> None:
        self.meds_container.removeWidget(row)
        row.deleteLater()
        if row in self.med_rows:
            self.med_rows.remove(row)

    def clear_medication_rows(self) -> None:
        for row in self.med_rows[:]:
            self.remove_medication_row(row)

    # ------------------------------------------------------------------
    # Patient loading & ID generation
    # ------------------------------------------------------------------
    def _refresh_next_patient_id(self) -> str:
        session = SessionLocal()
        try:
            return generate_next_patient_id(session)
        finally:
            session.close()

    def start_new_patient(self, confirm: bool = False, discard_draft: bool = True) -> None:
        if confirm and self._has_unsaved_input():
            ans = QMessageBox.question(
                self,
                "Reset Form",
                "Clear current consultation fields and start a new patient registration?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if ans != QMessageBox.Yes:
                return

        self.active_patient_db_id = None
        next_id = self._refresh_next_patient_id()
        self.patient_id_edit.setText(next_id)
        self.mode_badge.setText(f"New Patient  •  {next_id}")

        self.full_name_edit.clear()
        self.age_spin.setValue(0)
        self.age_unit_combo.setCurrentIndex(0)
        self.gender_combo.setCurrentIndex(0)
        self.cnic_edit.clear()
        self.phone_edit.clear()
        self.blood_combo.setCurrentIndex(0)
        self.address_edit.clear()
        self.visit_date_edit.setDate(QDate.currentDate())

        self._clear_consultation_only()
        if discard_draft:
            self.clear_draft()
        self.full_name_edit.setFocus()

    def _clear_consultation_only(self) -> None:
        self.bp_edit.clear()
        self.temp_edit.clear()
        self.weight_edit.clear()
        self.bsr_edit.clear()
        self.pulse_edit.clear()
        self.assessment_edit.clear()
        self.diagnosis_edit.clear()
        self.advice_edit.clear()
        self.labs_edit.clear()
        self.clear_medication_rows()
        self.add_medication_row()

    def load_patient(self, patient_db_id: int) -> bool:
        session = SessionLocal()
        try:
            patient = session.get(Patient, patient_db_id)
        finally:
            session.close()
        if patient is None:
            QMessageBox.warning(self, "Not Found", "Selected patient record could not be loaded.")
            return False

        self.active_patient_db_id = patient.id
        self.patient_id_edit.setText(patient.patient_id)
        self.mode_badge.setText(f"Returning Patient  •  {patient.patient_id}")

        self.full_name_edit.setText(patient.full_name or "")
        self.age_spin.setValue(int(patient.age_value or 0))
        u_idx = self.age_unit_combo.findText(patient.age_unit or "Years")
        self.age_unit_combo.setCurrentIndex(u_idx if u_idx >= 0 else 0)
        g_idx = self.gender_combo.findText(patient.gender or "Male")
        self.gender_combo.setCurrentIndex(g_idx if g_idx >= 0 else 0)
        self.cnic_edit.setText(patient.cnic or "")
        self.phone_edit.setText(patient.phone or "")
        b_idx = self.blood_combo.findText(patient.blood_group or "")
        self.blood_combo.setCurrentIndex(b_idx if b_idx >= 0 else 0)
        self.address_edit.setText(patient.address or "")
        self.visit_date_edit.setDate(QDate.currentDate())

        self._clear_consultation_only()
        self.bp_edit.setFocus()
        return True

    def _open_patient_picker(self) -> None:
        dlg = ExistingPatientPickerDialog(parent=self)
        if dlg.exec() == QDialog.Accepted and dlg.selected_patient_db_id is not None:
            self.load_patient(dlg.selected_patient_db_id)

    # ------------------------------------------------------------------
    # Data collection, validation, SlipData building
    # ------------------------------------------------------------------
    def _collect_medications(self) -> List[dict]:
        meds = []
        for row in self.med_rows:
            d = row.to_dict()
            if any(d.values()):
                meds.append(d)
        return meds

    def _validate_inputs(self) -> Optional[str]:
        if not self.full_name_edit.text().strip():
            self.full_name_edit.setFocus()
            return "Patient full name is required."
        if not self.patient_id_edit.text().strip():
            return "Patient ID could not be generated."
        meds = self._collect_medications()
        for idx, m in enumerate(meds, start=1):
            if not m["name"]:
                return f"Medicine row {idx} has dosage/frequency entered without a medicine name."
        return None

    def build_slip_data(self) -> SlipData:
        clinic = self.settings.get_clinic_info()
        age_val = self.age_spin.value() or None
        age_unit = self.age_unit_combo.currentText()
        meds_dicts = self._collect_medications()
        meds = [
            MedicationLine(
                drug_type=m["type"],
                name=m["name"],
                dosage=m["dosage"],
                frequency=m["frequency"],
                duration=m["duration"],
                notes=m["notes"],
            )
            for m in meds_dicts
        ]
        return SlipData(
            clinic_name=clinic.get("name", ""),
            clinic_tagline=clinic.get("tagline", ""),
            clinic_address=clinic.get("address", ""),
            clinic_phone=clinic.get("phone", ""),
            doctor_name=clinic.get("doctor_name", ""),
            doctor_qualifications=clinic.get("qualifications", ""),
            doctor_reg_no=clinic.get("registration_no", ""),
            logo_path=clinic.get("logo_path", ""),
            footer_disclaimer=clinic.get("footer_disclaimer", "Not valid for court and N.I.C."),
            patient_id=self.patient_id_edit.text().strip(),
            patient_name=self.full_name_edit.text().strip(),
            age_display=format_age(age_val, age_unit),
            gender=self.gender_combo.currentText(),
            cnic=self.cnic_edit.text().strip(),
            phone=self.phone_edit.text().strip(),
            address=self.address_edit.text().strip(),
            blood_group=self.blood_combo.currentText().strip(),
            visit_date=self.visit_date_edit.date().toString("yyyy-MM-dd"),
            bp=self.bp_edit.text().strip(),
            temp=self.temp_edit.text().strip(),
            weight=self.weight_edit.text().strip(),
            bsr=self.bsr_edit.text().strip(),
            pulse=self.pulse_edit.text().strip(),
            clinical_assessment=self.assessment_edit.toPlainText().strip(),
            diagnosis=self.diagnosis_edit.toPlainText().strip(),
            medications=meds,
            advice=self.advice_edit.toPlainText().strip(),
            lab_tests=self.labs_edit.toPlainText().strip(),
        )

    def _save_to_database(self) -> Optional[PrescriptionRecord]:
        err = self._validate_inputs()
        if err:
            QMessageBox.warning(self, "Validation Error", err)
            return None

        now_iso = datetime.now().isoformat()
        full_name = self.full_name_edit.text().strip()
        age_val = self.age_spin.value() or None
        age_unit = self.age_unit_combo.currentText()
        gender = self.gender_combo.currentText()
        cnic = self.cnic_edit.text().strip()
        phone = self.phone_edit.text().strip()
        blood = self.blood_combo.currentText().strip()
        address = self.address_edit.text().strip()
        visit_date = self.visit_date_edit.date().toString("yyyy-MM-dd")
        meds_dicts = self._collect_medications()

        session = SessionLocal()
        try:
            if self.active_patient_db_id is not None:
                patient = session.get(Patient, self.active_patient_db_id)
                if patient is None:
                    raise ValueError("Selected existing patient no longer exists.")
                patient.full_name = full_name
                patient.age_value = age_val
                patient.age_unit = age_unit
                patient.gender = gender
                patient.cnic = cnic
                patient.phone = phone
                patient.blood_group = blood
                patient.address = address
                patient.updated_at = now_iso
            else:
                candidate_uid = self.patient_id_edit.text().strip()
                if (
                    not candidate_uid
                    or session.query(Patient).filter_by(patient_id=candidate_uid).first()
                ):
                    candidate_uid = generate_next_patient_id(session)
                    self.patient_id_edit.setText(candidate_uid)
                patient = Patient(
                    patient_id=candidate_uid,
                    full_name=full_name,
                    age_value=age_val,
                    age_unit=age_unit,
                    gender=gender,
                    cnic=cnic,
                    phone=phone,
                    address=address,
                    blood_group=blood,
                    created_at=now_iso,
                    updated_at=now_iso,
                )
                session.add(patient)
                session.flush()
                # Do not switch form identity before the transaction succeeds.

            rec = PrescriptionRecord(
                patient_db_id=patient.id,
                patient_uid=patient.patient_id,
                patient_name=full_name,
                age=age_val,
                age_unit=age_unit,
                gender=gender,
                cnic=cnic,
                phone=phone,
                address=address,
                blood_group=blood,
                date=visit_date,
                clinical_assessment=self.assessment_edit.toPlainText().strip(),
                diagnosis=self.diagnosis_edit.toPlainText().strip(),
                vital_bp=self.bp_edit.text().strip(),
                vital_hr=self.pulse_edit.text().strip(),
                vital_temp=self.temp_edit.text().strip(),
                vital_weight=self.weight_edit.text().strip(),
                vital_bsr=self.bsr_edit.text().strip(),
                drugs_json=json.dumps(meds_dicts, ensure_ascii=False),
                advice=self.advice_edit.toPlainText().strip(),
                lab_tests=self.labs_edit.toPlainText().strip(),
                created_at=now_iso,
                updated_at=now_iso,
            )
            session.add(rec)
            session.commit()
            self.active_patient_db_id = patient.id
            self.mode_badge.setText(f"Saved Patient  •  {patient.patient_id}")
            self.clear_draft()
            self.record_saved.emit()
            return rec
        except Exception as e:
            session.rollback()
            log_error("NewConsultation._save_to_database failed", e)
            QMessageBox.critical(
                self, "Database Error", f"Could not save consultation record:\n{e}"
            )
            return None
        finally:
            session.close()

    # ------------------------------------------------------------------
    # Prominent Actions: Save Record, Print Preview, Save & Print
    # ------------------------------------------------------------------
    def save_record(self) -> None:
        rec = self._save_to_database()
        if rec is not None:
            QMessageBox.information(
                self,
                "Record Saved",
                f"Consultation saved for {rec.patient_name} ({rec.patient_uid}).",
            )
            self.start_new_patient(confirm=False)

    def show_print_preview(self) -> None:
        err = self._validate_inputs()
        if err:
            QMessageBox.warning(self, "Validation Error", err)
            return
        data = self.build_slip_data()
        dlg = SlipPreviewDialog(data, self.settings, parent=self)
        dlg.exec()

    def save_and_print(self) -> None:
        rec = self._save_to_database()
        if rec is None:
            return
        data = SlipData.from_record(rec, self.settings)
        printed = print_slip_via_dialog(self, data, self.settings)
        if printed:
            QMessageBox.information(
                self,
                "Saved & Printed",
                f"Consultation saved for {rec.patient_name} ({rec.patient_uid}) and sent to printer.",
            )
        else:
            QMessageBox.information(
                self,
                "Record Saved",
                f"Consultation saved for {rec.patient_name} ({rec.patient_uid}).\n"
                "You can reprint anytime from Patient Records.",
            )
        self.start_new_patient(confirm=False)

    # ------------------------------------------------------------------
    # Draft crash recovery
    # ------------------------------------------------------------------
    def _has_unsaved_input(self) -> bool:
        return bool(
            self.full_name_edit.text().strip()
            or self.assessment_edit.toPlainText().strip()
            or self.diagnosis_edit.toPlainText().strip()
            or self._collect_medications()
        )

    def save_draft(self) -> None:
        try:
            if not self._has_unsaved_input():
                return
            state = {
                "active_patient_db_id": self.active_patient_db_id,
                "patient_id": self.patient_id_edit.text(),
                "full_name": self.full_name_edit.text(),
                "age": self.age_spin.value(),
                "age_unit": self.age_unit_combo.currentText(),
                "gender": self.gender_combo.currentText(),
                "cnic": self.cnic_edit.text(),
                "phone": self.phone_edit.text(),
                "blood_group": self.blood_combo.currentText(),
                "address": self.address_edit.text(),
                "visit_date": self.visit_date_edit.date().toString("yyyy-MM-dd"),
                "bp": self.bp_edit.text(),
                "temp": self.temp_edit.text(),
                "weight": self.weight_edit.text(),
                "bsr": self.bsr_edit.text(),
                "pulse": self.pulse_edit.text(),
                "assessment": self.assessment_edit.toPlainText(),
                "diagnosis": self.diagnosis_edit.toPlainText(),
                "advice": self.advice_edit.toPlainText(),
                "lab_tests": self.labs_edit.toPlainText(),
                "medications": self._collect_medications(),
            }
            temp = DRAFT_PATH.with_suffix(".json.tmp")
            temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(DRAFT_PATH)
        except Exception as exc:
            log_error("Consultation draft save failed", exc)

    def clear_draft(self) -> None:
        try:
            if DRAFT_PATH.exists():
                DRAFT_PATH.unlink()
        except Exception:
            pass

    def load_draft_if_exists(self) -> None:
        if not DRAFT_PATH.exists():
            return
        try:
            state = json.loads(DRAFT_PATH.read_text(encoding="utf-8"))
        except Exception:
            return
        ans = QMessageBox.question(
            self,
            "Recover Unsaved Consultation",
            "An unsaved consultation draft from the previous session was found.\n"
            "Do you want to recover it?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            self.clear_draft()
            return

        self.active_patient_db_id = state.get("active_patient_db_id")
        if self.active_patient_db_id is not None:
            with SessionLocal() as session:
                patient = session.get(Patient, self.active_patient_db_id)
                if patient is None or patient.patient_id != state.get("patient_id"):
                    QMessageBox.warning(self, "Draft patient mismatch",
                        "The saved draft no longer matches a patient in this database. It will not be loaded; contact support to recover the draft safely.")
                    self.active_patient_db_id = None
                    return
        if state.get("patient_id"):
            self.patient_id_edit.setText(state["patient_id"])
            if self.active_patient_db_id:
                self.mode_badge.setText(f"Returning Patient  •  {state['patient_id']}")
        self.full_name_edit.setText(state.get("full_name", ""))
        self.age_spin.setValue(int(state.get("age", 0) or 0))
        u_idx = self.age_unit_combo.findText(state.get("age_unit", "Years"))
        if u_idx >= 0:
            self.age_unit_combo.setCurrentIndex(u_idx)
        g_idx = self.gender_combo.findText(state.get("gender", "Male"))
        if g_idx >= 0:
            self.gender_combo.setCurrentIndex(g_idx)
        self.cnic_edit.setText(state.get("cnic", ""))
        self.phone_edit.setText(state.get("phone", ""))
        b_idx = self.blood_combo.findText(state.get("blood_group", ""))
        if b_idx >= 0:
            self.blood_combo.setCurrentIndex(b_idx)
        self.address_edit.setText(state.get("address", ""))
        qd = QDate.fromString(state.get("visit_date", ""), "yyyy-MM-dd")
        if qd.isValid():
            self.visit_date_edit.setDate(qd)

        self.bp_edit.setText(state.get("bp", ""))
        self.temp_edit.setText(state.get("temp", ""))
        self.weight_edit.setText(state.get("weight", ""))
        self.bsr_edit.setText(state.get("bsr", ""))
        self.pulse_edit.setText(state.get("pulse", ""))
        self.assessment_edit.setPlainText(state.get("assessment", ""))
        self.diagnosis_edit.setPlainText(state.get("diagnosis", ""))
        self.advice_edit.setPlainText(state.get("advice", ""))
        self.labs_edit.setPlainText(state.get("lab_tests", ""))

        self.clear_medication_rows()
        meds = state.get("medications", [])
        if meds:
            for m in meds:
                self.add_medication_row(m)
        else:
            self.add_medication_row()

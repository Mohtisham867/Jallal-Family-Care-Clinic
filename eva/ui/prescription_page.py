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
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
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


MEDICATION_COLUMNS = (
    ("Form", 78, 1),
    ("Medicine name *", 110, 3),
    ("Dose", 65, 1),
    ("Frequency", 73, 1),
    ("Duration", 75, 1),
    ("Notes", 87, 2),
    ("", 30, 0),
)


def _medication_grid() -> QGridLayout:
    grid = QGridLayout()
    grid.setContentsMargins(7, 0, 7, 0)
    grid.setSpacing(6)
    for column, (_, width, stretch) in enumerate(MEDICATION_COLUMNS):
        grid.setColumnMinimumWidth(column, width)
        grid.setColumnStretch(column, stretch)
    return grid


def _form_label(text: str, field: QWidget | None = None) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FormLabel")
    if field is not None:
        label.setBuddy(field)
        if not field.accessibleName():
            field.setAccessibleName(text.rstrip(" *"))
    return label


def _section_card(
    title: str, fields: QGridLayout | QVBoxLayout, heading_action: QHBoxLayout | None = None,
) -> QFrame:
    card = QFrame()
    card.setObjectName("CardPanel")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(13, 10, 13, 11)
    layout.setSpacing(8)
    label = QLabel(title)
    label.setObjectName("SectionTitle")
    if heading_action is None:
        layout.addWidget(label)
    else:
        heading_action.insertWidget(0, label)
        heading_action.insertStretch(1)
        layout.addLayout(heading_action)
    layout.addLayout(fields)
    return card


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
        row = _medication_grid()
        self.setLayout(row)

        self.type_combo = QComboBox()
        self.type_combo.setEditable(True)
        self.type_combo.addItems(DRUG_FORM_OPTIONS)
        self.type_combo.setToolTip("Form (e.g. TAB, SYP, CAP)")

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Medicine name *")

        self.dosage_edit = QLineEdit()
        self.dosage_edit.setPlaceholderText("e.g. 5 ml")

        self.freq_combo = QComboBox()
        self.freq_combo.setEditable(True)
        self.freq_combo.addItems(FREQUENCY_SUGGESTIONS)
        self.freq_combo.lineEdit().setPlaceholderText("1+0+1")

        self.duration_combo = QComboBox()
        self.duration_combo.setEditable(True)
        self.duration_combo.addItems(DURATION_SUGGESTIONS)
        self.duration_combo.lineEdit().setPlaceholderText("5 days")

        for combo in (self.type_combo, self.freq_combo, self.duration_combo):
            combo.setInsertPolicy(QComboBox.NoInsert)
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)

        self.notes_edit = QLineEdit()
        self.notes_edit.setPlaceholderText("Optional")

        del_btn = self.remove_button = QToolButton()
        del_btn.setText("✕")
        del_btn.setToolTip("Remove medicine")
        del_btn.setAccessibleName("Remove medicine")
        del_btn.setFixedSize(30, 30)
        del_btn.setStyleSheet(
            "QToolButton { border: 1px solid #fecaca; border-radius: 6px; "
            "color: #dc2626; background: #ffffff; font-weight: 700; }"
            "QToolButton:hover { background: #fef2f2; }"
        )
        del_btn.clicked.connect(lambda: self.remove_requested.emit(self))

        fields = (self.type_combo, self.name_edit, self.dosage_edit, self.freq_combo,
                  self.duration_combo, self.notes_edit)
        for column, field in enumerate(fields):
            label, width, _ = MEDICATION_COLUMNS[column]
            field.setAccessibleName(label.rstrip(" *"))
            field.setMinimumSize(width, 33)
            row.addWidget(field, 0, column)
        row.addWidget(del_btn, 0, len(fields))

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
        self._last_draft_state: dict | None = None
        self._setup_ui()
        self._reset_form()

        self._draft_timer = QTimer(self)
        self._draft_timer.timeout.connect(self.save_draft)
        self._draft_timer.start(15 * 1000)

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 12)
        root.setSpacing(9)

        top = QHBoxLayout()
        top.setSpacing(8)
        heading = QVBoxLayout()
        heading.setSpacing(0)
        title = QLabel("New Consultation")
        title.setObjectName("PageTitle")
        heading.addWidget(title)
        self.mode_badge = QLabel()
        self.mode_badge.setObjectName("MutedLabel")
        heading.addWidget(self.mode_badge)
        top.addLayout(heading)
        top.addStretch()

        pick_btn = QPushButton("Find Patient")
        pick_btn.setObjectName("SecondaryAccentButton")
        pick_btn.setToolTip("Load a registered patient by name, phone, or ID")
        pick_btn.setMinimumHeight(34)
        pick_btn.clicked.connect(self._open_patient_picker)
        new_btn = QPushButton("Clear Form")
        new_btn.setMinimumHeight(34)
        new_btn.setToolTip("Start a new patient consultation")
        new_btn.clicked.connect(lambda: self.start_new_patient(confirm=True))
        top.addWidget(pick_btn)
        top.addWidget(new_btn)
        root.addLayout(top)

        self.form_scroll = QScrollArea()
        self.form_scroll.setWidgetResizable(True)
        self.form_scroll.setAccessibleName("Consultation form")
        body_widget = QWidget()
        body = QVBoxLayout(body_widget)
        body.setContentsMargins(0, 1, 4, 4)
        body.setSpacing(8)

        patient_grid = QGridLayout()
        patient_grid.setHorizontalSpacing(12)
        patient_grid.setVerticalSpacing(6)
        self.patient_id_edit = QLineEdit()
        self.patient_id_edit.setReadOnly(True)
        self.patient_id_edit.setFocusPolicy(Qt.ClickFocus)
        self.patient_id_edit.setFixedWidth(96)
        patient_id_row = QHBoxLayout()
        patient_id_row.addWidget(_form_label("Patient ID", self.patient_id_edit))
        patient_id_row.addWidget(self.patient_id_edit)
        self.full_name_edit = QLineEdit()
        self.full_name_edit.setPlaceholderText("e.g. Amina Ahmed")

        age_wrap = QWidget()
        age_layout = QHBoxLayout(age_wrap)
        age_layout.setContentsMargins(0, 0, 0, 0)
        age_layout.setSpacing(6)
        self.age_spin = QSpinBox()
        self.age_spin.setRange(0, 150)
        self.age_spin.setSpecialValueText("—")
        self.age_spin.setAccessibleName("Age")
        self.age_unit_combo = QComboBox()
        self.age_unit_combo.addItems(AGE_UNIT_OPTIONS)
        self.age_unit_combo.setAccessibleName("Age unit")
        age_layout.addWidget(self.age_spin, 1)
        age_layout.addWidget(self.age_unit_combo, 1)

        self.gender_combo = QComboBox()
        self.gender_combo.addItems(GENDER_OPTIONS)
        self.cnic_edit = QLineEdit()
        self.cnic_edit.setPlaceholderText("35202-1234567-1")
        self.phone_edit = QLineEdit()
        self.phone_edit.setPlaceholderText("03XX-XXXXXXX")
        self.blood_combo = QComboBox()
        self.blood_combo.addItems(BLOOD_GROUP_OPTIONS)
        self.address_edit = QLineEdit()
        self.address_edit.setPlaceholderText("Residential address")
        self.visit_date_edit = QDateEdit()
        self.visit_date_edit.setCalendarPopup(True)
        self.visit_date_edit.setDisplayFormat("dd MMM yyyy")
        self.visit_date_edit.setDate(QDate.currentDate())

        for index, (label, field) in enumerate((
            ("Full name *", self.full_name_edit), ("Age", age_wrap),
            ("Gender", self.gender_combo), ("Visit date", self.visit_date_edit),
            ("Address", self.address_edit), ("Phone", self.phone_edit),
            ("CNIC", self.cnic_edit), ("Blood group", self.blood_combo),
        )):
            row, column = divmod(index, 4)
            field.setMinimumHeight(32)
            self._add_field(patient_grid, label, field, row, column)
            patient_grid.setColumnStretch(column, 1)
        patient_grid.setColumnStretch(0, 2)
        body.addWidget(_section_card("Patient details", patient_grid, patient_id_row))

        vitals_grid = QGridLayout()
        vitals_grid.setHorizontalSpacing(10)
        self.bp_edit = QLineEdit()
        self.temp_edit = QLineEdit()
        self.weight_edit = QLineEdit()
        self.bsr_edit = QLineEdit()
        self.pulse_edit = QLineEdit()
        for column, (label, example, field) in enumerate((
            ("BP", "120/80", self.bp_edit), ("Temp (°F)", "98.6", self.temp_edit),
            ("Weight (kg)", "65", self.weight_edit), ("BSR (mg/dL)", "110", self.bsr_edit),
            ("Pulse (bpm)", "78", self.pulse_edit),
        )):
            field.setMinimumHeight(32)
            field.setPlaceholderText(example)
            self._add_field(vitals_grid, label, field, 0, column)
            vitals_grid.setColumnStretch(column, 1)
        body.addWidget(_section_card("Vital signs · Optional", vitals_grid))

        clinical_grid = QGridLayout()
        clinical_grid.setHorizontalSpacing(12)
        self.assessment_edit = QPlainTextEdit()
        self.diagnosis_edit = QPlainTextEdit()
        for column, (label, hint, editor) in enumerate((
            ("Assessment and symptoms", "Presenting symptoms and clinical findings", self.assessment_edit),
            ("Diagnosis", "Clinical diagnosis", self.diagnosis_edit),
        )):
            editor.setTabChangesFocus(True)
            editor.setFixedHeight(56)
            editor.setPlaceholderText(hint)
            self._add_field(clinical_grid, label, editor, 0, column)
            clinical_grid.setColumnStretch(column, 1)
        body.addWidget(_section_card("Clinical notes", clinical_grid))

        rx_layout = QVBoxLayout()
        rx_layout.setSpacing(6)
        med_header = _medication_grid()
        for column, (label, _, _) in enumerate(MEDICATION_COLUMNS):
            med_header.addWidget(_form_label(label), 0, column)
        rx_layout.addLayout(med_header)
        self.meds_container = QVBoxLayout()
        self.meds_container.setSpacing(6)
        rx_layout.addLayout(self.meds_container)
        self.add_medicine_btn = QPushButton("+ Add Medicine")
        self.add_medicine_btn.setObjectName("SecondaryAccentButton")
        self.add_medicine_btn.clicked.connect(lambda: self.add_medication_row(focus=True))
        rx_layout.addWidget(self.add_medicine_btn, 0, Qt.AlignLeft)
        body.addWidget(_section_card("Prescribed medicines", rx_layout))

        follow_up_grid = QGridLayout()
        follow_up_grid.setHorizontalSpacing(12)
        self.advice_edit = QPlainTextEdit()
        self.labs_edit = QPlainTextEdit()
        for column, (label, hint, editor) in enumerate((
            ("Instructions", "Care instructions or follow-up date", self.advice_edit),
            ("Lab tests", "Requested investigations", self.labs_edit),
        )):
            editor.setTabChangesFocus(True)
            editor.setFixedHeight(64)
            editor.setPlaceholderText(hint)
            self._add_field(follow_up_grid, label, editor, 0, column)
            follow_up_grid.setColumnStretch(column, 1)
        body.addWidget(_section_card("Advice & investigations", follow_up_grid))
        body.addStretch()

        self.form_scroll.setWidget(body_widget)
        root.addWidget(self.form_scroll, 1)

        action_bar = QFrame()
        action_bar.setObjectName("CardPanel")
        actions = QHBoxLayout(action_bar)
        actions.setContentsMargins(10, 7, 10, 7)
        actions.setSpacing(8)
        self.save_status = QLabel()
        self.save_status.setObjectName("WorkspaceStatus")
        actions.addWidget(self.save_status)
        actions.addStretch()

        self.save_record_btn = QPushButton("Save Record")
        self.save_record_btn.clicked.connect(self.save_record)
        self.preview_btn = QPushButton("Print Preview")
        self.preview_btn.clicked.connect(self.show_print_preview)
        self.save_print_btn = QPushButton("Save && Print")
        self.save_print_btn.setObjectName("PrimaryButton")
        self.save_print_btn.clicked.connect(self.save_and_print)
        for button in (self.save_record_btn, self.preview_btn, self.save_print_btn):
            button.setMinimumHeight(35)
            actions.addWidget(button)
        root.addWidget(action_bar)

        # Match the tab order to the visual order of the patient details.
        tab_order = (
            self.full_name_edit, self.age_spin, self.age_unit_combo, self.gender_combo,
            self.visit_date_edit, self.address_edit, self.phone_edit, self.cnic_edit,
            self.blood_combo, self.bp_edit, self.temp_edit, self.weight_edit,
            self.bsr_edit, self.pulse_edit, self.assessment_edit, self.diagnosis_edit,
            self.add_medicine_btn, self.advice_edit, self.labs_edit,
            self.save_record_btn, self.preview_btn, self.save_print_btn,
        )
        for first, second in zip(tab_order, tab_order[1:]):
            self.setTabOrder(first, second)

    @staticmethod
    def _add_field(grid: QGridLayout, name: str, widget: QWidget, row: int, column: int) -> None:
        layout = QVBoxLayout()
        layout.setSpacing(3)
        layout.addWidget(_form_label(name, widget))
        layout.addWidget(widget)
        grid.addLayout(layout, row, column)

    # ------------------------------------------------------------------
    # Medication rows
    # ------------------------------------------------------------------
    def add_medication_row(self, data: Optional[dict] = None, focus: bool = False) -> MedicationRowWidget:
        row = MedicationRowWidget(data=data)
        row.remove_requested.connect(self.remove_medication_row)
        self.meds_container.addWidget(row)
        previous = self.med_rows[-1].remove_button if self.med_rows else self.diagnosis_edit
        fields = (
            previous, row.type_combo, row.name_edit, row.dosage_edit, row.freq_combo,
            row.duration_combo, row.notes_edit, row.remove_button, self.add_medicine_btn,
        )
        for first, second in zip(fields, fields[1:]):
            self.setTabOrder(first, second)
        self.med_rows.append(row)
        if focus:
            row.name_edit.setFocus()
            self.form_scroll.ensureWidgetVisible(row)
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

    def start_new_patient(self, confirm: bool = False) -> None:
        if confirm and not self._confirm_discard("clear the form"):
            return
        self._reset_form()
        self.clear_draft()

    def _confirm_discard(self, action: str) -> bool:
        if self._form_state() == self._clean_state:
            return True
        return QMessageBox.question(
            self, "Unsaved Consultation", f"Discard unsaved changes and {action}?",
            QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Cancel,
        ) == QMessageBox.Discard

    def _reset_form(self) -> None:
        self.active_patient_db_id = None
        next_id = self._refresh_next_patient_id()
        self.patient_id_edit.setText(next_id)
        self.mode_badge.setText("New patient")
        self.save_status.clear()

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
        self._clean_state = self._form_state()
        self.form_scroll.verticalScrollBar().setValue(0)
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
        if not self._confirm_discard("load the selected patient"):
            return False

        self.active_patient_db_id = patient.id
        self.patient_id_edit.setText(patient.patient_id)
        self.mode_badge.setText("Returning patient")
        self.save_status.clear()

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
        self._clean_state = self._form_state()
        self.clear_draft()
        self.form_scroll.verticalScrollBar().setValue(0)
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
        for index, row in enumerate(self.med_rows, start=1):
            medicine = row.to_dict()
            if any(medicine.values()) and not medicine["name"]:
                row.name_edit.setFocus()
                self.form_scroll.ensureWidgetVisible(row)
                return f"Medicine row {index} has details without a medicine name."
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
        except Exception as e:
            session.rollback()
            log_error("NewConsultation._save_to_database failed", e)
            QMessageBox.critical(
                self, "Save Failed", "Your entries are still in the form. Try saving the consultation again."
            )
            return None
        finally:
            session.close()
        self.active_patient_db_id = rec.patient_db_id
        self.patient_id_edit.setText(rec.patient_uid)
        self.mode_badge.setText("Returning patient")
        self._clean_state = self._form_state()
        self.clear_draft()
        self.record_saved.emit()
        return rec

    # ------------------------------------------------------------------
    # Prominent Actions: Save Record, Print Preview, Save & Print
    # ------------------------------------------------------------------
    def save_record(self) -> None:
        rec = self._save_to_database()
        if rec is not None:
            self.start_new_patient(confirm=False)
            self.save_status.setText(f"Consultation saved · {rec.patient_uid}")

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
        self.start_new_patient(confirm=False)
        action = "Saved and sent to printer" if printed else "Consultation saved"
        self.save_status.setText(f"{action} · {rec.patient_uid}")

    # ------------------------------------------------------------------
    # Draft crash recovery
    # ------------------------------------------------------------------
    def _form_state(self) -> dict:
        return {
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

    def save_draft(self) -> None:
        state = self._form_state()
        if state == self._clean_state:
            if self._last_draft_state is not None:
                self.clear_draft()
            return
        if state == self._last_draft_state:
            return
        try:
            pending = DRAFT_PATH.with_suffix(".json.tmp")
            pending.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            pending.replace(DRAFT_PATH)
            self._last_draft_state = state
        except OSError as exc:
            log_error("Could not save consultation draft", exc)

    def clear_draft(self) -> None:
        try:
            DRAFT_PATH.unlink(missing_ok=True)
            self._last_draft_state = None
        except OSError as exc:
            log_error("Could not remove consultation draft", exc)

    def load_draft_if_exists(self) -> bool:
        if not DRAFT_PATH.exists():
            return False
        try:
            state = json.loads(DRAFT_PATH.read_text(encoding="utf-8"))
            if not isinstance(state, dict):
                return False
        except (OSError, ValueError):
            return False
        ans = QMessageBox.question(
            self,
            "Recover Unsaved Consultation",
            "An unsaved consultation draft from the previous session was found.\n"
            "Do you want to recover it?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            self.clear_draft()
            return False

        patient_db_id = state.get("active_patient_db_id")
        if patient_db_id is not None:
            with SessionLocal() as session:
                patient = session.get(Patient, patient_db_id)
                if patient is not None and patient.patient_id == state.get("patient_id"):
                    self.active_patient_db_id = patient.id
                    self.patient_id_edit.setText(patient.patient_id)
                    self.mode_badge.setText("Returning patient")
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
        self._last_draft_state = state
        self.save_status.setText("Consultation draft recovered")
        return True

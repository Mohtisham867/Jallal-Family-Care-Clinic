"""
Clinic Dashboard: overview metrics, quick actions, and recent consultations.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from eva.core.config import APP_NAME
from eva.core.database import Patient, PrescriptionRecord, SessionLocal
from eva.core.settings import SettingsManager
from eva.core.slip_renderer import SlipData
from eva.ui.slip_preview import SlipPreviewDialog


class DashboardPage(QWidget):
    navigate_to = Signal(int)
    open_patient_history = Signal(int)

    def __init__(self, settings: SettingsManager) -> None:
        super().__init__()
        self.settings = settings
        self._recent_ids: list[int] = []
        self._setup_ui()
        self.refresh_stats()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        # Header row
        top = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.welcome_label = QLabel(APP_NAME)
        self.welcome_label.setObjectName("PageTitle")
        self.sub_label = QLabel(datetime.now().strftime("%A, %d %B %Y  •  Offline Local Database"))
        self.sub_label.setObjectName("MutedLabel")
        title_col.addWidget(self.welcome_label)
        title_col.addWidget(self.sub_label)
        top.addLayout(title_col)
        top.addStretch()

        new_btn = QPushButton("+ New Consultation")
        new_btn.setObjectName("PrimaryButton")
        new_btn.setMinimumHeight(40)
        new_btn.clicked.connect(lambda: self.navigate_to.emit(1))

        records_btn = QPushButton("Patient Records")
        records_btn.setObjectName("SecondaryAccentButton")
        records_btn.setMinimumHeight(40)
        records_btn.clicked.connect(lambda: self.navigate_to.emit(2))

        backup_btn = QPushButton("Backup && Restore")
        backup_btn.setMinimumHeight(40)
        backup_btn.clicked.connect(lambda: self.navigate_to.emit(4))

        top.addWidget(new_btn)
        top.addWidget(records_btn)
        top.addWidget(backup_btn)
        layout.addLayout(top)

        # KPI Cards
        cards_row = QHBoxLayout()
        cards_row.setSpacing(14)

        self.card_patients, self.val_patients = self._make_kpi_card(
            "Registered Patients", "0", "Unique clinic IDs (JFC-1001+)"
        )
        self.card_today, self.val_today = self._make_kpi_card(
            "Today's Consultations", "0", datetime.now().strftime("%Y-%m-%d")
        )
        self.card_total, self.val_total = self._make_kpi_card(
            "Total Consultations", "0", "Saved in local SQLite database"
        )
        self.card_security, self.val_security = self._make_kpi_card(
            "Login Security", "Unprotected", "Configure in Settings"
        )

        cards_row.addWidget(self.card_patients)
        cards_row.addWidget(self.card_today)
        cards_row.addWidget(self.card_total)
        cards_row.addWidget(self.card_security)
        layout.addLayout(cards_row)

        # Recent Consultations
        recent_card = QFrame()
        recent_card.setObjectName("CardPanel")
        rl = QVBoxLayout(recent_card)
        rl.setContentsMargins(16, 14, 16, 14)
        rl.setSpacing(10)

        rh = QHBoxLayout()
        r_title = QLabel("Recent Consultations")
        r_title.setObjectName("SectionTitle")
        rh.addWidget(r_title)
        rh.addStretch()
        hint = QLabel("Double-click any row to preview or reprint the prescription slip")
        hint.setObjectName("MutedLabel")
        rh.addWidget(hint)
        rl.addLayout(rh)

        self.recent_table = QTableWidget(0, 5)
        self.recent_table.setHorizontalHeaderLabels(
            ["Patient ID", "Patient Name", "Visit Date", "Clinical Diagnosis", "Phone"]
        )
        self.recent_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.recent_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.recent_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.recent_table.setAlternatingRowColors(True)
        self.recent_table.verticalHeader().setVisible(False)
        self.recent_table.doubleClicked.connect(self._preview_selected)
        rl.addWidget(self.recent_table, 1)

        layout.addWidget(recent_card, 1)

    def _make_kpi_card(self, label: str, initial: str, sub: str):
        card = QFrame()
        card.setObjectName("CardPanel")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(4)

        lbl = QLabel(label)
        lbl.setObjectName("MutedLabel")
        lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #64748b;")

        val = QLabel(initial)
        val.setStyleSheet("font-size: 24px; font-weight: 800; color: #0d9488;")

        sub_lbl = QLabel(sub)
        sub_lbl.setObjectName("MutedLabel")
        sub_lbl.setStyleSheet("font-size: 11px; color: #64748b;")

        cl.addWidget(lbl)
        cl.addWidget(val)
        cl.addWidget(sub_lbl)
        return card, val

    def refresh_stats(self) -> None:
        clinic = self.settings.get_clinic_info()
        cname = clinic.get("name") or APP_NAME
        doc = clinic.get("doctor_name", "").strip()
        self.welcome_label.setText(cname)
        date_str = datetime.now().strftime("%A, %d %B %Y")
        doc_part = f"Dr. {doc}  •  " if doc and not doc.lower().startswith("dr") else (f"{doc}  •  " if doc else "")
        self.sub_label.setText(f"{doc_part}{date_str}  •  Offline Local Database")

        today = datetime.now().strftime("%Y-%m-%d")
        session = SessionLocal()
        try:
            total_patients = session.query(Patient).count()
            total_consults = session.query(PrescriptionRecord).count()
            today_consults = (
                session.query(PrescriptionRecord)
                .filter(PrescriptionRecord.date == today)
                .count()
            )
            recent = (
                session.query(PrescriptionRecord)
                .order_by(PrescriptionRecord.id.desc())
                .limit(15)
                .all()
            )
        finally:
            session.close()

        self.val_patients.setText(str(total_patients))
        self.val_today.setText(str(today_consults))
        self.val_total.setText(str(total_consults))
        has_pwd = bool(self.settings.get("password_hash", ""))
        self.val_security.setText("Protected" if has_pwd else "Setup Pending")
        self.val_security.setStyleSheet(
            "font-size: 20px; font-weight: 800; color: #059669;"
            if has_pwd
            else "font-size: 20px; font-weight: 800; color: #d97706;"
        )

        self._recent_ids = [r.id for r in recent]
        self.recent_table.setRowCount(len(recent))
        for i, rec in enumerate(recent):
            self.recent_table.setItem(i, 0, QTableWidgetItem(rec.patient_uid or "—"))
            self.recent_table.setItem(i, 1, QTableWidgetItem(rec.patient_name or "—"))
            self.recent_table.setItem(i, 2, QTableWidgetItem(rec.date or "—"))
            self.recent_table.setItem(
                i, 3, QTableWidgetItem((rec.diagnosis or "—").splitlines()[0])
            )
            self.recent_table.setItem(i, 4, QTableWidgetItem(rec.phone or "—"))

    def _preview_selected(self, index) -> None:
        row = index.row()
        if row < 0 or row >= len(self._recent_ids):
            return
        rec_id = self._recent_ids[row]
        session = SessionLocal()
        try:
            rec = session.get(PrescriptionRecord, rec_id)
        finally:
            session.close()
        if rec is None:
            return
        data = SlipData.from_record(rec, self.settings)
        dlg = SlipPreviewDialog(data, self.settings, parent=self)
        dlg.exec()

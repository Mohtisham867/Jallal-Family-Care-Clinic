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
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(12)

        # Header row
        top = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Dashboard")
        title.setObjectName("PageTitle")
        self.sub_label = QLabel()
        self.sub_label.setObjectName("MutedLabel")
        title_col.addWidget(title)
        title_col.addWidget(self.sub_label)
        top.addLayout(title_col)
        top.addStretch()

        new_btn = QPushButton("+ New Consultation")
        new_btn.setObjectName("PrimaryButton")
        new_btn.setMinimumHeight(35)
        new_btn.clicked.connect(lambda: self.navigate_to.emit(1))

        records_btn = QPushButton("Patient Records")
        records_btn.setObjectName("SecondaryAccentButton")
        records_btn.setMinimumHeight(35)
        records_btn.clicked.connect(lambda: self.navigate_to.emit(2))

        top.addWidget(new_btn)
        top.addWidget(records_btn)
        layout.addLayout(top)

        # KPI Cards
        cards_row = QHBoxLayout()
        cards_row.setSpacing(14)

        self.val_patients = self._add_kpi_card(cards_row, "Registered patients")
        self.val_today = self._add_kpi_card(cards_row, "Consultations today")
        self.val_total = self._add_kpi_card(cards_row, "Total consultations")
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
        self.preview_hint = QLabel("Double-click a consultation to preview its slip")
        self.preview_hint.setObjectName("MutedLabel")
        rh.addWidget(self.preview_hint)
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

        self.empty_label = QLabel("Saved consultations will appear here.")
        self.empty_label.setObjectName("MutedLabel")
        self.empty_label.setAlignment(Qt.AlignCenter)
        rl.addWidget(self.empty_label, 1)
        layout.addWidget(recent_card, 1)

    def _add_kpi_card(self, row: QHBoxLayout, label: str) -> QLabel:
        card = QFrame()
        card.setObjectName("CardPanel")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(4)

        lbl = QLabel(label)
        lbl.setObjectName("MutedLabel")
        lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #64748b;")

        val = QLabel("0")
        val.setStyleSheet("font-size: 25px; font-weight: 700; color: #0f766e;")

        cl.addWidget(lbl)
        cl.addWidget(val)
        row.addWidget(card, 1)
        return val

    def refresh_stats(self) -> None:
        self.sub_label.setText(datetime.now().strftime("%A, %d %B %Y"))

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
        self._recent_ids = [r.id for r in recent]
        self.recent_table.setRowCount(len(recent))
        self.recent_table.setVisible(bool(recent))
        self.preview_hint.setVisible(bool(recent))
        self.empty_label.setVisible(not recent)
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

"""
Main application window: clean clinic header, fixed sidebar navigation
(Dashboard, New Consultation, Patient Records, Settings, Backup & Restore, Logout),
stacked pages, and auto-backup timer.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QPixmap, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from eva.core.config import APP_NAME
from eva.core.branding import clinic_icon, clinic_logo_pixmap
from eva.core.settings import SettingsManager
from eva.core.styles import make_nav_icon
from eva.core.utils import auto_backup_to, log_error
from eva.ui.backup_page import BackupPage
from eva.ui.dashboard_page import DashboardPage
from eva.ui.password_dialog import SetPasswordDialog, run_app_password_gate
from eva.ui.patient_records_page import PatientRecordsPage
from eva.ui.prescription_page import PrescriptionPage
from eva.ui.settings_page import SettingsPage


class MainWindow(QMainWindow):
    def __init__(self, settings: SettingsManager) -> None:
        super().__init__()
        self.settings = settings
        self.setMinimumSize(920, 560)
        screen = QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.resize(min(1320, area.width()), min(820, area.height()))
        self._setup_ui()
        self.refresh_branding()

        self.auto_backup_timer = QTimer(self)
        self.auto_backup_timer.timeout.connect(self.check_auto_backup)
        self.auto_backup_timer.start(60 * 1000)
        QTimer.singleShot(5000, self.check_auto_backup)

    def check_auto_backup(self) -> None:
        cfg = self.settings.get("auto_backup", {})
        if not cfg.get("enabled"):
            return
        folder = cfg.get("folder", "")
        if not folder or not os.path.isdir(folder):
            return
        interval_minutes = int(cfg.get("interval_minutes", 60) or 60)
        last_backup_str = cfg.get("last_backup", "")
        now = datetime.now()
        should_run = True
        if last_backup_str:
            try:
                last_backup = datetime.fromisoformat(last_backup_str)
                if now - last_backup < timedelta(minutes=interval_minutes):
                    should_run = False
            except ValueError:
                should_run = True
        if should_run:
            try:
                auto_backup_to(folder, self.settings.session_password)
                cfg["last_backup"] = now.isoformat()
                self.settings.set("auto_backup", cfg)
            except Exception as e:
                log_error("auto backup failed", e)

    def _setup_ui(self) -> None:
        central = QWidget()
        central.setObjectName("RootCanvas")
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ── Slim clinical header ───────────────────────────────────
        self.header = QFrame()
        self.header.setObjectName("AppHeader")
        self.header.setFixedHeight(68)
        hl = QHBoxLayout(self.header)
        hl.setContentsMargins(20, 0, 20, 0)
        hl.setSpacing(12)

        self.brand_mark = QLabel()
        self.brand_mark.setFixedSize(48, 48)
        self.brand_mark.setAlignment(Qt.AlignCenter)
        self.brand_mark.setStyleSheet(
            "background: #0d9488; color: #ffffff; font-size: 13px; "
            "font-weight: 800; border-radius: 8px;"
        )
        hl.addWidget(self.brand_mark)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(1)
        brand_col.setContentsMargins(0, 0, 0, 0)
        self.brand_title = QLabel(APP_NAME)
        self.brand_title.setStyleSheet(
            "font-size: 16px; font-weight: 800; color: #0f172a;"
        )
        self.brand_sub = QLabel("Offline Medical Clinic & Prescription System")
        self.brand_sub.setObjectName("MutedLabel")
        brand_col.addWidget(self.brand_title)
        brand_col.addWidget(self.brand_sub)
        hl.addLayout(brand_col)
        hl.addStretch()

        self.doctor_header_lbl = QLabel("")
        self.doctor_header_lbl.setObjectName("MutedLabel")
        hl.addWidget(self.doctor_header_lbl)

        offline_badge = QLabel("Offline Local Mode")
        offline_badge.setObjectName("BadgeLabel")
        offline_badge.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        hl.addWidget(offline_badge, 0, Qt.AlignVCenter)
        main_layout.addWidget(self.header)

        # ── Body: fixed sidebar + stacked pages ───────────────────
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(200)
        sl = QVBoxLayout(self.sidebar)
        sl.setContentsMargins(12, 16, 12, 14)
        sl.setSpacing(6)
        nav_caption = QLabel("WORKSPACE")
        nav_caption.setObjectName("SidebarLabel")
        nav_caption.setContentsMargins(10, 4, 0, 10)
        sl.addWidget(nav_caption)

        self.btn_group = QButtonGroup(self)
        self.btn_group.setExclusive(True)

        menu_items = [
            ("Dashboard", "dashboard", 0),
            ("New Consultation", "consultation", 1),
            ("Patient Records", "records", 2),
            ("Settings", "gear", 3),
            ("Backup && Restore", "backup", 4),
        ]

        self.menu_buttons = {}
        self._menu_icon_kinds = {}
        for label, icon_kind, idx in menu_items:
            btn = QPushButton("  " + label)
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setMinimumHeight(44)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIcon(make_nav_icon(icon_kind, "#d0e9e7", 18))
            btn.setIconSize(QSize(18, 18))
            btn.setToolTip(label.replace("&&", "&") + f"  (Ctrl+{idx + 1})")
            shortcut = QShortcut(QKeySequence(f"Ctrl+{idx + 1}"), self)
            shortcut.activated.connect(lambda i=idx: self.switch_page(i))
            btn.clicked.connect(lambda _checked, i=idx: self.switch_page(i))
            self.btn_group.addButton(btn, idx)
            sl.addWidget(btn)
            self.menu_buttons[idx] = btn
            self._menu_icon_kinds[idx] = icon_kind

        sl.addStretch()

        self.logout_btn = QPushButton("  Logout")
        self.logout_btn.setObjectName("NavButton")
        self.logout_btn.setMinimumHeight(44)
        self.logout_btn.setCursor(Qt.PointingHandCursor)
        self.logout_btn.setIcon(make_nav_icon("logout", "#d0e9e7", 18))
        self.logout_btn.setIconSize(QSize(18, 18))
        self.logout_btn.setStyleSheet(
            "QPushButton#NavButton { color: #e4f2f1; }"
            "QPushButton#NavButton:hover { background: #15595c; color: #ffffff; }"
        )
        self.logout_btn.clicked.connect(self.logout_session)
        sl.addWidget(self.logout_btn)

        body.addWidget(self.sidebar)

        # Stacked workspace pages
        self.stack = QStackedWidget()
        self.dashboard_page = DashboardPage(self.settings)
        self.prescription_page = PrescriptionPage(self.settings)
        self.patient_records_page = PatientRecordsPage(self.settings)
        self.settings_page = SettingsPage(self.settings, self)
        self.backup_page = BackupPage(self.settings)

        self.stack.addWidget(self.dashboard_page)       # 0
        self.stack.addWidget(self.prescription_page)    # 1
        self.stack.addWidget(self.patient_records_page) # 2
        self.stack.addWidget(self.settings_page)        # 3
        self.stack.addWidget(self.backup_page)          # 4

        body.addWidget(self.stack, 1)
        main_layout.addLayout(body, 1)

        # Wire cross-page signals
        self.dashboard_page.navigate_to.connect(self.switch_page)
        self.prescription_page.record_saved.connect(self._on_data_changed)
        self.patient_records_page.start_consultation_for_patient.connect(
            self._open_consultation_for_patient
        )
        self.settings_page.clinic_settings_updated.connect(self.refresh_branding)
        self.backup_page.database_restored.connect(self._on_database_restored)

        # Default to Dashboard
        self.menu_buttons[0].setChecked(True)
        self.switch_page(0)

    def refresh_branding(self) -> None:
        clinic = self.settings.get_clinic_info()
        cname = clinic.get("name") or APP_NAME
        self.setWindowTitle(cname)
        self.brand_title.setText(cname)

        doc = clinic.get("doctor_name", "").strip()
        qual = clinic.get("qualifications", "").strip()
        if doc and qual:
            self.doctor_header_lbl.setText(f"{doc} ({qual})")
        elif doc:
            self.doctor_header_lbl.setText(doc)
        else:
            self.doctor_header_lbl.setText("")

        lp = clinic.get("logo_path", "").strip()
        self.brand_mark.setPixmap(clinic_logo_pixmap(42, lp))
        self.brand_mark.setStyleSheet("background: #ffffff; border: none;")
        self.setWindowIcon(clinic_icon(lp))
        self.dashboard_page.refresh_stats()

    def switch_page(self, idx: int) -> None:
        if idx in self.menu_buttons:
            self.menu_buttons[idx].setChecked(True)
        self.stack.setCurrentIndex(idx)
        for i, btn in self.menu_buttons.items():
            kind = self._menu_icon_kinds[i]
            col = "#ffffff" if i == idx else "#d0e9e7"
            btn.setIcon(make_nav_icon(kind, col, 18))

        if idx == 0:
            self.dashboard_page.refresh_stats()
        elif idx == 2:
            self.patient_records_page.refresh_patients()
        elif idx == 4:
            self.backup_page.refresh_backup_list()

    def _on_data_changed(self) -> None:
        self.dashboard_page.refresh_stats()
        self.patient_records_page.refresh_patients()

    def _open_consultation_for_patient(self, patient_db_id: int) -> None:
        if self.prescription_page.load_patient(patient_db_id):
            self.switch_page(1)

    def _on_database_restored(self) -> None:
        self.prescription_page.start_new_patient(confirm=False)
        self.dashboard_page.refresh_stats()
        self.patient_records_page.refresh_patients()
        self.backup_page.refresh_backup_list()

    def logout_session(self) -> None:
        self.prescription_page.save_draft()
        if not self.settings.get("password_hash", ""):
            dlg = SetPasswordDialog(self.settings, parent=self)
            if dlg.exec() != QDialog.Accepted:
                return
            self.settings_page._update_password_status_label()

        app = QApplication.instance()
        prev_quit = app.quitOnLastWindowClosed() if app else True
        if app:
            app.setQuitOnLastWindowClosed(False)
        try:
            self.hide()
            self.settings.session_password = ""
            if run_app_password_gate(self.settings):
                self.show()
                self.raise_()
                self.activateWindow()
                self.dashboard_page.refresh_stats()
            else:
                if app:
                    app.quit()
        finally:
            if app:
                app.setQuitOnLastWindowClosed(prev_quit)

    def closeEvent(self, event) -> None:
        if hasattr(self, "prescription_page"):
            self.prescription_page.save_draft()
        super().closeEvent(event)

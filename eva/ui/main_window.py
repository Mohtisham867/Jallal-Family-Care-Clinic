"""
Main application window: clinic branding, collapsible sidebar navigation
(Dashboard, New Consultation, Patient Records, Settings, Backup & Restore, Logout),
stacked pages, and auto-backup timer.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon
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

from eva.core.config import APP_ICON, APP_NAME
from eva.core.settings import SettingsManager
from eva.core.styles import clinic_mark_pixmap, make_nav_icon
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
        self._sidebar_preference = settings.get("sidebar_collapsed")
        self._sidebar_collapsed = None
        self.setWindowIcon(QIcon(str(APP_ICON)))
        self.setMinimumSize(850, 460)
        self._setup_ui()
        self.refresh_branding()
        available = self.screen().availableGeometry()
        self.resize(min(1350, available.width() - 24), min(880, available.height() - 36))
        self._update_sidebar()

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
                auto_backup_to(folder)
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

        self.header = QFrame()
        self.header.setObjectName("AppHeader")
        self.header.setFixedHeight(58)
        hl = QHBoxLayout(self.header)
        hl.setContentsMargins(14, 0, 18, 0)
        hl.setSpacing(12)

        self.sidebar_toggle = QPushButton()
        self.sidebar_toggle.setObjectName("SidebarToggle")
        self.sidebar_toggle.setFixedSize(34, 34)
        self.sidebar_toggle.setIcon(make_nav_icon("sidebar", size=21))
        self.sidebar_toggle.setIconSize(QSize(21, 21))
        self.sidebar_toggle.setShortcut("Ctrl+Shift+M")
        self.sidebar_toggle.setCursor(Qt.PointingHandCursor)
        self.sidebar_toggle.clicked.connect(self._toggle_sidebar)
        hl.addWidget(self.sidebar_toggle)

        self.brand_mark = QLabel()
        self.brand_mark.setFixedSize(36, 36)
        self.brand_mark.setAlignment(Qt.AlignCenter)
        hl.addWidget(self.brand_mark)

        self.brand_title = QLabel(APP_NAME)
        self.brand_title.setObjectName("ClinicTitle")
        self.brand_title.setTextFormat(Qt.PlainText)
        self.brand_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        hl.addWidget(self.brand_title, 1)

        self.doctor_header_lbl = QLabel("")
        self.doctor_header_lbl.setObjectName("MutedLabel")
        self.doctor_header_lbl.setTextFormat(Qt.PlainText)
        self.doctor_header_lbl.setMaximumWidth(240)
        hl.addWidget(self.doctor_header_lbl)

        offline_badge = QLabel("●  Offline mode")
        offline_badge.setObjectName("WorkspaceStatus")
        offline_badge.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        hl.addWidget(offline_badge, 0, Qt.AlignVCenter)
        main_layout.addWidget(self.header)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        sl = QVBoxLayout(self.sidebar)
        sl.setContentsMargins(9, 14, 9, 12)
        sl.setSpacing(5)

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
        self._menu_labels = {}
        for label, icon_kind, idx in menu_items:
            btn = QPushButton(label)
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setMinimumHeight(40)
            btn.setCursor(Qt.PointingHandCursor)
            icon = make_nav_icon(icon_kind, "#475569")
            icon.addPixmap(make_nav_icon(icon_kind, "#0f766e").pixmap(40), QIcon.Normal, QIcon.On)
            btn.setIcon(icon)
            btn.setIconSize(QSize(20, 20))
            btn.setAccessibleName(label.replace("&&", "&"))
            btn.setToolTip(btn.accessibleName())
            btn.clicked.connect(lambda _checked, i=idx: self.switch_page(i))
            self.btn_group.addButton(btn, idx)
            sl.addWidget(btn)
            self.menu_buttons[idx] = btn
            self._menu_labels[btn] = label

        sl.addStretch()

        self.logout_btn = QPushButton("Logout")
        self.logout_btn.setObjectName("LogoutButton")
        self.logout_btn.setMinimumHeight(40)
        self.logout_btn.setCursor(Qt.PointingHandCursor)
        self.logout_btn.setIcon(make_nav_icon("logout", "#b91c1c"))
        self.logout_btn.setIconSize(QSize(20, 20))
        self.logout_btn.setAccessibleName("Logout")
        self.logout_btn.setToolTip("Logout")
        self.logout_btn.clicked.connect(self.logout_session)
        sl.addWidget(self.logout_btn)
        self._menu_labels[self.logout_btn] = "Logout"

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
        self.switch_page(0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_sidebar()

    def _toggle_sidebar(self) -> None:
        self._sidebar_preference = not self._sidebar_collapsed
        self._update_sidebar()
        try:
            self.settings.set("sidebar_collapsed", self._sidebar_preference)
        except OSError as exc:
            log_error("Could not save sidebar preference", exc)

    def _update_sidebar(self) -> None:
        compact = self._sidebar_preference if self._sidebar_preference is not None else self.width() < 1100
        if compact == self._sidebar_collapsed:
            return
        self._sidebar_collapsed = compact
        self.sidebar.setFixedWidth(62 if compact else 198)
        for button, label in self._menu_labels.items():
            button.setText("" if compact else label)
            button.setProperty("compact", compact)
            button.style().unpolish(button)
            button.style().polish(button)
        action = "Expand sidebar" if compact else "Collapse sidebar"
        self.sidebar_toggle.setAccessibleName(action)
        self.sidebar_toggle.setToolTip(f"{action} (Ctrl+Shift+M)")

    def refresh_branding(self) -> None:
        clinic = self.settings.get_clinic_info()
        cname = clinic.get("name") or APP_NAME
        self.setWindowTitle(cname)
        self.brand_title.setText(cname)

        doc = clinic.get("doctor_name", "").strip()
        qual = clinic.get("qualifications", "").strip()
        physician = f"{doc} ({qual})" if doc and qual else doc
        self.doctor_header_lbl.setText(physician)
        self.doctor_header_lbl.setToolTip(physician)
        self.doctor_header_lbl.setVisible(bool(physician))
        self.brand_mark.setPixmap(
            clinic_mark_pixmap(clinic.get("logo_path", ""), 36, self.devicePixelRatioF())
        )
        self.dashboard_page.refresh_stats()

    def switch_page(self, idx: int) -> None:
        if idx not in self.menu_buttons:
            return
        self.menu_buttons[idx].setChecked(True)
        self.stack.setCurrentIndex(idx)

        if idx == 0:
            self.dashboard_page.refresh_stats()
        elif idx == 1 and not self.prescription_page.full_name_edit.text().strip():
            self.prescription_page.full_name_edit.setFocus(Qt.OtherFocusReason)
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

"""
Settings page: clinic branding & doctor details, logo upload,
print defaults (A4/A5, Black & White), login password management,
and preserved license/attribution notice.
"""

from __future__ import annotations

import os
import shutil

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from eva import __original_author__, __version__
from eva.core.config import APP_NAME, LOGO_DIR
from eva.core.settings import SettingsManager
from eva.core.styles import clinic_mark_pixmap
from eva.core.utils import hash_password, log_error, verify_password


class SettingsPage(QWidget):
    clinic_settings_updated = Signal()

    def __init__(self, settings: SettingsManager, main_window=None) -> None:
        super().__init__()
        self.settings = settings
        self.main_window = main_window
        self._logo_path = self.settings.get_clinic_info().get("logo_path", "")
        self._setup_ui()

    def _setup_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        # ----- 1. Clinic & Doctor Details -----
        clinic = self.settings.get_clinic_info()
        clinic_group = QGroupBox("Clinic && Physician Details")
        cf = QFormLayout()
        cf.setContentsMargins(16, 18, 16, 14)
        cf.setSpacing(10)

        self.clinic_name_edit = QLineEdit(clinic.get("name", APP_NAME))
        self.tagline_edit = QLineEdit(
            clinic.get("tagline", "Primary Healthcare | Family Medicine | Medical Record")
        )
        self.address_edit = QLineEdit(clinic.get("address", ""))
        self.address_edit.setPlaceholderText("Enter clinic address (printed in slip footer)")
        self.phone_edit = QLineEdit(clinic.get("phone", ""))
        self.phone_edit.setPlaceholderText("Enter clinic contact number")
        self.doctor_name_edit = QLineEdit(clinic.get("doctor_name", ""))
        self.doctor_name_edit.setPlaceholderText("Enter physician full name")
        self.qual_edit = QLineEdit(clinic.get("qualifications", ""))
        self.qual_edit.setPlaceholderText("e.g. MBBS, FCPS (Family Medicine)")
        self.reg_edit = QLineEdit(clinic.get("registration_no", ""))
        self.reg_edit.setPlaceholderText("e.g. PMDC / PMC Registration No.")
        self.disclaimer_edit = QLineEdit(
            clinic.get("footer_disclaimer", "Not valid for court and N.I.C.")
        )

        # Logo row
        logo_row = QWidget()
        lr = QHBoxLayout(logo_row)
        lr.setContentsMargins(0, 0, 0, 0)
        lr.setSpacing(10)
        self.logo_preview = QLabel("Default")
        self.logo_preview.setFixedSize(64, 64)
        self.logo_preview.setAlignment(Qt.AlignCenter)
        self.logo_preview.setStyleSheet(
            "border: 1px dashed #cbd5e1; border-radius: 6px; color: #64748b; background: #f8fafc;"
        )
        self._refresh_logo_preview()

        upload_logo_btn = QPushButton("Choose Logo…")
        upload_logo_btn.clicked.connect(self._upload_logo)
        clear_logo_btn = QPushButton("Use Default")
        clear_logo_btn.clicked.connect(self._clear_logo)
        lr.addWidget(self.logo_preview)
        lr.addWidget(upload_logo_btn)
        lr.addWidget(clear_logo_btn)
        lr.addStretch()

        save_clinic_btn = QPushButton("Save Clinic && Physician Details")
        save_clinic_btn.setObjectName("PrimaryButton")
        save_clinic_btn.setMinimumHeight(38)
        save_clinic_btn.clicked.connect(self._save_clinic_details)

        cf.addRow("Clinic Name:", self.clinic_name_edit)
        cf.addRow("Header Tagline:", self.tagline_edit)
        cf.addRow("Clinic Address:", self.address_edit)
        cf.addRow("Contact Number:", self.phone_edit)
        cf.addRow("Doctor Name:", self.doctor_name_edit)
        cf.addRow("Qualifications:", self.qual_edit)
        cf.addRow("Registration No.:", self.reg_edit)
        cf.addRow("Footer Notice:", self.disclaimer_edit)
        cf.addRow("Clinic Logo:", logo_row)
        cf.addRow("", save_clinic_btn)
        clinic_group.setLayout(cf)
        layout.addWidget(clinic_group)

        # ----- 2. Print Settings -----
        ps = self.settings.get("print_settings", {})
        print_group = QGroupBox("Prescription Slip && Print Settings")
        pf = QFormLayout()
        pf.setContentsMargins(16, 18, 16, 14)
        pf.setSpacing(10)

        self.paper_combo = QComboBox()
        self.paper_combo.addItems(["A4", "A5"])
        saved_paper = ps.get("paper_size", "A4")
        self.paper_combo.setCurrentText(saved_paper if saved_paper in ("A4", "A5") else "A4")

        self.bw_check = QCheckBox("Print in Black && White (Grayscale)")
        self.bw_check.setChecked(bool(ps.get("bw_mode", True)))

        self.margin_spin = QSpinBox()
        self.margin_spin.setRange(5, 25)
        self.margin_spin.setValue(int(ps.get("margin_mm", 10)))
        self.margin_spin.setSuffix(" mm")

        save_print_btn = QPushButton("Save Print Settings")
        save_print_btn.setObjectName("SecondaryAccentButton")
        save_print_btn.setMinimumHeight(36)
        save_print_btn.clicked.connect(self._save_print_settings)

        pf.addRow("Default Paper Size:", self.paper_combo)
        pf.addRow("Color Mode:", self.bw_check)
        pf.addRow("Page Margin:", self.margin_spin)
        pf.addRow("", save_print_btn)
        print_group.setLayout(pf)
        layout.addWidget(print_group)

        # ----- 3. Login Security -----
        sec_group = QGroupBox("Application Login Security")
        sf = QFormLayout()
        sf.setContentsMargins(16, 18, 16, 14)
        sf.setSpacing(10)

        self.pwd_status_lbl = QLabel()
        self._update_password_status_label()

        self.cur_pwd_edit = QLineEdit()
        self.cur_pwd_edit.setEchoMode(QLineEdit.Password)
        self.cur_pwd_edit.setPlaceholderText("Required only if a password is already set")

        self.new_pwd_edit = QLineEdit()
        self.new_pwd_edit.setEchoMode(QLineEdit.Password)
        self.new_pwd_edit.setPlaceholderText("New password (minimum 4 characters)")

        self.confirm_pwd_edit = QLineEdit()
        self.confirm_pwd_edit.setEchoMode(QLineEdit.Password)
        self.confirm_pwd_edit.setPlaceholderText("Confirm new password")

        save_pwd_btn = QPushButton("Update Login Password")
        save_pwd_btn.setObjectName("PrimaryButton")
        save_pwd_btn.setMinimumHeight(36)
        save_pwd_btn.clicked.connect(self._update_password)

        sf.addRow("Current Status:", self.pwd_status_lbl)
        sf.addRow("Current Password:", self.cur_pwd_edit)
        sf.addRow("New Password:", self.new_pwd_edit)
        sf.addRow("Confirm Password:", self.confirm_pwd_edit)
        sf.addRow("", save_pwd_btn)
        sec_group.setLayout(sf)
        layout.addWidget(sec_group)

        # ----- 4. Offline & License Notice -----
        about_group = QGroupBox("Software && License Information")
        al = QVBoxLayout(about_group)
        al.setContentsMargins(16, 16, 16, 14)
        about_lbl = QLabel(
            f"{APP_NAME}  —  Version {__version__}\n"
            "• 100% Offline Desktop Software: All patient records, consultations, and AES-256-GCM encrypted backups remain strictly on this computer.\n"
            "• Built with Python, PySide6 (LGPL v3), SQLAlchemy (MIT), cryptography (Apache 2.0 / BSD), and SQLite (Public Domain).\n"
            f"• Originally derived from the Eva Prescription System by {__original_author__}; customized for {APP_NAME}."
        )
        about_lbl.setWordWrap(True)
        about_lbl.setObjectName("MutedLabel")
        al.addWidget(about_lbl)
        layout.addWidget(about_group)

        layout.addStretch()
        scroll.setWidget(content)

    def _refresh_logo_preview(self) -> None:
        if self._logo_path and os.path.exists(self._logo_path):
            pix = QPixmap(self._logo_path)
            if not pix.isNull():
                self.logo_preview.setPixmap(
                    pix.scaled(58, 58, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
                return
        self.logo_preview.setPixmap(clinic_mark_pixmap("", 48, self.devicePixelRatioF()))

    def _upload_logo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Clinic Logo", "", "Images (*.png *.jpg *.jpeg *.bmp)"
        )
        if not path:
            return
        try:
            if QPixmap(path).isNull():
                QMessageBox.warning(self, "Logo Error", "Choose a valid image file.")
                return
            dest = LOGO_DIR / ("clinic_logo" + os.path.splitext(path)[1].lower())
            if os.path.abspath(path) != str(dest):
                shutil.copy2(path, dest)
            self._logo_path = str(dest)
            self._refresh_logo_preview()
        except Exception as e:
            log_error("_upload_logo failed", e)
            QMessageBox.critical(self, "Logo Error", f"Could not load logo:\n{e}")

    def _clear_logo(self) -> None:
        self._logo_path = ""
        self._refresh_logo_preview()

    def _save_clinic_details(self) -> None:
        name = self.clinic_name_edit.text().strip() or APP_NAME
        self.clinic_name_edit.setText(name)
        clinic_cfg = {
            "name": name,
            "tagline": self.tagline_edit.text().strip()
            or "Primary Healthcare | Family Medicine | Medical Record",
            "address": self.address_edit.text().strip(),
            "phone": self.phone_edit.text().strip(),
            "doctor_name": self.doctor_name_edit.text().strip(),
            "qualifications": self.qual_edit.text().strip(),
            "registration_no": self.reg_edit.text().strip(),
            "logo_path": self._logo_path,
            "footer_disclaimer": self.disclaimer_edit.text().strip()
            or "Not valid for court and N.I.C.",
        }
        self.settings.set("clinic", clinic_cfg)
        self.clinic_settings_updated.emit()
        QMessageBox.information(
            self, "Saved", "Clinic and physician details have been saved."
        )

    def _save_print_settings(self) -> None:
        self.settings.set(
            "print_settings",
            {
                "paper_size": self.paper_combo.currentText(),
                "bw_mode": self.bw_check.isChecked(),
                "margin_mm": self.margin_spin.value(),
            },
        )
        QMessageBox.information(self, "Saved", "Print settings saved.")

    def _update_password_status_label(self) -> None:
        has_pwd = bool(self.settings.get("password_hash", ""))
        if has_pwd:
            self.pwd_status_lbl.setText("Mandatory password lock active (PBKDF2-SHA256)")
            self.pwd_status_lbl.setStyleSheet("color: #059669; font-weight: 700;")
        else:
            self.pwd_status_lbl.setText("Password setup required on next login")
            self.pwd_status_lbl.setStyleSheet("color: #d97706; font-weight: 700;")

    def _update_password(self) -> None:
        stored_hash = self.settings.get("password_hash", "")
        if stored_hash:
            if not verify_password(self.cur_pwd_edit.text(), stored_hash):
                QMessageBox.warning(
                    self, "Incorrect Password", "Current password is incorrect."
                )
                return

        new_pwd = self.new_pwd_edit.text()
        confirm = self.confirm_pwd_edit.text()

        if not new_pwd:
            QMessageBox.warning(
                self,
                "Password Required",
                "Password protection is mandatory and cannot be disabled.\n"
                "Enter a new password to update it.",
            )
            return

        if len(new_pwd) < 4:
            QMessageBox.warning(
                self, "Weak Password", "Password must be at least 4 characters."
            )
            return
        if new_pwd != confirm:
            QMessageBox.warning(
                self, "Mismatch", "New password and confirmation do not match."
            )
            return
        self.settings.set("password_hash", hash_password(new_pwd))
        QMessageBox.information(
            self, "Password Updated", "Login password has been updated."
        )

        self.cur_pwd_edit.clear()
        self.new_pwd_edit.clear()
        self.confirm_pwd_edit.clear()
        self._update_password_status_label()

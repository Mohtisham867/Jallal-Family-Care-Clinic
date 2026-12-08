"""
Local password-based login and lock screen dialogs.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from eva.core.config import APP_NAME
from eva.core.settings import SettingsManager
from eva.core.styles import clinic_mark_pixmap
from eva.core.utils import hash_password, log_error, verify_password


def _clinic_header(dialog: QDialog, clinic: dict) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(10)
    mark = QLabel()
    mark.setPixmap(clinic_mark_pixmap(clinic.get("logo_path", ""), 36, dialog.devicePixelRatioF()))
    name = QLabel(clinic.get("name") or APP_NAME)
    name.setObjectName("ClinicTitle")
    name.setWordWrap(True)
    row.addWidget(mark)
    row.addWidget(name, 1)
    return row


class AppPasswordDialog(QDialog):
    def __init__(
        self, expected_hash: str, settings: SettingsManager | None = None, parent=None
    ):
        super().__init__(parent)
        self.expected_hash = expected_hash
        self.settings = settings
        clinic = settings.get_clinic_info() if settings is not None else {}
        clinic_name = clinic.get("name") or APP_NAME
        self.setWindowTitle(f"{clinic_name} — Login")
        self.setModal(True)
        self.setMinimumWidth(380)
        self._attempts = 0
        self._unlocked = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        layout.addLayout(_clinic_header(self, clinic))

        subtitle = QLabel("Enter your clinic password to continue.")
        subtitle.setObjectName("MutedLabel")
        layout.addWidget(subtitle)

        self.pwd_edit = QLineEdit()
        self.pwd_edit.setEchoMode(QLineEdit.Password)
        self.pwd_edit.setPlaceholderText("Password")
        self.pwd_edit.setAccessibleName("Clinic password")
        self.pwd_edit.setMinimumHeight(38)
        self.pwd_edit.returnPressed.connect(self.try_unlock)
        layout.addWidget(self.pwd_edit)

        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #dc2626; font-size: 12px;")
        layout.addWidget(self.error_label)

        btn_row = QHBoxLayout()
        quit_btn = QPushButton("Exit")
        quit_btn.clicked.connect(self.reject)
        ok_btn = QPushButton("Login")
        ok_btn.setObjectName("PrimaryButton")
        ok_btn.clicked.connect(self.try_unlock)
        btn_row.addStretch()
        btn_row.addWidget(quit_btn)
        btn_row.addWidget(ok_btn)
        layout.addLayout(btn_row)

        self.pwd_edit.setFocus()

    def try_unlock(self) -> None:
        pwd = self.pwd_edit.text()
        if verify_password(pwd, self.expected_hash):
            self._unlocked = True
            if self.settings is not None and not self.expected_hash.startswith("pbkdf2$"):
                try:
                    self.settings.set("password_hash", hash_password(pwd))
                except Exception as e:
                    log_error("AppPasswordDialog: legacy hash upgrade failed", e)
            self.accept()
            return
        self._attempts += 1
        self.pwd_edit.clear()
        remaining = max(0, 5 - self._attempts)
        self.error_label.setText(
            f"Incorrect password. {remaining} attempt(s) remaining."
        )
        if self._attempts >= 5:
            QMessageBox.critical(
                self,
                "Access Locked",
                f"Too many incorrect login attempts. {APP_NAME} will now close.",
            )
            self.reject()


class SetPasswordDialog(QDialog):
    """Mandatory initial password setup dialog when no password has been configured yet."""

    def __init__(self, settings: SettingsManager, first_run: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        clinic = settings.get_clinic_info()
        clinic_name = clinic.get("name") or APP_NAME
        self.setWindowTitle(
            f"{clinic_name} — Initial Security Setup" if first_run else "Set Login Password"
        )
        self.setModal(True)
        self.setMinimumWidth(400)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)

        layout.addLayout(_clinic_header(self, clinic))

        info = QLabel("Create a password for this clinic computer.")
        info.setWordWrap(True)
        info.setObjectName("MutedLabel")
        layout.addWidget(info)

        self.p1 = QLineEdit()
        self.p1.setEchoMode(QLineEdit.Password)
        self.p1.setPlaceholderText("New password (minimum 4 characters)")
        self.p1.setMinimumHeight(36)
        layout.addWidget(self.p1)

        self.p2 = QLineEdit()
        self.p2.setEchoMode(QLineEdit.Password)
        self.p2.setPlaceholderText("Confirm password")
        self.p2.setMinimumHeight(36)
        self.p2.returnPressed.connect(self._save)
        layout.addWidget(self.p2)

        self.err = QLabel("")
        self.err.setStyleSheet("color: #dc2626; font-size: 12px;")
        layout.addWidget(self.err)

        row = QHBoxLayout()
        cancel = QPushButton("Exit" if first_run else "Cancel")
        cancel.clicked.connect(self.reject)
        save_btn = QPushButton("Set Password & Continue" if first_run else "Set Password & Lock")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._save)
        row.addStretch()
        row.addWidget(cancel)
        row.addWidget(save_btn)
        layout.addLayout(row)

    def _save(self) -> None:
        a = self.p1.text()
        b = self.p2.text()
        if len(a) < 4:
            self.err.setText("Password must be at least 4 characters.")
            return
        if a != b:
            self.err.setText("Passwords do not match.")
            return
        self.settings.set("password_hash", hash_password(a))
        self.accept()


def run_app_password_gate(settings: SettingsManager, parent=None) -> bool:
    """
    Mandatory password protection gate:
    - If no password exists yet, forces initial password creation before entry.
    - Otherwise verifies the stored PBKDF2 password hash.
    """
    pwd_hash = settings.get("password_hash", "")
    if not pwd_hash:
        setup_dlg = SetPasswordDialog(settings, first_run=True, parent=parent)
        return setup_dlg.exec() == QDialog.Accepted and bool(settings.get("password_hash", ""))
    dlg = AppPasswordDialog(pwd_hash, settings=settings, parent=parent)
    return dlg.exec() == QDialog.Accepted and dlg._unlocked

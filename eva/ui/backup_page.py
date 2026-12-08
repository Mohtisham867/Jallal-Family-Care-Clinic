"""
Backup & Restore page:
- Password-protected encrypted database backups (.jfcbak)
- Safe restoration with integrity & password validation + automatic pre-restore backup
- Automatic local backup schedule
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from eva.core.config import BACKUP_DIR
from eva.core.settings import SettingsManager
from eva.core.utils import (
    BackupError,
    InvalidBackupError,
    PasswordRequiredError,
    WrongPasswordError,
    auto_backup_to,
    backup_database_to,
    is_encrypted_backup,
    log_error,
    restore_backup_file,
)


class BackupPage(QWidget):
    database_restored = Signal()

    def __init__(self, settings: SettingsManager) -> None:
        super().__init__()
        self.settings = settings
        self._setup_ui()
        self.refresh_backup_list()

    def _setup_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(16)

        title = QLabel("Backup & Restore")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        # ----- 1. Password-Protected Backup -----
        bak_group = QGroupBox("Create Encrypted Backup")
        bf = QFormLayout()
        bf.setContentsMargins(16, 18, 16, 14)
        bf.setSpacing(10)

        hint = QLabel(
            "Protect patient confidentiality with an AES-256-GCM password-encrypted backup (.jfcbak). "
            "Backups are created safely using SQLite's online backup API."
        )
        hint.setWordWrap(True)
        hint.setObjectName("MutedLabel")
        bf.addRow(hint)

        self.bak_pwd_edit = QLineEdit()
        self.bak_pwd_edit.setEchoMode(QLineEdit.Password)
        self.bak_pwd_edit.setPlaceholderText("Enter backup encryption password (min 12 chars)")

        self.bak_pwd_confirm = QLineEdit()
        self.bak_pwd_confirm.setEchoMode(QLineEdit.Password)
        self.bak_pwd_confirm.setPlaceholderText("Confirm backup password")

        btn_row = QHBoxLayout()
        enc_bak_btn = QPushButton("Create Password-Protected Backup...")
        enc_bak_btn.setObjectName("PrimaryButton")
        enc_bak_btn.setMinimumHeight(38)
        enc_bak_btn.clicked.connect(self._create_encrypted_backup_dialog)

        plain_bak_btn = QPushButton("Export Unencrypted (.db)...")
        plain_bak_btn.setMinimumHeight(38)
        plain_bak_btn.clicked.connect(self._create_plain_backup_dialog)

        btn_row.addWidget(enc_bak_btn)
        btn_row.addWidget(plain_bak_btn)
        btn_row.addStretch()

        bf.addRow("Backup Password:", self.bak_pwd_edit)
        bf.addRow("Confirm Password:", self.bak_pwd_confirm)
        bf.addRow("", btn_row)
        bak_group.setLayout(bf)
        layout.addWidget(bak_group)

        # ----- 2. Restore Backup -----
        res_group = QGroupBox("Restore Database from Backup")
        rl = QVBoxLayout(res_group)
        rl.setContentsMargins(16, 18, 16, 14)
        rl.setSpacing(10)

        res_hint = QLabel(
            "Restore from an encrypted (.jfcbak) or standard (.db) backup file. "
            "The backup password and SQLite integrity are verified first, and a safety copy "
            "of your current database is automatically saved before restoration."
        )
        res_hint.setWordWrap(True)
        res_hint.setObjectName("MutedLabel")
        rl.addWidget(res_hint)

        restore_btn = QPushButton("Select Backup File && Restore...")
        restore_btn.setObjectName("SecondaryAccentButton")
        restore_btn.setMinimumHeight(40)
        restore_btn.clicked.connect(self._restore_backup_dialog)
        rl.addWidget(restore_btn)
        layout.addWidget(res_group)

        # ----- 3. Automatic Local Backup -----
        auto_group = QGroupBox("Automatic Local Backup")
        af = QFormLayout()
        af.setContentsMargins(16, 18, 16, 14)
        af.setSpacing(10)

        ab = self.settings.get("auto_backup", {})
        self.auto_check = QCheckBox("Enable encrypted automatic backup")
        schedule_hint = QLabel("Automatic backups use your login password at the time of backup. Keep old passwords for recovery; seven recent encrypted backups are retained.")
        schedule_hint.setWordWrap(True)
        schedule_hint.setObjectName("MutedLabel")
        af.addRow(schedule_hint)
        self.auto_check.setChecked(bool(ab.get("enabled", False)))

        folder_wrap = QWidget()
        fw = QHBoxLayout(folder_wrap)
        fw.setContentsMargins(0, 0, 0, 0)
        fw.setSpacing(8)
        self.auto_folder_edit = QLineEdit(ab.get("folder", ""))
        self.auto_folder_edit.setReadOnly(True)
        choose_folder_btn = QPushButton("Choose Folder...")
        choose_folder_btn.clicked.connect(self._choose_auto_folder)
        fw.addWidget(self.auto_folder_edit, 1)
        fw.addWidget(choose_folder_btn)

        self.auto_interval_spin = QSpinBox()
        self.auto_interval_spin.setRange(5, 10080)
        self.auto_interval_spin.setValue(int(ab.get("interval_minutes", 60)))
        self.auto_interval_spin.setSuffix(" minutes")

        self.last_backup_lbl = QLabel(ab.get("last_backup") or "Never")
        self.last_backup_lbl.setObjectName("MutedLabel")

        auto_btns = QHBoxLayout()
        save_auto_btn = QPushButton("Save Schedule")
        save_auto_btn.setObjectName("PrimaryButton")
        save_auto_btn.clicked.connect(self._save_auto_backup)
        run_now_btn = QPushButton("Run Auto-Backup Now")
        run_now_btn.clicked.connect(self._run_auto_backup_now)
        auto_btns.addWidget(save_auto_btn)
        auto_btns.addWidget(run_now_btn)
        auto_btns.addStretch()

        af.addRow("", self.auto_check)
        af.addRow("Destination Folder:", folder_wrap)
        af.addRow("Backup Interval:", self.auto_interval_spin)
        af.addRow("Last Auto-Backup:", self.last_backup_lbl)
        af.addRow("", auto_btns)
        auto_group.setLayout(af)
        layout.addWidget(auto_group)

        # ----- 4. Local Safety Backups -----
        hist_group = QGroupBox(f"Automatic Pre-Migration && Safety Backups ({BACKUP_DIR})")
        hl = QVBoxLayout(hist_group)
        hl.setContentsMargins(16, 18, 16, 14)
        self.safety_list = QListWidget()
        self.safety_list.setMaximumHeight(150)
        hl.addWidget(self.safety_list)
        layout.addWidget(hist_group)

        layout.addStretch()
        scroll.setWidget(content)

    def refresh_backup_list(self) -> None:
        self.safety_list.clear()
        if BACKUP_DIR.exists():
            files = sorted(
                BACKUP_DIR.glob("*"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for fp in files[:30]:
                size_kb = max(1, fp.stat().st_size // 1024)
                ts = datetime.fromtimestamp(fp.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
                self.safety_list.addItem(f"{fp.name}   ({size_kb} KB • {ts})")

    def _create_encrypted_backup_dialog(self) -> None:
        p1 = self.bak_pwd_edit.text()
        p2 = self.bak_pwd_confirm.text()
        if len(p1) < 12:
            QMessageBox.warning(
                self, "Password Required", "Enter a backup password of at least 12 characters."
            )
            return
        if p1 != p2:
            QMessageBox.warning(
                self, "Password Mismatch", "Backup password and confirmation do not match."
            )
            return

        folder = QFileDialog.getExistingDirectory(self, "Select Folder for Encrypted Backup")
        if not folder:
            return
        try:
            saved = backup_database_to(folder, password=p1)
            self.bak_pwd_edit.clear()
            self.bak_pwd_confirm.clear()
            QMessageBox.information(
                self,
                "Backup Created",
                f"Password-protected backup saved to:\n{saved}",
            )
        except Exception as e:
            log_error("_create_encrypted_backup_dialog failed", e)
            QMessageBox.critical(self, "Backup Failed", str(e))

    def _create_plain_backup_dialog(self) -> None:
        if QMessageBox.question(self, "Unencrypted patient data",
            "This export contains readable confidential patient records. Use encrypted backup instead unless a protected destination is required. Continue?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        folder = QFileDialog.getExistingDirectory(self, "Select Folder for Unencrypted Backup")
        if not folder:
            return
        try:
            saved = backup_database_to(folder, password=None)
            QMessageBox.information(
                self, "Backup Created", f"Database backup saved to:\n{saved}"
            )
        except Exception as e:
            log_error("_create_plain_backup_dialog failed", e)
            QMessageBox.critical(self, "Backup Failed", str(e))

    def _restore_backup_dialog(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Clinic Backup File",
            "",
            "Clinic Backups (*.jfcbak *.db);;All Files (*.*)",
        )
        if not file_path:
            return
        src = Path(file_path)
        pwd = None
        if is_encrypted_backup(src):
            pwd, ok = QInputDialog.getText(
                self,
                "Backup Password Required",
                "Enter the password used to protect this backup:",
                QLineEdit.Password,
            )
            if not ok:
                return
            if not pwd:
                QMessageBox.warning(self, "Missing Password", "Backup password is required.")
                return

        confirm = QMessageBox.question(
            self,
            "Confirm Database Restore",
            "Restoring will replace the active clinic database with the selected backup.\n"
            "A safety copy of your current database will be created automatically first.\n\n"
            "Continue?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        try:
            summary = restore_backup_file(src, password=pwd)
            self.refresh_backup_list()
            self.database_restored.emit()
            QMessageBox.information(
                self,
                "Restore Complete",
                f"Database restored successfully.\n"
                f"Patients: {summary['patients']}\n"
                f"Consultations: {summary['consultations']}",
            )
        except (PasswordRequiredError, WrongPasswordError, InvalidBackupError, BackupError) as e:
            QMessageBox.warning(self, "Restore Failed", str(e))
        except Exception as e:
            log_error("_restore_backup_dialog failed", e)
            QMessageBox.critical(self, "Restore Error", f"Could not restore backup:\n{e}")

    def _choose_auto_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Auto-Backup Folder")
        if folder:
            self.auto_folder_edit.setText(folder)

    def _save_auto_backup(self) -> None:
        enabled = self.auto_check.isChecked()
        folder = self.auto_folder_edit.text().strip()
        if enabled and not folder:
            QMessageBox.warning(self, "Missing Folder", "Choose a destination folder first.")
            return
        ab = self.settings.get("auto_backup", {})
        ab["enabled"] = enabled
        ab["folder"] = folder
        ab["interval_minutes"] = self.auto_interval_spin.value()
        self.settings.set("auto_backup", ab)
        QMessageBox.information(self, "Saved", "Automatic backup schedule saved.")

    def _run_auto_backup_now(self) -> None:
        folder = self.auto_folder_edit.text().strip()
        if not folder:
            QMessageBox.warning(self, "Missing Folder", "Choose a destination folder first.")
            return
        try:
            saved = auto_backup_to(folder, self.settings.session_password)
            now_str = datetime.now().isoformat()
            ab = self.settings.get("auto_backup", {})
            ab["last_backup"] = now_str
            self.settings.set("auto_backup", ab)
            self.last_backup_lbl.setText(now_str)
            QMessageBox.information(self, "Auto-Backup Complete", f"Saved to:\n{saved}")
        except Exception as e:
            log_error("_run_auto_backup_now failed", e)
            QMessageBox.critical(self, "Backup Failed", str(e))

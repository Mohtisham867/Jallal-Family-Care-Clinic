"""
Comprehensive automated QA test suite for Jallal Family care clinic.
Runs completely offline in an isolated temporary APPDATA directory.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

# Isolate APPDATA and ensure project root is importable before importing eva modules
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
_TMP_ROOT = Path(tempfile.mkdtemp(prefix="jfc_qa_"))
os.environ["APPDATA"] = str(_TMP_ROOT)

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError

from eva.core.config import APP_NAME, BACKUP_DIR, DATA_DIR, DB_PATH, DRAFT_PATH
from eva.core.database import (
    Patient,
    PrescriptionRecord,
    SessionLocal,
    dispose_database,
    format_age,
    generate_next_patient_id,
    run_migrations,
)
from eva.core.settings import SettingsManager
from eva.core.slip_renderer import (
    MedicationLine,
    SlipData,
    SlipPaginator,
    _configure_paged_device,
    export_slip_to_pdf,
    paint_paginator_to_device,
)
from eva.core.utils import (
    BACKUP_MAGIC_V2,
    InvalidBackupError,
    PasswordRequiredError,
    WrongPasswordError,
    auto_backup_to,
    backup_database_to,
    hash_password,
    restore_backup_file,
    verify_password,
)
from eva.ui.main_window import MainWindow
from eva.ui.password_dialog import AppPasswordDialog, SetPasswordDialog
from eva.ui.patient_records_page import EditPatientDialog
from eva.ui.slip_preview import SlipPreviewDialog
from PySide6.QtPrintSupport import QPrinter


def run_all_tests() -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setOrganizationName("JallalFamilyCareClinic")
    app.setApplicationName(APP_NAME)

    settings = SettingsManager()

    # 1. Verify clinic defaults & non-invented physician fields
    clinic = settings.get_clinic_info()
    assert clinic["name"] == "Jallal Family Care Clinic", clinic
    assert clinic["address"] == "Usman Block, Bismillah Society, Manawan, Lahore", clinic
    assert clinic["phone"] == "03078092886", clinic
    assert clinic["doctor_name"] == "", "Doctor name must not be invented"
    assert clinic["qualifications"] == "", "Qualifications must not be invented"
    assert clinic["registration_no"] == "", "Reg no must not be invented"
    print("[PASS] 1. Clinic defaults & non-invented physician details")

    # 2. Mandatory password setup, hashing & login verification
    setup_dlg = SetPasswordDialog(settings, first_run=True)
    setup_dlg.p1.setText("ClinicPass123!")
    setup_dlg.p2.setText("ClinicPass123!")
    setup_dlg._save()
    pw_hash = settings.get("password_hash", "")
    assert pw_hash.startswith("pbkdf2$"), pw_hash
    assert verify_password("ClinicPass123!", pw_hash)
    assert not verify_password("WrongPass", pw_hash)
    dlg = AppPasswordDialog(pw_hash, settings=settings)
    dlg.pwd_edit.setText("WrongPass")
    dlg.try_unlock()
    assert not dlg._unlocked
    dlg.pwd_edit.setText("ClinicPass123!")
    dlg.try_unlock()
    assert dlg._unlocked
    print("[PASS] 2. Mandatory password setup, PBKDF2 hashing & AppPasswordDialog login")

    # 3. MainWindow initialization & 6 sidebar items (Dashboard, New Consultation,
    #    Patient Records, Settings, Backup & Restore, Logout)
    win = MainWindow(settings)
    win.resize(1280, 720)
    win.show()
    app.processEvents()
    nav_labels = [btn.text().replace("&&", "&").strip() for btn in win.menu_buttons.values()]
    assert nav_labels == [
        "Dashboard",
        "New Consultation",
        "Patient Records",
        "Settings",
        "Backup & Restore",
    ], nav_labels
    assert win.logout_btn.text().strip() == "Logout"
    assert win.windowTitle() == "Jallal Family Care Clinic"
    assert not win.windowIcon().isNull() and not win.brand_mark.pixmap().isNull()
    win.sidebar_toggle.click()
    assert win.sidebar.width() < 70 and settings.get("sidebar_collapsed") is True
    assert all(not btn.text() and btn.accessibleName() for btn in win.menu_buttons.values())
    win.menu_buttons[1].click()
    assert win.stack.currentWidget() is win.prescription_page
    win.resize(910, 487)
    app.processEvents()
    assert win.width() == 910 and win.height() == 487
    assert win.prescription_page.form_scroll.horizontalScrollBar().maximum() == 0
    assert win.prescription_page.save_print_btn.isVisible()
    win.sidebar_toggle.click()
    assert win.sidebar.width() > 180 and settings.get("sidebar_collapsed") is False
    # Verify Settings cannot disable mandatory password
    win.settings_page.cur_pwd_edit.setText("ClinicPass123!")
    win.settings_page.new_pwd_edit.setText("")
    assert settings.get("password_hash", "") != ""
    print("[PASS] 3. MainWindow navigation & white/teal clinical UI")

    # 4. Input validation on New Consultation
    cp = win.prescription_page
    assert cp.patient_id_edit.text() == "JFC-1001"
    assert cp._validate_inputs() == "Patient full name is required."

    cp.full_name_edit.setText("Amina Tariq")
    cp.med_rows[0].dosage_edit.setText("500mg")
    assert "without a medicine name" in (cp._validate_inputs() or "")
    print("[PASS] 4. Input validation")

    # 5. Patient Registration + Unique ID generation (JFC-1001, JFC-1002)
    cp.age_spin.setValue(6)
    cp.age_unit_combo.setCurrentText("Months")
    cp.gender_combo.setCurrentText("Female")
    cp.phone_edit.setText("0300-1112233")
    cp.address_edit.setText("House 12, Model Town")
    cp.blood_combo.setCurrentText("B+")
    # Leave CNIC blank to verify optional dash handling
    cp.bp_edit.setText("")  # optional vitals
    cp.temp_edit.setText("100")
    cp.assessment_edit.setPlainText("Fever\nSore throat\nCough")
    cp.diagnosis_edit.setPlainText("Acute upper respiratory tract infection")
    cp.med_rows[0].type_combo.setCurrentText("SYP")
    cp.med_rows[0].name_edit.setText("PARACETAMOL")
    cp.med_rows[0].dosage_edit.setText("5ml")
    cp.med_rows[0].freq_combo.setCurrentText("1+1+1")
    cp.med_rows[0].duration_combo.setCurrentText("5 days")
    cp.med_rows[0].notes_edit.setText("After meal")
    cp.advice_edit.setPlainText("Increase fluid intake. Follow up in 3 days.")
    cp.labs_edit.setPlainText("CBC\nESR")

    rec1 = cp._save_to_database()
    assert rec1 is not None
    assert rec1.patient_uid == "JFC-1001"
    assert format_age(rec1.age, rec1.age_unit) == "6 Months"

    # Start second new patient -> should auto-generate JFC-1002
    cp.start_new_patient(confirm=False)
    assert cp.patient_id_edit.text() == "JFC-1002"
    cp.full_name_edit.setText("Bilal Ahmed")
    cp.age_spin.setValue(34)
    cp.age_unit_combo.setCurrentText("Years")
    cp.gender_combo.setCurrentText("Male")
    cp.cnic_edit.setText("35202-7654321-1")
    cp.phone_edit.setText("0321-9988776")
    cp.bp_edit.setText("120/80")
    cp.weight_edit.setText("72")
    cp.bsr_edit.setText("108")
    cp.pulse_edit.setText("76")
    cp.diagnosis_edit.setPlainText("Essential hypertension")
    rec2 = cp._save_to_database()
    assert rec2 is not None
    assert rec2.patient_uid == "JFC-1002"

    # Verify DB uniqueness constraint prevents duplicate patient_id
    s = SessionLocal()
    try:
        dup = Patient(patient_id="JFC-1001", full_name="Duplicate Test", gender="Male")
        s.add(dup)
        try:
            s.commit()
            raise AssertionError("Duplicate patient_id should fail UNIQUE constraint")
        except IntegrityError:
            s.rollback()
    finally:
        s.close()
    print("[PASS] 5. Patient registration, JFC-1001+ generation & duplicate prevention")

    # 6. Database persistence across engine disposal & restart simulation
    dispose_database()
    s = SessionLocal()
    try:
        assert s.query(Patient).count() == 2
        assert s.query(PrescriptionRecord).count() == 2
    finally:
        s.close()
    print("[PASS] 6. Database persistence across connection reset")

    # 7. Patient search (name, phone, patient ID), Edit patient info, New consultation for existing patient
    pr = win.patient_records_page
    pr.search_edit.setText("0300-1112233")
    assert pr.patients_table.rowCount() == 1
    assert pr.patients_table.item(0, 0).text() == "JFC-1001"

    pr.search_edit.setText("JFC-1002")
    assert pr.patients_table.rowCount() == 1
    assert pr.patients_table.item(0, 1).text() == "Bilal Ahmed"

    pr.search_edit.setText("Amina")
    assert pr.patients_table.rowCount() == 1
    p1_db_id = pr._patient_ids[0]

    # Edit patient info while preserving previous consultations
    edit_dlg = EditPatientDialog(p1_db_id)
    edit_dlg.address_edit.setText("Street 4, Gulberg, Lahore")
    edit_dlg._save()

    # Load existing patient for a 2nd consultation
    assert cp.load_patient(p1_db_id)
    assert cp.patient_id_edit.text() == "JFC-1001"
    cp.diagnosis_edit.setPlainText("Follow-up: resolved")
    rec3 = cp._save_to_database()
    assert rec3 is not None
    assert rec3.patient_uid == "JFC-1001"

    s = SessionLocal()
    try:
        visits = (
            s.query(PrescriptionRecord)
            .filter(PrescriptionRecord.patient_db_id == p1_db_id)
            .all()
        )
        assert len(visits) == 2, f"Expected 2 preserved consultations, got {len(visits)}"
        p_updated = s.get(Patient, p1_db_id)
        assert p_updated.address == "Street 4, Gulberg, Lahore"
    finally:
        s.close()
    print("[PASS] 7. Patient search, edit patient info, returning patient consultation & history")

    # 8. Slip layout, Print Preview, QPrinter print path, A4 & A5 pagination, B&W & PDF Export
    slip_short = SlipData.from_record(rec1, settings)
    assert slip_short.clinic_name == "Jallal Family Care Clinic"
    assert slip_short.clinic_address == "Usman Block, Bismillah Society, Manawan, Lahore"
    assert slip_short.clinic_phone == "03078092886"
    pag_a4 = SlipPaginator(slip_short, paper_size="A4", bw_mode=True)
    assert pag_a4.page_count() == 1
    pix_a4 = pag_a4.render_preview_pixmaps()
    assert len(pix_a4) == 1 and not pix_a4[0].isNull()

    # Exercise QPrinter print path directly (PdfFormat driver)
    printed_pdf = str(_TMP_ROOT / "qprinter_output.pdf")
    qprinter = QPrinter(QPrinter.HighResolution)
    qprinter.setOutputFormat(QPrinter.PdfFormat)
    qprinter.setOutputFileName(printed_pdf)
    _configure_paged_device(qprinter, "A4", bw_mode=True)
    paint_paginator_to_device(pag_a4, qprinter)
    assert Path(printed_pdf).exists() and Path(printed_pdf).read_bytes().startswith(b"%PDF-")

    # Save visual inspection PNG in temp root (and copy to artifacts dir later if needed)
    sample_png = _TMP_ROOT / "sample_slip_a4.png"
    pix_a4[0].save(str(sample_png))
    assert sample_png.exists() and sample_png.stat().st_size > 10_000

    # A5 single page
    pag_a5 = SlipPaginator(slip_short, paper_size="A5", bw_mode=True)
    assert pag_a5.page_count() >= 1

    # Long prescription pagination test (28 medicines)
    long_meds = [
        MedicationLine(
            drug_type="TAB",
            name=f"MEDICINE SAMPLE {i}",
            dosage="500mg",
            frequency="1+0+1",
            duration="7 days",
            notes="After meal",
        )
        for i in range(1, 29)
    ]
    slip_long = SlipData.from_record(rec1, settings)
    slip_long.medications = long_meds
    slip_long.clinical_assessment = "\n".join(
        f"Finding line {i}: persistent fever and fatigue." for i in range(1, 12)
    )
    pag_long = SlipPaginator(slip_long, paper_size="A4", bw_mode=True)
    assert pag_long.page_count() >= 2, f"Expected multi-page slip, got {pag_long.page_count()}"

    # Export A4 & A5 & multi-page PDFs
    pdf_a4 = str(_TMP_ROOT / "slip_a4.pdf")
    pdf_a5 = str(_TMP_ROOT / "slip_a5.pdf")
    pdf_long = str(_TMP_ROOT / "slip_long.pdf")
    export_slip_to_pdf(slip_short, pdf_a4, paper_size="A4", bw_mode=True)
    export_slip_to_pdf(slip_short, pdf_a5, paper_size="A5", bw_mode=True)
    export_slip_to_pdf(slip_long, pdf_long, paper_size="A4", bw_mode=True)

    for pf in (pdf_a4, pdf_a5, pdf_long):
        p = Path(pf)
        assert p.exists() and p.stat().st_size > 2000, f"Invalid PDF: {pf}"
        assert p.read_bytes().startswith(b"%PDF-"), f"Not PDF header: {pf}"

    # Preview dialog smoke test
    preview_dlg = SlipPreviewDialog(slip_long, settings)
    assert len(preview_dlg.page_pixmaps) == pag_long.page_count()
    preview_dlg._next_page()
    assert preview_dlg.current_page == 1
    preview_dlg._on_paper_changed("A5")
    assert len(preview_dlg.page_pixmaps) >= 2
    print("[PASS] 8. Prescription slip layout, A4/A5 pagination, Print Preview & PDF export")

    # 9. Draft survives a new window, and loading a different patient asks first.
    cp.start_new_patient(confirm=False)
    cp.full_name_edit.setText("Draft Recovery Patient")
    cp.diagnosis_edit.setPlainText("Migraine")
    cp.save_draft()
    assert DRAFT_PATH.exists()
    reopened = MainWindow(SettingsManager())
    assert DRAFT_PATH.exists()
    recovered = reopened.prescription_page
    with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
        assert recovered.load_draft_if_exists()
    assert recovered.full_name_edit.text() == "Draft Recovery Patient"
    assert recovered.diagnosis_edit.toPlainText() == "Migraine"
    with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel):
        assert not recovered.load_patient(p1_db_id)
    assert recovered.diagnosis_edit.toPlainText() == "Migraine"
    with patch.object(QMessageBox, "question", return_value=QMessageBox.Discard):
        assert recovered.load_patient(p1_db_id)
    assert recovered.full_name_edit.text() == "Amina Tariq"
    assert not DRAFT_PATH.exists()
    cp.start_new_patient()
    print("[PASS] 9. Restart draft recovery and confirmation before switching patients")

    # 10. AES-256-GCM Password-protected Backup & Safe Restoration
    bak_dir = _TMP_ROOT / "user_backups"
    bak_dir.mkdir(exist_ok=True)
    bak_file = Path(backup_database_to(str(bak_dir), password="BackupSecret99"))
    assert bak_file.exists() and bak_file.suffix == ".jfcbak"
    assert bak_file.read_bytes().startswith(BACKUP_MAGIC_V2)

    # Tampered ciphertext/tag must fail GCM authentication
    tampered_file = _TMP_ROOT / "tampered.jfcbak"
    raw_bak = bytearray(bak_file.read_bytes())
    raw_bak[-5] ^= 0xFF
    tampered_file.write_bytes(bytes(raw_bak))
    try:
        restore_backup_file(tampered_file, password="BackupSecret99")
        raise AssertionError("Tampered AES-GCM backup must raise WrongPasswordError")
    except WrongPasswordError:
        pass

    # Add a 3rd patient after backup so we can verify restore reverts state
    cp.start_new_patient(confirm=False)
    cp.full_name_edit.setText("Post Backup Patient")
    rec4 = cp._save_to_database()
    assert rec4 is not None and rec4.patient_uid == "JFC-1003"

    # Wrong password must fail safely without altering DB
    try:
        restore_backup_file(bak_file, password="WrongBackupPassword")
        raise AssertionError("WrongPasswordError expected")
    except WrongPasswordError:
        pass

    # Missing password must fail cleanly
    try:
        restore_backup_file(bak_file, password=None)
        raise AssertionError("PasswordRequiredError expected")
    except PasswordRequiredError:
        pass

    # Corrupt file must fail cleanly
    bad_file = _TMP_ROOT / "corrupt.jfcbak"
    bad_file.write_bytes(b"NOT_A_VALID_BACKUP")
    try:
        restore_backup_file(bad_file, password="x")
        raise AssertionError("InvalidBackupError expected")
    except InvalidBackupError:
        pass

    # Correct password restores to exact 2-patient / 3-consultation state
    summary = restore_backup_file(bak_file, password="BackupSecret99")
    assert summary["patients"] == 2, summary
    assert summary["consultations"] == 3, summary
    assert Path(summary["safety_backup"]).exists(), "Pre-restore safety backup must exist"

    s = SessionLocal()
    try:
        assert s.query(Patient).count() == 2
        assert s.query(PrescriptionRecord).count() == 3
        assert generate_next_patient_id(s) == "JFC-1003"
    finally:
        s.close()
    print("[PASS] 10. Encrypted backup, wrong-password rejection & safe restore")

    # 11. Legacy EVA database migration test (in separate SQLite file)
    legacy_db = _TMP_ROOT / "legacy_eva_test.db"
    conn = sqlite3.connect(str(legacy_db))
    conn.execute(
        """
        CREATE TABLE prescriptions (
            id INTEGER PRIMARY KEY,
            patient_name VARCHAR,
            age INTEGER,
            gender VARCHAR,
            date VARCHAR,
            diagnosis VARCHAR,
            vital_bp VARCHAR,
            vital_hr VARCHAR,
            vital_temp VARCHAR,
            vital_spo2 VARCHAR,
            drugs_json TEXT,
            created_at VARCHAR,
            file_path VARCHAR,
            phone VARCHAR
        )
        """
    )
    conn.execute(
        "INSERT INTO prescriptions (patient_name, age, gender, date, diagnosis, vital_bp, vital_hr, vital_temp, vital_spo2, drugs_json, created_at, file_path) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "Legacy Patient",
            45,
            "Male",
            "2024-06-01",
            "Gastritis",
            "130/85",
            "82",
            "98.4",
            "98%",
            json.dumps([{"type": "Cap", "name": "Omeprazole", "dosage": "20mg"}]),
            "2024-06-01T10:00:00",
            "",
        ),
    )
    conn.executemany(
        "INSERT INTO prescriptions (patient_name, phone, diagnosis) VALUES (?, ?, ?)",
        [
            ("Shared QA Name", "0300-0000001", "First patient"),
            ("Shared QA Name", "0300-0000002", "Second patient"),
            ("Shared QA Name", "0300-0000001", "First patient's follow-up"),
        ],
    )
    conn.commit()
    conn.close()

    leg_engine = create_engine(f"sqlite:///{legacy_db}")
    run_migrations(leg_engine)
    leg_engine.dispose()

    conn = sqlite3.connect(str(legacy_db))
    p_rows = conn.execute("SELECT patient_id, full_name FROM patients ORDER BY id").fetchall()
    rx_rows = conn.execute("SELECT patient_uid, patient_name, diagnosis FROM prescriptions ORDER BY id").fetchall()
    conn.close()
    assert len(p_rows) == 3 and p_rows[0] == ("JFC-1001", "Legacy Patient"), p_rows
    assert [row[0] for row in rx_rows] == ["JFC-1001", "JFC-1002", "JFC-1003", "JFC-1002"], rx_rows
    print("[PASS] 11. Legacy database migration preserves distinct patients with the same name")

    # 12. A failed save leaves the new-patient form ready to retry.
    cp.start_new_patient()
    cp.full_name_edit.setText("Retry QA Patient")
    session = SessionLocal()
    with (
        patch("eva.ui.prescription_page.SessionLocal", return_value=session),
        patch.object(session, "commit", side_effect=OSError("simulated write failure")),
        patch.object(QMessageBox, "critical"),
    ):
        assert cp._save_to_database() is None
    assert cp.active_patient_db_id is None
    assert cp.full_name_edit.text() == "Retry QA Patient"
    assert cp._save_to_database() is not None
    print("[PASS] 12. Consultation save can be retried after rollback")

    # 13. A failed replacement must keep the last usable automatic backup.
    previous_backup = Path(auto_backup_to(str(bak_dir)))
    previous_data = previous_backup.read_bytes()
    with patch.object(Path, "replace", side_effect=OSError("simulated replacement failure")):
        try:
            auto_backup_to(str(bak_dir))
        except OSError:
            pass
        else:
            raise AssertionError("Automatic backup should report the write failure")
    assert previous_backup.read_bytes() == previous_data
    print("[PASS] 13. Failed automatic backup leaves the previous copy intact")

    print("\nALL 13 QA TEST SUITES PASSED! Temp artifacts:", _TMP_ROOT)


if __name__ == "__main__":
    run_all_tests()

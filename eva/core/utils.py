"""
Shared helpers: logging, password hashing, filename sanitization,
and password-protected database backup & safe restoration.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import shutil
import sqlite3
import tempfile
import traceback
import zlib
from datetime import datetime
from contextlib import closing
from pathlib import Path
from typing import Dict, Optional

from PySide6.QtWidgets import QMessageBox

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from eva.core.config import APP_NAME, BACKUP_DIR, DB_PATH, LOG_PATH
from eva.core.database import checkpoint_wal, dispose_database, run_migrations, safe_backup_db, _create_engine_for

BACKUP_MAGIC_V1 = b"JFCBAK01"
BACKUP_MAGIC_V2 = b"JFCBAK02"  # PBKDF2-HMAC-SHA256 + AES-256-GCM AEAD


class BackupError(Exception):
    """Base error for backup/restore operations."""


class PasswordRequiredError(BackupError):
    """Raised when restoring an encrypted backup without a password."""


class WrongPasswordError(BackupError):
    """Raised when the backup password is incorrect or data is tampered."""


class InvalidBackupError(BackupError):
    """Raised when the selected file is not a valid clinic database backup."""


def log_error(context: str, exc: Optional[Exception] = None) -> None:
    try:
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > 2_000_000:
            try:
                data = LOG_PATH.read_bytes()
                LOG_PATH.write_bytes(data[-1_000_000:])
            except Exception:
                pass
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now().isoformat()}] {context}\n")
            if exc is not None:
                f.write(traceback.format_exc())
            else:
                f.write("(no exception object)\n")
            f.write("\n" + "-" * 60 + "\n")
    except Exception:
        pass


def global_exception_hook(exctype, value, tb) -> None:
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now().isoformat()}] UNCAUGHT EXCEPTION\n")
            f.write("".join(traceback.format_exception(exctype, value, tb)))
            f.write("\n" + "-" * 60 + "\n")
    except Exception:
        pass
    try:
        QMessageBox.critical(
            None,
            "Unexpected Error",
            "An unexpected error occurred and has been logged.\n"
            f"Details: {value}\n\n"
            f"You can continue using {APP_NAME}, or restart if needed.",
        )
    except Exception:
        pass
    import sys

    sys.__excepthook__(exctype, value, tb)


def hash_password(password: str) -> str:
    """Salted PBKDF2 hash stored as 'pbkdf2$<iterations>$<salt_hex>$<digest_hex>'."""
    salt = os.urandom(16)
    iterations = 200_000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify salted PBKDF2 (and legacy SHA-256) password hashes in constant time."""
    if not stored_hash:
        return False
    if stored_hash.startswith("pbkdf2$"):
        try:
            _, iterations_s, salt_hex, digest_hex = stored_hash.split("$", 3)
            salt = bytes.fromhex(salt_hex)
            expected = bytes.fromhex(digest_hex)
            iterations = int(iterations_s)
            if not 1 <= iterations <= 2_000_000 or len(salt) != 16 or len(expected) != 32:
                return False
        except (ValueError, IndexError):
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, iterations
        )
        return hmac.compare_digest(actual, expected)
    legacy = hashlib.sha256(password.encode("utf-8")).hexdigest()
    return hmac.compare_digest(legacy, stored_hash)


def sanitize_filename_part(s: str) -> str:
    s = (s or "").strip()
    for ch in '\\/:*?"<>|-':
        s = s.replace(ch, "_")
    s = " ".join(s.split())
    s = s.replace(" ", "_")
    return s or "Unknown"


def generate_slip_pdf_filename(
    patient_uid: str, patient_name: str, visit_date: str
) -> str:
    uid_part = sanitize_filename_part(patient_uid or "JFC")
    name_part = sanitize_filename_part(patient_name or "Patient")
    date_part = sanitize_filename_part(visit_date or datetime.now().strftime("%Y-%m-%d"))
    return f"{uid_part}_{name_part}_{date_part}.pdf"


# ---------------------------------------------------------------------------
# Authenticated Encryption Helpers for Password-Protected Backups
# ---------------------------------------------------------------------------
def _derive_aes_gcm_key(password: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=390_000,
    )
    return kdf.derive(password.encode("utf-8"))


def _derive_backup_keys_v1(password: str, salt: bytes) -> tuple[bytes, bytes]:
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, 200_000, dklen=64
    )
    return derived[:32], derived[32:]


def _ctr_xor(data: bytes, enc_key: bytes, nonce: bytes) -> bytes:
    """Legacy v1 stream cipher helper for restoring JFCBAK01 backups."""
    out = bytearray(len(data))
    mv = memoryview(data)
    offset = 0
    counter = 0
    total = len(data)
    while offset < total:
        block = hashlib.sha256(
            enc_key + nonce + counter.to_bytes(8, "big")
        ).digest()
        chunk_len = min(32, total - offset)
        for i in range(chunk_len):
            out[offset + i] = mv[offset + i] ^ block[i]
        offset += chunk_len
        counter += 1
    return bytes(out)


def is_encrypted_backup(file_path: Path) -> bool:
    try:
        with open(file_path, "rb") as f:
            head = f.read(len(BACKUP_MAGIC_V2))
            return head in (BACKUP_MAGIC_V1, BACKUP_MAGIC_V2)
    except Exception:
        return False


def create_plain_backup(dest_path: Path) -> Path:
    if not DB_PATH.exists():
        raise FileNotFoundError("No database file found to back up.")
    checkpoint_wal()
    safe_backup_db(dest_path)
    return dest_path


def create_encrypted_backup(dest_path: Path, password: str) -> Path:
    """
    Create a password-protected, authenticated encrypted backup (.jfcbak) using
    SQLite's online backup API, zlib compression, PBKDF2-HMAC-SHA256 (390,000
    iterations), and standard AES-256-GCM AEAD encryption.
    """
    if not password:
        raise ValueError("A backup password is required.")
    if not DB_PATH.exists():
        raise FileNotFoundError("No database file found to back up.")

    checkpoint_wal()
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_db_str = tempfile.mkstemp(prefix="jfc_bak_", suffix=".db")
    os.close(fd)
    tmp_db = Path(tmp_db_str)
    try:
        safe_backup_db(tmp_db)
        raw_bytes = tmp_db.read_bytes()
    finally:
        try:
            tmp_db.unlink(missing_ok=True)
        except Exception:
            pass

    compressed = zlib.compress(raw_bytes, level=6)
    salt = os.urandom(16)
    nonce = os.urandom(12)
    key = _derive_aes_gcm_key(password, salt)
    header = BACKUP_MAGIC_V2 + salt + nonce
    ciphertext_and_tag = AESGCM(key).encrypt(nonce, compressed, header)
    payload = header + ciphertext_and_tag

    tmp_out = dest_path.with_suffix(dest_path.suffix + ".tmp")
    tmp_out.write_bytes(payload)
    tmp_out.replace(dest_path)
    return dest_path


def backup_database_to(dest_folder: str, password: Optional[str] = None) -> str:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    if password:
        dest_path = Path(dest_folder) / f"jfc_clinic_backup_{ts}.jfcbak"
        create_encrypted_backup(dest_path, password)
    else:
        dest_path = Path(dest_folder) / f"jfc_clinic_backup_{ts}.db"
        create_plain_backup(dest_path)
    return str(dest_path)


def auto_backup_to(dest_folder: str, password: str = "") -> str:
    """Create a new encrypted snapshot before pruning older automatic backups."""
    if not password:
        raise PasswordRequiredError("Log in to enable encrypted automatic backups.")
    dest_dir = Path(dest_folder)
    dest_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    dest_path = dest_dir / f"jfc_auto_backup_{ts}.jfcbak"
    create_encrypted_backup(dest_path, password)
    # Keep seven successful encrypted snapshots. Never delete legacy plain files silently.
    snapshots = sorted(dest_dir.glob("jfc_auto_backup_*.jfcbak"), reverse=True)
    for old_file in snapshots[7:]:
        try:
            old_file.unlink()
        except OSError as exc:
            log_error("Old backup cleanup failed", exc)
    return str(dest_path)


def _validate_sqlite_backup(db_file: Path) -> Dict[str, int]:
    """Ensure the candidate file is a valid clinic SQLite DB and return counts."""
    try:
        conn = sqlite3.connect(str(db_file), timeout=10)
    except Exception as e:
        raise InvalidBackupError(f"Could not open backup database: {e}") from e
    try:
        res = conn.execute("PRAGMA integrity_check").fetchone()
        if not res or str(res[0]).lower() != "ok":
            raise InvalidBackupError("Backup database failed integrity verification.")
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "prescriptions" not in tables and "patients" not in tables:
            raise InvalidBackupError(
                "This file does not appear to be a valid clinic backup."
            )
        p_cnt = (
            conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
            if "patients" in tables
            else 0
        )
        c_cnt = (
            conn.execute("SELECT COUNT(*) FROM prescriptions").fetchone()[0]
            if "prescriptions" in tables
            else 0
        )
        return {"patients": int(p_cnt), "consultations": int(c_cnt)}
    except InvalidBackupError:
        raise
    except Exception as e:
        raise InvalidBackupError(f"Invalid SQLite database: {e}") from e
    finally:
        conn.close()


def restore_backup_file(src_path: Path, password: Optional[str] = None) -> Dict[str, object]:
    """
    Safely restore either an encrypted (.jfcbak) or plain (.db) clinic backup:
    1. Decrypt and verify HMAC (if encrypted).
    2. Validate SQLite integrity & schema before touching live data.
    3. Create a pre-restore safety backup of the current live DB.
    4. Dispose active SQLAlchemy connections, replace DB_PATH, remove stale WAL/SHM.
    5. Run safe migrations in case an older backup was restored.
    """
    if not src_path.exists():
        raise FileNotFoundError(f"Backup file not found: {src_path}")

    raw = src_path.read_bytes()
    fd, tmp_db_str = tempfile.mkstemp(prefix=".jfc_restore_", suffix=".db", dir=DB_PATH.parent)
    os.close(fd)
    tmp_db = Path(tmp_db_str)

    try:
        if raw.startswith(BACKUP_MAGIC_V2):
            if not password:
                raise PasswordRequiredError(
                    "This backup is password-protected. Please enter the backup password."
                )
            header_len = len(BACKUP_MAGIC_V2) + 16 + 12
            if len(raw) < header_len + 16 + 1:
                raise InvalidBackupError("Encrypted backup file is incomplete or corrupted.")
            salt = raw[len(BACKUP_MAGIC_V2) : len(BACKUP_MAGIC_V2) + 16]
            nonce = raw[len(BACKUP_MAGIC_V2) + 16 : header_len]
            header = raw[:header_len]
            ct_and_tag = raw[header_len:]
            key = _derive_aes_gcm_key(password, salt)
            try:
                compressed = AESGCM(key).decrypt(nonce, ct_and_tag, header)
                decompressed = zlib.decompress(compressed)
            except InvalidTag as e:
                raise WrongPasswordError(
                    "Incorrect backup password or corrupted backup file."
                ) from e
            except Exception as e:
                raise InvalidBackupError(f"Failed to decompress backup: {e}") from e
            tmp_db.write_bytes(decompressed)
        elif raw.startswith(BACKUP_MAGIC_V1):
            if not password:
                raise PasswordRequiredError(
                    "This backup is password-protected. Please enter the backup password."
                )
            header_len = len(BACKUP_MAGIC_V1) + 16 + 16
            min_len = header_len + 32 + 1
            if len(raw) < min_len:
                raise InvalidBackupError("Encrypted backup file is incomplete or corrupted.")
            salt = raw[len(BACKUP_MAGIC_V1) : len(BACKUP_MAGIC_V1) + 16]
            nonce = raw[len(BACKUP_MAGIC_V1) + 16 : header_len]
            stored_tag = raw[header_len : header_len + 32]
            ciphertext = raw[header_len + 32 :]

            enc_key, mac_key = _derive_backup_keys_v1(password, salt)
            expected_tag = hmac.new(
                mac_key, raw[:header_len] + ciphertext, hashlib.sha256
            ).digest()
            if not hmac.compare_digest(expected_tag, stored_tag):
                raise WrongPasswordError(
                    "Incorrect backup password or corrupted backup file."
                )
            try:
                decompressed = zlib.decompress(_ctr_xor(ciphertext, enc_key, nonce))
            except Exception as e:
                raise InvalidBackupError(f"Failed to decompress backup: {e}") from e
            tmp_db.write_bytes(decompressed)
        elif raw.startswith(b"SQLite format 3\x00"):
            tmp_db.write_bytes(raw)
        else:
            raise InvalidBackupError(
                "Unsupported file format. Select a .jfcbak or .db clinic backup."
            )

        _validate_sqlite_backup(tmp_db)
        # Migrate and validate the candidate before touching the live database.
        staged_engine = _create_engine_for(tmp_db)
        try:
            run_migrations(staged_engine)
        finally:
            staged_engine.dispose()
        counts = _validate_sqlite_backup(tmp_db)

        safety_path = ""
        if DB_PATH.exists():
            ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            safety_file = BACKUP_DIR / f"pre_restore_{ts}.db"
            # Failure must abort restoration, not silently discard the current records.
            safe_backup_db(safety_file)
            safety_path = str(safety_file)

        # SQLite's backup API updates the destination transactionally, including WAL.
        # Never unlink active WAL/SHM files or overwrite the live DB with shutil.copy.
        dispose_database()
        with closing(sqlite3.connect(str(tmp_db), timeout=30)) as src:
            with closing(sqlite3.connect(str(DB_PATH), timeout=30)) as dst:
                src.backup(dst)
        dispose_database()

        return {
            "patients": counts["patients"],
            "consultations": counts["consultations"],
            "safety_backup": safety_path,
        }
    finally:
        try:
            tmp_db.unlink(missing_ok=True)
        except Exception:
            pass

"""
SQLAlchemy models, engine, safe migrations, and session helpers.

Design goals for multi-year clinic use:
- WAL mode + sensible PRAGMAs so concurrent readers and long uptime
  do not bloat the journal.
- Short-lived sessions preferred (`session_scope`); safe online backup API.
- Automatic pre-migration backup before applying any schema changes.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Generator, Optional

from sqlalchemy import (
    Column,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
    func,
    text as sa_text,
)
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from eva.core.config import BACKUP_DIR, DB_PATH, LEGACY_DB_CANDIDATES

Base = declarative_base()


class Patient(Base):
    __tablename__ = "patients"

    id = Column(Integer, primary_key=True)
    patient_id = Column(String, unique=True, nullable=False, index=True)  # e.g. JFC-1001
    full_name = Column(String, nullable=False, index=True)
    age_value = Column(Integer, nullable=True)
    age_unit = Column(String, default="Years")  # "Years" or "Months"
    gender = Column(String, nullable=False, default="Male")
    cnic = Column(String, default="")
    phone = Column(String, default="", index=True)
    address = Column(Text, default="")
    blood_group = Column(String, default="")
    created_at = Column(String, default="")
    updated_at = Column(String, default="")


class PrescriptionRecord(Base):
    __tablename__ = "prescriptions"

    id = Column(Integer, primary_key=True)
    patient_db_id = Column(
        Integer, ForeignKey("patients.id", ondelete="SET NULL"), nullable=True, index=True
    )
    patient_uid = Column(String, index=True, default="")
    patient_name = Column(String, index=True, default="")
    age = Column(Integer, nullable=True)
    age_unit = Column(String, default="Years")
    gender = Column(String, default="")
    cnic = Column(String, default="")
    phone = Column(String, default="")
    address = Column(Text, default="")
    blood_group = Column(String, default="")
    date = Column(String, index=True, default="")
    clinical_assessment = Column(Text, default="")
    diagnosis = Column(Text, default="")
    vital_bp = Column(String, default="")
    vital_hr = Column(String, default="")  # Pulse rate (bpm)
    vital_temp = Column(String, default="")  # Temperature (°F)
    vital_weight = Column(String, default="")  # Weight (kg)
    vital_bsr = Column(String, default="")  # Blood sugar (BSR)
    vital_spo2 = Column(String, default="")  # Legacy field preserved for migrations
    drugs_json = Column(Text, default="[]")
    advice = Column(Text, default="")
    lab_tests = Column(Text, default="")
    created_at = Column(String, default="")
    updated_at = Column(String, default="")
    file_path = Column(String, default="")


# Legacy models kept strictly so pre-existing Eva databases migrate safely
class Drug(Base):
    __tablename__ = "drugs"
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    drug_type = Column(String)
    dosage = Column(String)
    times_per_day = Column(Integer, default=1)
    times_left = Column(Integer, default=1)
    times_right = Column(Integer, default=3)
    time_of_day = Column(String, default="Morning")
    before_after_meal = Column(String)
    duration_days = Column(Integer, default=7)
    N = Column(Integer, default=1)
    details = Column(Text)


class DiseasePreset(Base):
    __tablename__ = "disease_presets"
    id = Column(Integer, primary_key=True)
    disease_name = Column(String, unique=True, nullable=False)
    drugs_json = Column(Text)


def _configure_sqlite_connection(dbapi_conn, connection_record):
    """WAL + durability for multi-year reliability and concurrent readers."""
    cur = dbapi_conn.cursor()
    try:
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.execute("PRAGMA temp_store=MEMORY")
        cur.execute("PRAGMA cache_size=-64000")
    finally:
        cur.close()


def _create_engine_for(db_path: Path):
    eng = create_engine(
        f"sqlite:///{db_path}",
        echo=False,
        connect_args={"check_same_thread": False, "timeout": 30},
        pool_pre_ping=True,
    )
    event.listen(eng, "connect", _configure_sqlite_connection)
    return eng


def safe_backup_db(dest_path: Path, src_path: Path = DB_PATH) -> None:
    """Publish a complete SQLite snapshot while retaining any previous copy on failure."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if not src_path.exists():
        raise FileNotFoundError(f"Database file not found: {src_path}")
    with TemporaryDirectory(prefix=".clinic-backup-", dir=dest_path.parent) as directory:
        snapshot = Path(directory) / "snapshot.db"
        source_uri = f"{src_path.resolve().as_uri()}?mode=ro"
        with (
            closing(sqlite3.connect(source_uri, uri=True, timeout=30)) as src,
            closing(sqlite3.connect(snapshot)) as dst,
        ):
            src.backup(dst)
        snapshot.replace(dest_path)


def _adopt_legacy_database_if_needed() -> None:
    """
    If clinic.db does not exist yet, check if an older Eva database exists.
    Back it up safely before copying it into the new clinic database path.
    """
    if DB_PATH.exists():
        return
    for candidate in LEGACY_DB_CANDIDATES:
        if candidate.exists() and candidate.stat().st_size > 0:
            try:
                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                BACKUP_DIR.mkdir(parents=True, exist_ok=True)
                safe_backup_db(BACKUP_DIR / f"pre_migration_legacy_{ts}.db", src_path=candidate)
                safe_backup_db(DB_PATH, src_path=candidate)
                break
            except Exception:
                pass


_adopt_legacy_database_if_needed()

engine = _create_engine_for(DB_PATH)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _schema_needs_migration(eng) -> bool:
    """Check whether existing database requires table creation or column additions."""
    if not DB_PATH.exists() or DB_PATH.stat().st_size == 0:
        return False
    with eng.connect() as conn:
        tables = {
            r[0]
            for r in conn.execute(
                sa_text("SELECT name FROM sqlite_master WHERE type='table'")
            ).fetchall()
        }
        if not tables:
            return False
        if "patients" not in tables or "prescriptions" not in tables:
            return True
        p_cols = {
            r[1] for r in conn.execute(sa_text("PRAGMA table_info(prescriptions)")).fetchall()
        }
        needed_p = {
            "patient_db_id",
            "patient_uid",
            "age_unit",
            "cnic",
            "phone",
            "address",
            "blood_group",
            "clinical_assessment",
            "vital_weight",
            "vital_bsr",
            "advice",
            "lab_tests",
            "updated_at",
        }
        if not needed_p.issubset(p_cols):
            return True
    return False


def run_migrations(target_engine=None) -> None:
    """
    Safely back up the existing database before applying schema changes,
    create missing tables/columns, and migrate legacy prescription rows into
    linked Patient records with unique JFC-1001+ IDs.
    """
    eng = target_engine or engine

    # 1. Back up existing DB before schema changes
    if _schema_needs_migration(eng):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_file = BACKUP_DIR / f"pre_migration_{ts}.db"
        try:
            safe_backup_db(backup_file, src_path=DB_PATH)
        except Exception:
            pass

    # 2. Create any new tables
    Base.metadata.create_all(eng)

    # 3. Add missing columns to prescriptions / drugs if upgrading
    prescription_alters = {
        "patient_db_id": "INTEGER",
        "patient_uid": "VARCHAR DEFAULT ''",
        "age_unit": "VARCHAR DEFAULT 'Years'",
        "cnic": "VARCHAR DEFAULT ''",
        "phone": "VARCHAR DEFAULT ''",
        "address": "TEXT DEFAULT ''",
        "blood_group": "VARCHAR DEFAULT ''",
        "clinical_assessment": "TEXT DEFAULT ''",
        "vital_weight": "VARCHAR DEFAULT ''",
        "vital_bsr": "VARCHAR DEFAULT ''",
        "advice": "TEXT DEFAULT ''",
        "lab_tests": "TEXT DEFAULT ''",
        "updated_at": "VARCHAR DEFAULT ''",
    }
    with eng.connect() as conn:
        existing_p = {
            r[1] for r in conn.execute(sa_text("PRAGMA table_info(prescriptions)")).fetchall()
        }
        changed = False
        for col_name, col_def in prescription_alters.items():
            if col_name not in existing_p:
                conn.execute(
                    sa_text(f"ALTER TABLE prescriptions ADD COLUMN {col_name} {col_def}")
                )
                changed = True
        if changed:
            conn.commit()

        # Ensure indexes exist for fast patient/visit lookup
        conn.execute(
            sa_text(
                "CREATE INDEX IF NOT EXISTS ix_prescriptions_patient_uid ON prescriptions (patient_uid)"
            )
        )
        conn.execute(
            sa_text(
                "CREATE INDEX IF NOT EXISTS ix_prescriptions_patient_db_id ON prescriptions (patient_db_id)"
            )
        )
        conn.commit()

    # 4. Backfill legacy prescriptions without a Patient record
    SessionCls = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)
    session = SessionCls()
    try:
        unlinked = (
            session.query(PrescriptionRecord)
            .filter(PrescriptionRecord.patient_db_id.is_(None))
            .order_by(PrescriptionRecord.id.asc())
            .all()
        )
        if unlinked:
            for rec in unlinked:
                pname = (rec.patient_name or "").strip()
                phone = (rec.phone or "").strip()
                cnic = (rec.cnic or "").strip()
                patient = _match_legacy_patient(session, pname, phone, cnic, rec.patient_uid)
                if patient is None:
                    new_uid = generate_next_patient_id(session)
                    now_iso = datetime.now().isoformat()
                    patient = Patient(
                        patient_id=new_uid,
                        full_name=pname or "Unknown Patient",
                        age_value=rec.age,
                        age_unit=rec.age_unit or "Years",
                        gender=(rec.gender or "Male") or "Male",
                        cnic=cnic,
                        phone=phone,
                        address=rec.address or "",
                        blood_group=rec.blood_group or "",
                        created_at=rec.created_at or now_iso,
                        updated_at=now_iso,
                    )
                    session.add(patient)
                    session.flush()
                rec.patient_db_id = patient.id
                rec.patient_uid = patient.patient_id
            session.commit()
    except Exception:
        session.rollback()
    finally:
        session.close()


def _match_legacy_patient(session: Session, name: str, phone: str, cnic: str, uid: str) -> Patient | None:
    # A name alone cannot identify a patient, including when a supplied phone differs.
    if not name or not (uid or cnic or phone):
        return None
    query = session.query(Patient).filter(func.lower(Patient.full_name) == name.lower())
    if uid:
        query = query.filter(Patient.patient_id == uid)
    elif cnic:
        query = query.filter(Patient.cnic == cnic)
    else:
        query = query.filter(Patient.phone == phone)
    matches = query.limit(2).all()
    return matches[0] if len(matches) == 1 else None


def generate_next_patient_id(session: Session) -> str:
    """
    Generate the next unique patient ID in the format JFC-1001, JFC-1002, ...
    Always inspects existing JFC-* IDs so duplicates never occur.
    """
    rows = session.query(Patient.patient_id).all()
    max_num = 1000
    existing_set = set()
    for (pid,) in rows:
        if not pid:
            continue
        existing_set.add(pid.strip().upper())
        if pid.upper().startswith("JFC-"):
            suffix = pid[4:].strip()
            if suffix.isdigit():
                val = int(suffix)
                if val > max_num:
                    max_num = val
    next_num = max_num + 1
    candidate = f"JFC-{next_num}"
    while candidate.upper() in existing_set:
        next_num += 1
        candidate = f"JFC-{next_num}"
    return candidate


def format_age(age_value: Optional[int], age_unit: str = "Years") -> str:
    if age_value is None or age_value <= 0:
        return ""
    unit = (age_unit or "Years").strip()
    if age_value == 1 and unit.endswith("s"):
        unit = unit[:-1]
    return f"{age_value} {unit}"


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    """Preferred way to touch the DB — always closes cleanly."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_session() -> Session:
    """Return a new session. Caller must close (prefer session_scope)."""
    return SessionLocal()


def dispose_database() -> None:
    """Close all pooled connections (used prior to restoring a DB backup)."""
    engine.dispose()


def checkpoint_wal() -> None:
    """Flush WAL frames into main DB file safely."""
    try:
        with engine.connect() as conn:
            conn.execute(sa_text("PRAGMA wal_checkpoint(TRUNCATE)"))
            conn.commit()
    except Exception:
        pass


run_migrations(engine)

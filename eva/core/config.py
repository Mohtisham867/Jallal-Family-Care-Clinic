"""
Paths, constants, and clinical UI theme configuration.

All application data lives under the OS-standard AppData location so the
program is portable and survives reinstalls without polluting the install
directory.
"""

from __future__ import annotations

import copy
import os
from pathlib import Path

from PySide6.QtCore import QStandardPaths

APP_NAME = "Jallal Family Care Clinic"
APP_DIR_NAME = "JallalFamilyCareClinic"
ASSETS_DIR = Path(__file__).resolve().parents[1] / "assets"
CLINIC_MARK = ASSETS_DIR / "clinic-mark.png"
APP_ICON = ASSETS_DIR / "clinic.ico"


def _resolve_data_dir() -> Path:
    """Resolve a stable, deterministic per-user application data directory."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata)
    else:
        loc = QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)
        base = Path(loc) if loc else (Path.home() / ".local" / "share")
    d = base / APP_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------------------
# Data locations
# ---------------------------------------------------------------------------
DATA_DIR = _resolve_data_dir()
DB_PATH = DATA_DIR / "clinic.db"
SETTINGS_PATH = DATA_DIR / "settings.json"
LOGO_DIR = DATA_DIR / "logos"
LOGO_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_DIR = DATA_DIR / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)
EXPORTS_DIR = DATA_DIR / "exports"
EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATE_DIR = DATA_DIR / "templates"
TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
DRAFT_PATH = DATA_DIR / "draft_consultation.json"
LOG_PATH = DATA_DIR / "error_log.txt"

# Possible legacy database locations from prior Eva versions
def _legacy_db_candidates() -> list[Path]:
    appdata = os.environ.get("APPDATA")
    candidates = []
    if appdata:
        ap = Path(appdata)
        candidates.extend([
            ap / "eva.db",
            ap / "Eva" / "eva.db",
            ap / "Eva-Dev" / "eva.db",
            ap / "EvaClinic" / "Eva" / "eva.db",
            ap / "EvaClinic" / "Eva-Dev" / "eva.db",
        ])
    return candidates


LEGACY_DB_CANDIDATES = _legacy_db_candidates()

# ---------------------------------------------------------------------------
# Clinical domain constants
# ---------------------------------------------------------------------------
GENDER_OPTIONS = ["Male", "Female", "Other"]
AGE_UNIT_OPTIONS = ["Years", "Months"]
BLOOD_GROUP_OPTIONS = ["", "A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]

DRUG_FORM_OPTIONS = [
    "", "TAB", "CAP", "SYP", "SUSP", "INJ", "AMP", "DROP",
    "OINT", "CREAM", "GEL", "SUPP", "SPRAY", "SOL",
    "PATCH", "POWDER", "INHALER", "SACHET",
]

FREQUENCY_SUGGESTIONS = [
    "", "1+0+0", "0+1+0", "0+0+1", "1+0+1", "1+1+1", "1+1+0", "0+1+1",
    "OD", "BD", "TDS", "QID", "HS", "SOS", "STAT",
]

DURATION_SUGGESTIONS = [
    "", "3 days", "5 days", "7 days", "10 days", "14 days", "1 month", "As directed",
]

# Legacy alias retained for backward compatibility with unused modules
DRUG_TYPE_OPTIONS = [
    "Tab", "Cap", "Syr", "Susp", "Inj", "Amp", "Drop",
    "Oint", "Cream", "Gel", "Supp", "Spray", "Sol",
    "Patch", "Powder", "Inhaler", "Custom",
]

# ---------------------------------------------------------------------------
# Clean white + subtle teal medical theme
# ---------------------------------------------------------------------------
THEME_CLINICAL_TEAL = {
    "bg_color": "#f8fafc",
    "panel_color": "#ffffff",
    "accent_color": "#0d9488",
    "accent_hover": "#0f766e",
    "accent_soft": "#f0fdfa",
    "text_color": "#0f172a",
    "header_bg": "#ffffff",
    "sidebar_bg": "#ffffff",
    "menu_text_color": "#475569",
    "menu_hover_color": "#f0fdfa",
    "menu_active_bg": "#0d9488",
    "menu_active_text": "#ffffff",
    "scrollbar_track": "#f1f5f9",
    "scrollbar_handle": "#cbd5e1",
    "group_border_color": "#e2e8f0",
    "field_bg_color": "#ffffff",
    "field_text_color": "#0f172a",
    "field_border_color": "#cbd5e1",
    "contact_info_color": "#64748b",
    "sidebar_border": "#e2e8f0",
    "success_color": "#059669",
    "warning_color": "#d97706",
    "danger_color": "#dc2626",
}

THEME_PRESETS = {
    "clinical_teal": THEME_CLINICAL_TEAL,
}

DEFAULT_SETTINGS = {
    "theme_preset": "clinical_teal",
    "theme": copy.deepcopy(THEME_CLINICAL_TEAL),
    "font": {
        "family": "Segoe UI",
        "size": 13,
    },
    "clinic": {
        "name": "Jallal Family Care Clinic",
        "tagline": "Primary Healthcare | Family Medicine | Medical Record",
        "address": "Usman Block, Bismillah Society, Manawan, Lahore",
        "phone": "03078092886",
        "doctor_name": "",
        "qualifications": "",
        "registration_no": "",
        "logo_path": "",
        "footer_disclaimer": "Not valid for court and N.I.C.",
    },
    "password_hash": "",
    "print_settings": {
        "paper_size": "A4",
        "bw_mode": True,
        "margin_mm": 10,
    },
    "auto_backup": {
        "enabled": False,
        "folder": "",
        "interval_minutes": 60,
        "last_backup": "",
    },
}

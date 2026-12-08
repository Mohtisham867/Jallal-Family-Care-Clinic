# Eva — Prescription System

**Professional desktop software for clinics**  
Write prescriptions on a *real scanned paper template*, manage a pharmacy catalog, save disease presets, search history, and print — with a polished Navy & Gold / Aurora UI.

Built with **Python · PySide6 · SQLAlchemy · SQLite**.

---

## Why this project stands out

| Concern | How Eva handles it |
|--------|---------------------|
| Real clinic paper | Upload a scan of the clinic’s prescription form → visual field editor → live overlay of patient / drug text onto the exact regions |
| Daily speed | Disease presets auto-fill multi-drug regimens when diagnosis is typed; drug lines auto-complete from the pharmacy catalog |
| Crash recovery | Unsaved prescriptions are draft-saved; recovered on next launch |
| Searchable history | Structured DB records + PNG images; back-fills older files from the folder so nothing “vanishes” |
| Multi-year reliability | SQLite WAL, online backup API, short-lived sessions where it matters, auto-backup timer |
| Security | Optional startup password (salted PBKDF2, with transparent upgrade from older hashes) |
| Appearance | Two finished theme presets + full color / font control |

No online license lock. The software runs offline after install.

---

## Quick start

```bash
# 1. Clone
git clone <your-repo-url> eva-prescription
cd eva-prescription

# 2. Virtual environment (recommended)
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. Dependencies
pip install -r requirements.txt

# 4. Run
python -m eva
```

**Requirements:** Python 3.10+, PySide6 ≥ 6.5, SQLAlchemy ≥ 2.0.

Data (database, settings, templates, prescriptions) is stored under the OS AppData location — not inside the install folder — so reinstalls do not wipe clinic data.

---

## Project structure

```
eva/
├── __init__.py              # package version
├── __main__.py              # python -m eva
├── main.py                  # entry: exception hook → password gate → MainWindow
├── core/
│   ├── config.py            # paths, drug types, theme presets, default settings
│   ├── database.py          # SQLAlchemy models, engine, WAL PRAGMAs, session_scope
│   ├── settings.py          # JSON settings with deep-merge on load
│   ├── styles.py            # global QSS generator + vector nav icons
│   └── utils.py             # logging, password hash, backup, filename helpers
└── ui/
    ├── main_window.py       # chrome, sidebar, stacked pages, auto-backup timer
    ├── prescription_page.py # patient form, drug lines, render/print/history
    ├── pharmacy_page.py     # drug catalog list + add/edit
    ├── disease_presets_page.py
    ├── settings_page.py     # template, theme, security, backup, print
    ├── template_editor.py   # drag rectangles → assign fields (auto/manual font)
    ├── password_dialog.py   # startup lock
    └── widgets.py           # NoScrollFilter, custom drug-type combo
requirements.txt
.gitignore
README.md
```

Clean separation: **core** has no Qt widgets; **ui** imports core. Suitable for further growth (tests, packaging with PyInstaller, etc.).

---

## Core workflows

### 1. Template once, prescribe forever
1. **Settings → Upload Prescription Image** (scan of the clinic pad).
2. **Edit Template Fields** — draw rectangles, assign `patient_name`, `diagnosis`, `drug_1` … `drug_15`, vitals, etc. Each field can use auto font size (fit box height) or a fixed size.
3. On the Prescription page, fill patient + drugs → **Preview / Save / Print**. Text is painted onto the template at the saved coordinates.

### 2. Pharmacy + disease presets
- Maintain a catalog (type, dosage, times as `1×3`, meal, duration, N, notes).
- For a disease, save a list of drugs; typing that diagnosis on a new prescription loads the regimen in one step.

### 3. History
- Every save writes a PNG **and** a `PrescriptionRecord` (patient, diagnosis, date, vitals, structured drugs JSON).
- History search filters by name / diagnosis / date.
- Files dropped into the prescriptions folder (or from older versions) are indexed on open.

### 4. Resilience
- **Draft** written while working; recovered after unexpected shutdown.
- **Manual & automatic DB backup** (SQLite online backup API — safe while the app is open).
- Global exception hook logs to `error_log.txt` and shows a non-fatal dialog.
- Wheel events do not change spin/combo values unless the control is focused (prevents accidental edits while scrolling).

---

## Architecture notes (for reviewers)

**Synchronous cohesion**
- One coherent unit: template geometry + drug catalog + presets + overlay renderer + history index.
- Long-lived page sessions (Pharmacy / Presets) commit after every read so the SQLite WAL can be checkpointed; Prescription uses short-lived sessions only.
- UI never talks to SQL without going through the models layer.

**Diachronic / scale**
- Single-clinic SQLite is the right choice; WAL + cache PRAGMAs keep multi-year uptime healthy.
- History queries are capped (500) and filtered in SQL; PNGs live on disk so the DB stays lean.
- Schema drift is handled with additive `ALTER TABLE` on startup (`times_left` / `times_right` / `time_of_day`).
- Password hashes upgrade in place from legacy SHA-256 to PBKDF2 on successful unlock.
- Settings deep-merge means new defaults appear without wiping user theme/print choices.

**Removed intentionally**
- Online Cloudflare license / hardware lock — the original single-file build required an external `license_client.py`. This repository runs without any activation step.

---

## Optional packaging

```bash
pip install pyinstaller
pyinstaller --noconfirm --windowed --name Eva -m eva
```

(Adjust data-file collection if you ship default templates.)

---

## Author

**Reza Mahyar**  
Designed for real outpatient clinics that still print on branded paper pads and need speed without sacrificing a professional look.

---

## License

Use and modify freely for clinical and evaluation purposes.  
If you redistribute commercially, keep attribution in the About / header contact line.

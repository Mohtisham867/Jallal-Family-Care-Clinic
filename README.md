# Jallal Family Care Clinic

Offline Windows desktop clinic management and prescription software, based on EVA by Reza Mahyar.

## Run from source

Requires Python 3.10+ and the packages in requirements.txt.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m eva
```

Create a login password on first launch (minimum 12 characters for new passwords). Register patients, create consultations, preview A4/A5 slips, print or export PDF, and reprint visit history. Doctor and clinic details are configurable in Settings. Medicine entry is manual.

## Backup and privacy

Manual encrypted backups use AES-256-GCM. Automatic backups use the current login password in memory, keep seven recent encrypted snapshots and do not erase the previous backup before a successful new backup. Retain the password used when each backup was created; changing your login does not change old backup passwords. Existing legacy plain backups are not removed automatically.

The live SQLite database, crash-recovery draft, PDF exports and migration/restore safety snapshots are not encrypted by the application. Use a dedicated Windows account, restrict access to AppData and backup destinations, and enable full-disk encryption. Do not upload real patient records, settings, logs or backups to GitHub. Do not use real patient records until deployment privacy and recovery checks are complete.

## QA

```powershell
.\.venv\Scripts\python.exe tests\test_clinic_system.py
```

The test suite uses temporary APPDATA and fictional data. Physical printer, Windows display scaling, and fresh-machine installer testing require a Windows environment.

## Attribution

Originally derived from Eva Prescription System by Reza Mahyar. Preserve attribution when redistributing; see original license notice below.

## License

Use and modify freely for clinical and evaluation purposes.  
If you redistribute commercially, keep attribution in the About / header contact line.

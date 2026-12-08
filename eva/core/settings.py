"""
Persistent application settings (JSON on disk).

Deep-merge on load so new keys introduced in later versions appear with
sensible defaults without wiping user customisation.
"""

from __future__ import annotations

import copy
import json
from typing import Any

from eva.core.config import DEFAULT_SETTINGS, SETTINGS_PATH, THEME_CLINICAL_TEAL


class SettingsManager:
    def __init__(self) -> None:
        self.settings = copy.deepcopy(DEFAULT_SETTINGS)
        # Runtime only: never serialized to settings.json.
        self.session_password = ""
        self.load()

    def load(self) -> None:
        if SETTINGS_PATH.exists():
            try:
                with open(SETTINGS_PATH, encoding="utf-8") as f:
                    loaded = json.load(f)
                self._deep_merge(self.settings, loaded)
            except Exception as exc:
                raise RuntimeError("Cannot read clinic settings; refusing to reset authentication.") from exc
        # Ensure clinic software uses the clean white + teal clinical theme
        if self.settings.get("theme_preset") != "clinical_teal":
            self.settings["theme_preset"] = "clinical_teal"
            self.settings["theme"] = copy.deepcopy(THEME_CLINICAL_TEAL)

        # Backfill clinic defaults if an older settings.json had empty or old-casing values
        clinic = self.settings.setdefault("clinic", {})
        default_clinic = DEFAULT_SETTINGS["clinic"]
        changed = False
        if not clinic.get("name") or clinic.get("name") == "Jallal Family care clinic":
            clinic["name"] = default_clinic["name"]
            changed = True
        if not clinic.get("address"):
            clinic["address"] = default_clinic["address"]
            changed = True
        if not clinic.get("phone"):
            clinic["phone"] = default_clinic["phone"]
            changed = True
        if changed or not SETTINGS_PATH.exists():
            self.save()

    def _deep_merge(self, base: dict, override: dict) -> None:
        for k, v in override.items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                self._deep_merge(base[k], v)
            else:
                base[k] = v

    def save(self) -> None:
        tmp = SETTINGS_PATH.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.settings, f, indent=2, ensure_ascii=False)
        tmp.replace(SETTINGS_PATH)

    def get(self, key: str, default: Any = None) -> Any:
        return self.settings.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.settings[key] = value
        self.save()

    def get_clinic_info(self) -> dict:
        clinic = copy.deepcopy(DEFAULT_SETTINGS["clinic"])
        saved = self.settings.get("clinic", {})
        if isinstance(saved, dict):
            clinic.update(saved)
        return clinic

    def reset_to_default(self) -> None:
        pwd_hash = self.settings.get("password_hash", "")
        self.settings = copy.deepcopy(DEFAULT_SETTINGS)
        self.settings["password_hash"] = pwd_hash
        self.save()

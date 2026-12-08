"""
Application entry point for Jallal Family care clinic.

Startup sequence:
1. Initialize QApplication with clinic organization/application metadata.
2. Install global exception hook and NoScrollFilter.
3. Load settings and apply clean clinical teal/white stylesheet.
4. Optional local password login gate (when configured).
5. Launch MainWindow and recover unsaved consultation draft if present.
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from eva.core.config import APP_NAME
from eva.core.branding import clinic_icon
from eva.core.settings import SettingsManager
from eva.core.styles import generate_stylesheet
from eva.core.utils import global_exception_hook
from eva.ui.main_window import MainWindow
from eva.ui.password_dialog import run_app_password_gate
from eva.ui.widgets import NoScrollFilter


def main() -> None:
    app = QApplication(sys.argv)
    sys.excepthook = global_exception_hook
    app.setOrganizationName("JallalFamilyCareClinic")
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")

    no_scroll_filter = NoScrollFilter(app)
    app.installEventFilter(no_scroll_filter)

    settings = SettingsManager()
    app.setWindowIcon(clinic_icon(settings.get_clinic_info().get("logo_path", "")))
    app.setStyleSheet(generate_stylesheet(settings))

    if not run_app_password_gate(settings):
        sys.exit(0)

    window = MainWindow(settings)
    window.show()
    if hasattr(window, "prescription_page"):
        window.prescription_page.load_draft_if_exists()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

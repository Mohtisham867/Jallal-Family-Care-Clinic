"""
Small shared UI helpers used across pages.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QSpinBox

from eva.core.config import DRUG_TYPE_OPTIONS


def enable_custom_drug_type(combo: QComboBox) -> None:
    """
    When the user picks «Custom», the field becomes free-text so they can
    type a one-off type without permanently polluting the option list.
    """
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.NoInsert)

    def _handle_custom(text: str) -> None:
        if text == "Custom":
            combo.blockSignals(True)
            combo.setCurrentText("")
            combo.blockSignals(False)
            combo.setFocus()
            if combo.lineEdit():
                combo.lineEdit().selectAll()

    combo.currentTextChanged.connect(_handle_custom)


def _mouse_pos(event):
    """Qt6-safe mouse position (avoids QMouseEvent.pos deprecation)."""
    if hasattr(event, "position"):
        try:
            return event.position().toPoint()
        except Exception:
            pass
    return event.pos()


class NoScrollFilter(QObject):
    """
    Prevent accidental value changes on spin boxes / combos when the user
    is only scrolling the page (widget does not have focus).
    """

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel and isinstance(
            obj, (QSpinBox, QDoubleSpinBox, QComboBox)
        ):
            if not obj.hasFocus():
                event.ignore()
                return True
        return super().eventFilter(obj, event)

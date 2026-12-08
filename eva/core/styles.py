"""
Global stylesheet generation and crisp vector navigation icons.

Clean white background, subtle teal accents, minimal borders,
and fast-data-entry ergonomics for medical clinics.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QCompleter

from eva.core.config import ASSETS_DIR, CLINIC_MARK, DEFAULT_SETTINGS, THEME_CLINICAL_TEAL
from eva.core.settings import SettingsManager


def make_nav_icon(kind: str, color: str = "#475569", size: int = 20) -> QIcon:
    """Draw a crisp monochrome vector icon for sidebar items."""
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    pen = QPen(c, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    s = float(size)

    if kind == "dashboard":
        gap = s * 0.12
        box = s * 0.28
        x0, y0 = s * 0.16, s * 0.16
        p.drawRoundedRect(QRectF(x0, y0, box, box), 2, 2)
        p.drawRoundedRect(QRectF(x0 + box + gap, y0, box, box), 2, 2)
        p.drawRoundedRect(QRectF(x0, y0 + box + gap, box, box), 2, 2)
        p.drawRoundedRect(QRectF(x0 + box + gap, y0 + box + gap, box, box), 2, 2)
    elif kind == "sidebar":
        p.drawRoundedRect(QRectF(s * .14, s * .2, s * .72, s * .60), 2, 2)
        p.drawLine(QPointF(s * .40, s * .21), QPointF(s * .40, s * .79))
    elif kind == "consultation":
        p.drawRoundedRect(QRectF(s * 0.20, s * 0.14, s * 0.60, s * 0.72), 2.5, 2.5)
        cx, cy = s * 0.50, s * 0.50
        arm = s * 0.15
        p.drawLine(QPointF(cx - arm, cy), QPointF(cx + arm, cy))
        p.drawLine(QPointF(cx, cy - arm), QPointF(cx, cy + arm))
    elif kind == "records":
        p.drawRoundedRect(QRectF(s * 0.16, s * 0.20, s * 0.68, s * 0.62), 2.5, 2.5)
        p.drawEllipse(QRectF(s * 0.26, s * 0.34, s * 0.18, s * 0.18))
        p.drawLine(QPointF(s * 0.52, s * 0.38), QPointF(s * 0.74, s * 0.38))
        p.drawLine(QPointF(s * 0.52, s * 0.52), QPointF(s * 0.74, s * 0.52))
        p.drawLine(QPointF(s * 0.26, s * 0.66), QPointF(s * 0.74, s * 0.66))
    elif kind == "backup":
        path = QPainterPath()
        path.moveTo(s * 0.50, s * 0.14)
        path.lineTo(s * 0.80, s * 0.26)
        path.lineTo(s * 0.80, s * 0.52)
        path.cubicTo(s * 0.80, s * 0.72, s * 0.64, s * 0.82, s * 0.50, s * 0.88)
        path.cubicTo(s * 0.36, s * 0.82, s * 0.20, s * 0.72, s * 0.20, s * 0.52)
        path.lineTo(s * 0.20, s * 0.26)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(s * 0.38, s * 0.52), QPointF(s * 0.47, s * 0.61))
        p.drawLine(QPointF(s * 0.47, s * 0.61), QPointF(s * 0.64, s * 0.42))
    elif kind == "logout":
        p.drawLine(QPointF(s * 0.52, s * 0.20), QPointF(s * 0.24, s * 0.20))
        p.drawLine(QPointF(s * 0.24, s * 0.20), QPointF(s * 0.24, s * 0.80))
        p.drawLine(QPointF(s * 0.24, s * 0.80), QPointF(s * 0.52, s * 0.80))
        p.drawLine(QPointF(s * 0.42, s * 0.50), QPointF(s * 0.82, s * 0.50))
        p.drawLine(QPointF(s * 0.68, s * 0.36), QPointF(s * 0.82, s * 0.50))
        p.drawLine(QPointF(s * 0.68, s * 0.64), QPointF(s * 0.82, s * 0.50))
    elif kind == "gear":
        p.setBrush(QBrush(c))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(s * 0.29, s * 0.29, s * 0.42, s * 0.42))
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.drawEllipse(QRectF(s * 0.39, s * 0.39, s * 0.22, s * 0.22))
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.setBrush(QBrush(c))
        for i in range(8):
            p.save()
            p.translate(s * 0.5, s * 0.5)
            p.rotate(i * 45)
            p.drawRoundedRect(QRectF(-s * 0.055, -s * 0.41, s * 0.11, s * 0.15), 1.5, 1.5)
            p.restore()
    else:
        p.drawEllipse(QRectF(s * 0.2, s * 0.2, s * 0.6, s * 0.6))

    p.end()
    return QIcon(pm)


def clinic_mark_pixmap(logo_path: str, size: int, pixel_ratio: float) -> QPixmap:
    """Use the configured mark when it loads, with the bundled clinic mark as default."""
    pixmap = QPixmap(logo_path) if logo_path else QPixmap()
    if pixmap.isNull():
        pixmap = QPixmap(str(CLINIC_MARK))
    width = round(size * pixel_ratio)
    pixmap = pixmap.scaled(width, width, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    pixmap.setDevicePixelRatio(pixel_ratio)
    return pixmap


def generate_stylesheet(settings: SettingsManager | None = None) -> str:
    theme = (
        settings.get("theme", THEME_CLINICAL_TEAL)
        if settings is not None
        else THEME_CLINICAL_TEAL
    )
    font = (
        settings.get("font", DEFAULT_SETTINGS["font"])
        if settings is not None
        else DEFAULT_SETTINGS["font"]
    )
    font_family = font.get("family", "Segoe UI")
    font_size = int(font.get("size", 13))

    bg = theme.get("bg_color", "#f8fafc")
    panel = theme.get("panel_color", "#ffffff")
    accent = theme.get("accent_color", "#0f766e")
    accent_hover = theme.get("accent_hover", "#0f766e")
    accent_soft = theme.get("accent_soft", "#f0fdfa")
    text = theme.get("text_color", "#0f172a")
    muted = theme.get("menu_text_color", "#475569")
    border = theme.get("group_border_color", "#e2e8f0")
    field_bg = theme.get("field_bg_color", "#ffffff")
    field_border = theme.get("field_border_color", "#cbd5e1")
    scrollbar_track = theme.get("scrollbar_track", "#f1f5f9")
    scrollbar_handle = theme.get("scrollbar_handle", "#cbd5e1")
    danger = theme.get("danger_color", "#dc2626")
    chevron_down = (ASSETS_DIR / "chevron-down.png").as_posix()
    chevron_up = (ASSETS_DIR / "chevron-up.png").as_posix()
    check = (ASSETS_DIR / "check.png").as_posix()

    return f"""
    * {{ outline: none; }}

    QMainWindow, QWidget#RootCanvas {{
        background-color: {bg};
    }}
    QWidget {{
        background-color: transparent;
        color: {text};
        font-family: "{font_family}", "Segoe UI", "Arial", sans-serif;
        font-size: {font_size}px;
    }}
    QLabel {{
        color: {text};
        background: transparent;
    }}
    QLabel#PageTitle {{
        font-size: 22px;
        font-weight: 700;
        color: {text};
        letter-spacing: -0.2px;
    }}
    QLabel#SectionTitle {{
        font-size: 14px;
        font-weight: 700;
        color: {text};
    }}
    QLabel#MutedLabel {{
        color: {muted};
        font-size: 12px;
    }}
    QLabel#BadgeLabel {{
        background-color: {accent_soft};
        color: {accent_hover};
        border: 1px solid #99f6e4;
        border-radius: 6px;
        padding: 3px 10px;
        font-weight: 700;
        font-size: 12px;
    }}
    QLabel#ClinicTitle {{ font-size: 16px; font-weight: 700; }}
    QLabel#WorkspaceStatus {{ color: {accent_hover}; font-size: 12px; font-weight: 600; }}
    QLabel#FormLabel {{ color: {muted}; font-weight: 600; font-size: 12px; }}

    QFrame#CardPanel {{
        background-color: {panel};
        border: 1px solid {border};
        border-radius: 10px;
    }}
    QFrame#AppHeader {{
        background-color: {panel};
        border: none;
        border-bottom: 1px solid {border};
    }}
    QFrame#Sidebar {{
        background-color: {panel};
        border: none;
        border-right: 1px solid {border};
    }}

    QPushButton {{
        background-color: {panel};
        color: {text};
        border: 1px solid {field_border};
        border-radius: 8px;
        padding: 7px 14px;
        font-weight: 600;
        font-size: {font_size}px;
        min-height: 20px;
    }}
    QPushButton:hover {{
        background-color: {accent_soft};
        border-color: {accent};
        color: {accent_hover};
    }}
    QPushButton:pressed {{
        background-color: #ccfbf1;
    }}
    QPushButton:disabled {{
        color: #94a3b8;
        border-color: {border};
        background-color: #f8fafc;
    }}
    QPushButton#PrimaryButton {{
        background-color: {accent_hover};
        color: #ffffff;
        border: 1px solid {accent_hover};
        font-weight: 700;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: #115e59;
        border-color: #115e59;
        color: #ffffff;
    }}
    QPushButton#SecondaryAccentButton {{
        background-color: {accent_soft};
        color: {accent_hover};
        border: 1px solid #5eead4;
        font-weight: 700;
    }}
    QPushButton#SecondaryAccentButton:hover {{
        background-color: #ccfbf1;
        border-color: {accent};
    }}
    QPushButton#DangerButton {{
        background-color: {danger};
        color: #ffffff;
        border: 1px solid {danger};
        font-weight: 700;
    }}
    QPushButton#DangerButton:hover {{
        background-color: #b91c1c;
        border-color: #b91c1c;
        color: #ffffff;
    }}
    QPushButton#DangerOutlineButton {{
        background-color: #ffffff;
        color: {danger};
        border: 1px solid #fca5a5;
        font-weight: 600;
    }}
    QPushButton#DangerOutlineButton:hover {{
        background-color: #fef2f2;
        border-color: {danger};
    }}

    QPushButton#NavButton, QPushButton#LogoutButton {{
        background: transparent;
        color: {muted};
        border: 1px solid transparent;
        border-radius: 8px;
        text-align: left;
        padding: 5px 10px;
        font-weight: 600;
        font-size: 13px;
    }}
    QPushButton#NavButton:hover {{
        background: {accent_soft};
        color: {accent_hover};
    }}
    QPushButton#NavButton:checked {{
        background: #e0f2ef;
        color: {accent_hover};
        font-weight: 700;
    }}
    QPushButton#NavButton[compact="true"], QPushButton#LogoutButton[compact="true"] {{
        text-align: center;
        padding: 5px 0;
    }}
    QPushButton#LogoutButton:hover {{ background: #fef2f2; color: {danger}; }}
    QPushButton#SidebarToggle {{ padding: 4px; border-color: transparent; }}
    QPushButton#SidebarToggle:hover {{ border-color: {border}; }}
    QPushButton:focus, QToolButton:focus {{ border: 1px solid {accent}; }}
    QPushButton#NavButton:focus, QPushButton#LogoutButton:focus, QPushButton#SidebarToggle:focus {{
        border-color: {accent_hover};
    }}
    QPushButton#PrimaryButton:focus {{ border-color: #0f172a; }}
    QPushButton#PrimaryButton:disabled, QPushButton#SecondaryAccentButton:disabled {{
        color: #64748b;
        background-color: #f1f5f9;
        border-color: {border};
    }}

    QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit {{
        background-color: {field_bg};
        border: 1px solid {field_border};
        border-radius: 7px;
        padding: 5px 8px;
        font-family: "{font_family}", "Segoe UI", sans-serif;
        font-size: {font_size}px;
        color: {text};
        selection-background-color: {accent};
        selection-color: #ffffff;
    }}
    QLineEdit:read-only {{
        background-color: #f8fafc;
        color: {muted};
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus,
    QDoubleSpinBox:focus, QComboBox:focus, QDateEdit:focus {{
        border: 1.5px solid {accent};
        background-color: #ffffff;
    }}
    QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {{
        padding-right: 21px;
    }}
    QComboBox::drop-down, QDateEdit::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: center right;
        width: 21px;
        border: none;
        background: transparent;
    }}
    QComboBox::down-arrow, QDateEdit::down-arrow {{
        image: url("{chevron_down}"); width: 14px; height: 14px;
    }}
    QSpinBox::up-button, QDoubleSpinBox::up-button {{
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: 20px;
        border: none;
    }}
    QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-origin: padding;
        subcontrol-position: bottom right;
        width: 20px;
        border: none;
    }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
        image: url("{chevron_up}"); width: 12px; height: 12px;
    }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
        image: url("{chevron_down}"); width: 12px; height: 12px;
    }}
    QComboBox QAbstractItemView, QListView, QTreeView {{
        background-color: {panel};
        border: 1px solid {border};
        border-radius: 8px;
        padding: 4px;
        selection-background-color: {accent};
        selection-color: #ffffff;
        color: {text};
        outline: none;
    }}
    QComboBox QAbstractItemView::item, QListView::item, QTreeView::item {{
        min-height: 26px;
        padding: 4px 10px;
        border-radius: 5px;
    }}
    QComboBox QAbstractItemView::item:hover {{
        background-color: {accent_soft};
        color: {accent_hover};
    }}

    QTableWidget {{
        background-color: {panel};
        alternate-background-color: #f8fafc;
        border: 1px solid {border};
        border-radius: 8px;
        gridline-color: {border};
        selection-background-color: #ccfbf1;
        selection-color: {text};
        font-size: {font_size}px;
        outline: none;
    }}
    QTableWidget::item {{
        padding: 6px 8px;
        border: none;
    }}
    QHeaderView::section {{
        background-color: #f8fafc;
        color: {muted};
        padding: 8px 10px;
        border: none;
        border-bottom: 1.5px solid {border};
        font-weight: 700;
        font-size: 12px;
    }}

    QGroupBox {{
        background-color: {panel};
        border: 1px solid {border};
        border-radius: 10px;
        margin-top: 12px;
        padding: 14px 12px 12px 12px;
        font-weight: 700;
        color: {text};
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 8px;
        color: {accent_hover};
        background: {panel};
    }}

    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: {scrollbar_track};
        width: 9px;
        margin: 2px;
        border-radius: 4px;
    }}
    QScrollBar::handle:vertical {{
        background: {scrollbar_handle};
        min-height: 28px;
        border-radius: 4px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {accent}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}

    QDialog {{
        background-color: {bg};
    }}
    QMessageBox {{
        background-color: {panel};
    }}
    QCheckBox {{
        spacing: 8px;
        color: {text};
    }}
    QCheckBox::indicator {{
        width: 17px;
        height: 17px;
        border: 1.5px solid {field_border};
        border-radius: 4px;
        background: #ffffff;
    }}
    QCheckBox::indicator:checked {{
        background: {accent};
        border-color: {accent};
        image: url("{check}");
    }}
    """


def style_completer_popup(completer: QCompleter, settings: SettingsManager = None) -> None:
    if completer is None:
        return
    try:
        popup = completer.popup()
        if popup is not None:
            popup.setStyleSheet(
                "QListView { background: #ffffff; color: #0f172a; border: 1px solid #cbd5e1;"
                " border-radius: 8px; padding: 4px; }"
                "QListView::item { min-height: 26px; padding: 4px 10px; border-radius: 5px; }"
                "QListView::item:hover { background: #f0fdfa; color: #0f766e; }"
                "QListView::item:selected { background: #0d9488; color: #ffffff; }"
            )
    except Exception:
        pass

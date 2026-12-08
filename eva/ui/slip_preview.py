"""
Interactive Print Preview dialog for Prescription Slips.

Supports A4/A5 switching, Black & White toggle, multi-page navigation,
zoom controls, direct printing, and PDF export.
"""

from __future__ import annotations

from typing import List

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
)

from eva.core.settings import SettingsManager
from eva.core.slip_renderer import (
    SlipData,
    SlipPaginator,
    export_slip_via_dialog,
    print_slip_via_dialog,
)


class SlipPreviewDialog(QDialog):
    def __init__(self, data: SlipData, settings: SettingsManager, parent=None) -> None:
        super().__init__(parent)
        self.data = data
        self.settings = settings
        self.setWindowTitle("Prescription Slip — Print Preview")
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(int(screen.width() * 0.78), int(screen.height() * 0.88))

        ps = settings.get("print_settings", {})
        self.paper_size = ps.get("paper_size", "A4")
        if self.paper_size not in ("A4", "A5"):
            self.paper_size = "A4"
        self.bw_mode = bool(ps.get("bw_mode", True))
        self.margin_mm = float(ps.get("margin_mm", 10))

        self.page_pixmaps: List[QPixmap] = []
        self.current_page = 0
        self.zoom_scale = 0.75

        self._setup_ui()
        self._rebuild_pages()
        QTimer.singleShot(60, self._fit_to_window)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        # Toolbar
        bar = QHBoxLayout()
        bar.setSpacing(8)

        bar.addWidget(QLabel("Paper:"))
        self.paper_combo = QComboBox()
        self.paper_combo.addItems(["A4", "A5"])
        self.paper_combo.setCurrentText(self.paper_size)
        self.paper_combo.currentTextChanged.connect(self._on_paper_changed)
        bar.addWidget(self.paper_combo)

        self.bw_check = QCheckBox("Black && White")
        self.bw_check.setChecked(self.bw_mode)
        self.bw_check.toggled.connect(self._on_bw_toggled)
        bar.addWidget(self.bw_check)

        bar.addSpacing(12)
        self.prev_btn = QPushButton("◀ Prev")
        self.prev_btn.clicked.connect(self._prev_page)
        self.page_label = QLabel("Page 1 of 1")
        self.page_label.setObjectName("MutedLabel")
        self.next_btn = QPushButton("Next ▶")
        self.next_btn.clicked.connect(self._next_page)
        bar.addWidget(self.prev_btn)
        bar.addWidget(self.page_label)
        bar.addWidget(self.next_btn)

        bar.addStretch()

        zoom_out_btn = QPushButton("−")
        zoom_out_btn.setFixedWidth(36)
        zoom_out_btn.clicked.connect(self._zoom_out)
        zoom_in_btn = QPushButton("+")
        zoom_in_btn.setFixedWidth(36)
        zoom_in_btn.clicked.connect(self._zoom_in)
        fit_btn = QPushButton("Fit Page")
        fit_btn.clicked.connect(self._fit_to_window)
        bar.addWidget(zoom_out_btn)
        bar.addWidget(zoom_in_btn)
        bar.addWidget(fit_btn)

        layout.addLayout(bar)

        # Paper viewport
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setAlignment(Qt.AlignCenter)
        self.scroll.setStyleSheet(
            "QScrollArea { background: #e2e8f0; border: 1px solid #cbd5e1; border-radius: 8px; }"
        )
        self.img_label = QLabel()
        self.img_label.setAlignment(Qt.AlignCenter)
        self.img_label.setStyleSheet("background: transparent; padding: 14px;")
        self.scroll.setWidget(self.img_label)
        layout.addWidget(self.scroll, 1)

        # Bottom action buttons
        footer = QHBoxLayout()
        footer.setSpacing(10)

        pdf_btn = QPushButton("Export PDF")
        pdf_btn.setObjectName("SecondaryAccentButton")
        pdf_btn.setMinimumHeight(38)
        pdf_btn.clicked.connect(self._export_pdf)

        print_btn = QPushButton("Print Slip")
        print_btn.setObjectName("PrimaryButton")
        print_btn.setMinimumHeight(38)
        print_btn.clicked.connect(self._print)

        close_btn = QPushButton("Close")
        close_btn.setMinimumHeight(38)
        close_btn.clicked.connect(self.accept)

        footer.addStretch()
        footer.addWidget(pdf_btn)
        footer.addWidget(print_btn)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

    def _on_paper_changed(self, text: str) -> None:
        self.paper_size = text
        self._rebuild_pages()
        self._fit_to_window()

    def _on_bw_toggled(self, checked: bool) -> None:
        self.bw_mode = checked
        self._rebuild_pages()

    def _rebuild_pages(self) -> None:
        paginator = SlipPaginator(
            self.data,
            paper_size=self.paper_size,
            bw_mode=self.bw_mode,
            margin_mm=self.margin_mm,
        )
        self.page_pixmaps = paginator.render_preview_pixmaps()
        if self.current_page >= len(self.page_pixmaps):
            self.current_page = max(0, len(self.page_pixmaps) - 1)
        self._update_page_view()

    def _update_page_view(self) -> None:
        total = len(self.page_pixmaps)
        self.page_label.setText(f"Page {self.current_page + 1} of {total}")
        self.prev_btn.setEnabled(self.current_page > 0)
        self.next_btn.setEnabled(self.current_page + 1 < total)
        if not self.page_pixmaps:
            self.img_label.clear()
            return
        pix = self.page_pixmaps[self.current_page]
        w = max(80, int(pix.width() * self.zoom_scale))
        h = max(80, int(pix.height() * self.zoom_scale))
        scaled = pix.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.img_label.setPixmap(scaled)
        self.img_label.adjustSize()

    def _fit_to_window(self) -> None:
        if not self.page_pixmaps:
            return
        pix = self.page_pixmaps[self.current_page]
        vw = max(120, self.scroll.viewport().width() - 48)
        vh = max(120, self.scroll.viewport().height() - 48)
        self.zoom_scale = min(vw / max(1, pix.width()), vh / max(1, pix.height()))
        self._update_page_view()

    def _zoom_in(self) -> None:
        self.zoom_scale = min(2.5, self.zoom_scale * 1.15)
        self._update_page_view()

    def _zoom_out(self) -> None:
        self.zoom_scale = max(0.2, self.zoom_scale / 1.15)
        self._update_page_view()

    def _prev_page(self) -> None:
        if self.current_page > 0:
            self.current_page -= 1
            self._update_page_view()

    def _next_page(self) -> None:
        if self.current_page + 1 < len(self.page_pixmaps):
            self.current_page += 1
            self._update_page_view()

    def _print(self) -> None:
        print_slip_via_dialog(
            self,
            self.data,
            self.settings,
            paper_size=self.paper_size,
            bw_mode=self.bw_mode,
        )

    def _export_pdf(self) -> None:
        export_slip_via_dialog(
            self,
            self.data,
            self.settings,
            paper_size=self.paper_size,
            bw_mode=self.bw_mode,
        )

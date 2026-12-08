"""
Visual template editor: draw rectangles on a real prescription paper scan
and assign data fields (patient name, drugs, vitals, …) to each region.
"""

from __future__ import annotations

from typing import List, Tuple

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QGraphicsRectItem, QGraphicsScene, QGraphicsView, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
    QSpinBox, QVBoxLayout,
)

from eva.core.settings import SettingsManager
from eva.ui.widgets import _mouse_pos

HANDLE_SIZE = 6

class ResizableFieldItem(QGraphicsRectItem):
    """Rectangle item with a corner handle for resize, plus drag-to-move."""
    def __init__(self, rect: QRectF, field_name: str = ""):
        super().__init__(rect)
        self.field_name = field_name
        self.setPen(QPen(QColor("#ffd700"), 3))
        self.setBrush(QBrush(QColor(255, 215, 0, 60)))
        self.setFlag(QGraphicsRectItem.ItemIsMovable, True)
        self.setFlag(QGraphicsRectItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsRectItem.ItemSendsGeometryChanges, True)
        self.setAcceptHoverEvents(True)
        self._resizing = False

    def _handle_rect(self) -> QRectF:
        r = self.rect()
        return QRectF(r.right() - HANDLE_SIZE, r.bottom() - HANDLE_SIZE, HANDLE_SIZE, HANDLE_SIZE)

    def paint(self, painter, option, widget=None):
        super().paint(painter, option, widget)
        painter.setBrush(QBrush(QColor("#ffd700")))
        painter.setPen(QPen(QColor("#000000"), 1))
        painter.drawRect(self._handle_rect())

    def hoverMoveEvent(self, event):
        if self._handle_rect().contains(_mouse_pos(event)):
            self.setCursor(Qt.SizeFDiagCursor)
        else:
            self.setCursor(Qt.SizeAllCursor)
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event):
        if self._handle_rect().contains(_mouse_pos(event)):
            self._resizing = True
            self.setFlag(QGraphicsRectItem.ItemIsMovable, False)
        else:
            self._resizing = False
            self.setFlag(QGraphicsRectItem.ItemIsMovable, True)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._resizing:
            r = self.rect()
            mp = _mouse_pos(event)
            new_w = max(8, mp.x())
            new_h = max(6, mp.y())
            self.setRect(r.x(), r.y(), new_w, new_h)
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._resizing = False
        self.setFlag(QGraphicsRectItem.ItemIsMovable, True)
        super().mouseReleaseEvent(event)

class FieldSelectionDialog(QDialog):
    def __init__(self, parent=None, initial_font_mode="auto", initial_font_size=12):
        super().__init__(parent)
        self.setWindowTitle("Select Field")
        self.setMinimumWidth(420)
        self.setModal(True)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        label = QLabel("Choose the data field for this rectangle:")
        layout.addWidget(label)

        self.combo = QComboBox()
        self.combo.addItems([
            "patient_name", "age", "gender", "date", "diagnosis",
            "bp", "heart_rate", "temperature", "spo2",
            "drug_1", "drug_2", "drug_3", "drug_4", "drug_5",
            "drug_6", "drug_7", "drug_8", "drug_9", "drug_10",
            "drug_11", "drug_12", "drug_13", "drug_14", "drug_15",
            "custom"
        ])
        self.combo.setMinimumHeight(40)
        layout.addWidget(self.combo)

        self.custom_edit = QLineEdit()
        self.custom_edit.setPlaceholderText("Custom field name")
        self.custom_edit.setVisible(False)
        self.custom_edit.setMinimumHeight(38)
        layout.addWidget(self.custom_edit)

        self.combo.currentTextChanged.connect(self.on_combo_changed)

        font_label = QLabel("Font size for this field:")
        layout.addWidget(font_label)

        font_mode_layout = QHBoxLayout()
        self.auto_radio = QCheckBox("Auto (fit box height)")
        self.auto_radio.setChecked(initial_font_mode == "auto")
        self.auto_radio.stateChanged.connect(self.on_font_mode_changed)
        font_mode_layout.addWidget(self.auto_radio)
        layout.addLayout(font_mode_layout)

        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(6, 60)
        self.font_size_spin.setValue(initial_font_size)
        self.font_size_spin.setMinimumHeight(38)
        self.font_size_spin.setEnabled(initial_font_mode != "auto")
        layout.addWidget(self.font_size_spin)

        btn = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btn.accepted.connect(self.accept)
        btn.rejected.connect(self.reject)
        layout.addWidget(btn)

    def on_combo_changed(self, text):
        self.custom_edit.setVisible(text == "custom")

    def on_font_mode_changed(self, state):
        self.font_size_spin.setEnabled(not self.auto_radio.isChecked())

    def get_field_name(self):
        if self.combo.currentText() == "custom":
            return self.custom_edit.text().strip()
        return self.combo.currentText()

    def get_font_mode(self):
        return "auto" if self.auto_radio.isChecked() else "manual"

    def get_font_size(self):
        return self.font_size_spin.value()
class TemplateEditor(QDialog):
    def edit_selected_field(self):
        selected = [item for item in self.scene.selectedItems() if isinstance(item, ResizableFieldItem)]
        if not selected:
            QMessageBox.information(self, "No Selection", "Select a field rectangle first.")
            return
        item = selected[0]
        current_name = ""
        for r, name in self.fields:
            if r is item:
                current_name = name
                break
        dlg = FieldSelectionDialog(self,
                                   initial_font_mode=getattr(item, "font_mode", "auto"),
                                   initial_font_size=getattr(item, "font_size", 12))
        # Set current values
        idx = dlg.combo.findText(current_name)
        if idx >= 0:
            dlg.combo.setCurrentIndex(idx)
        else:
            dlg.combo.setCurrentText("custom")
            dlg.custom_edit.setText(current_name)
            dlg.custom_edit.setVisible(True)
        if dlg.exec() == QDialog.Accepted:
            new_name = dlg.get_field_name()
            if new_name:
                item.font_mode = dlg.get_font_mode()
                item.font_size = dlg.get_font_size()
                item.setToolTip(f"{new_name} ({item.font_mode})")
                for i, (r, _) in enumerate(self.fields):
                    if r is item:
                        self.fields[i] = (item, new_name)
                        break
                self.unsaved_changes = True
                self.status_label.setText(f"✓ Field updated to '{new_name}'")

    def field_test(self):
        if not self.fields:
            QMessageBox.information(self, "No Fields", "Add some fields first.")
            return
        # Simple dialog to enter sample text
        text, ok = QInputDialog.getMultiLineText(self, "Field Test",
                                                 "Enter sample text for selected fields\n(one line per field in order):")
        if not ok or not text.strip():
            return
        lines = text.strip().splitlines()
        # Temporary render onto a copy of the pixmap
        test_pix = self.pixmap.copy()
        painter = QPainter(test_pix)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.black)
        for i, (rect_item, name) in enumerate(self.fields):
            rf = rect_item.rect()
            font_mode = getattr(rect_item, "font_mode", "auto")
            if font_mode == "auto":
                size = max(6, int(rf.height() * 0.5))
            else:
                size = getattr(rect_item, "font_size", 12)
            painter.setFont(QFont("Arial", size))
            sample = lines[i] if i < len(lines) else f"[{name}]"
            painter.drawText(QRectF(rf.x(), rf.y(), rf.width(), rf.height()),
                             Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, sample)
        painter.end()

        # Show result
        dlg = QDialog(self)
        dlg.setWindowTitle("Field Test Preview")
        screen = QApplication.primaryScreen().availableGeometry()
        dlg.resize(int(screen.width() * 0.7), int(screen.height() * 0.8))
        layout = QVBoxLayout(dlg)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        label = QLabel()
        label.setPixmap(test_pix.scaled(dlg.width() - 40, dlg.height() - 80,
                                        Qt.KeepAspectRatio, Qt.SmoothTransformation))
        label.setAlignment(Qt.AlignCenter)
        scroll.setWidget(label)
        layout.addWidget(scroll)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(dlg.accept)
        layout.addWidget(close_btn)
        dlg.exec()
    def __init__(self, parent, pixmap: QPixmap, settings: SettingsManager):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Template Editor – Drag & Assign Fields")
        # Size to ~90% of the screen so the full image is usable
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(int(screen.width() * 0.9), int(screen.height() * 0.9))
        self.pixmap = pixmap
        self.fields: List[Tuple[QGraphicsRectItem, str]] = []
        self.unsaved_changes = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10,10,10,10)

        # Hint
        hint = QLabel("Draw rectangles on the image, then assign a field to each. Use Save All before closing.")
        hint.setStyleSheet("font-size: 13px;")
        layout.addWidget(hint)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet("font-size: 13px; font-weight: 700;")
        layout.addWidget(self.status_label)

        self.scene = QGraphicsScene(self)
        self.view = QGraphicsView(self.scene)
        self.view.setRenderHint(QPainter.Antialiasing)
        self.view.setDragMode(QGraphicsView.RubberBandDrag)
        self.view.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.view.setResizeAnchor(QGraphicsView.AnchorUnderMouse)
        layout.addWidget(self.view, 1)

        toolbar = QHBoxLayout()
        add_btn = QPushButton("➕ Add New Field")
        add_btn.setMinimumHeight(45)
        add_btn.clicked.connect(self.add_field)
        edit_btn = QPushButton("✏️ Edit Selected")
        edit_btn.setMinimumHeight(45)
        edit_btn.clicked.connect(self.edit_selected_field)
        del_btn = QPushButton("🗑 Delete Selected")
        del_btn.setMinimumHeight(45)
        del_btn.clicked.connect(self.delete_selected)
        test_btn = QPushButton("🧪 Field Test")
        test_btn.setMinimumHeight(45)
        test_btn.clicked.connect(self.field_test)
        save_all_btn = QPushButton("💾 Save All Fields")
        save_all_btn.setMinimumHeight(45)
        save_all_btn.setObjectName("PrimaryButton")
        save_all_btn.clicked.connect(self.save_fields)
        reset_zoom_btn = QPushButton("Reset Zoom")
        reset_zoom_btn.setMinimumHeight(45)
        reset_zoom_btn.clicked.connect(lambda: self.view.resetTransform())

        toolbar.addWidget(add_btn)
        toolbar.addWidget(edit_btn)
        toolbar.addWidget(del_btn)
        toolbar.addWidget(test_btn)
        toolbar.addWidget(save_all_btn)
        toolbar.addWidget(reset_zoom_btn)
        layout.addLayout(toolbar)

        self.pixmap_item = self.scene.addPixmap(pixmap)
        self.scene.setSceneRect(self.pixmap_item.boundingRect())

        # Load previously saved fields
        existing = settings.get("field_rects", [])
        for item in existing:
            if isinstance(item, dict) and "rect" in item:
                rect = item["rect"]
                field = item["field"]
                font_mode = item.get("font_mode", "auto")
                font_size = item.get("font_size", 12)
                self.add_existing_field(QRectF(*rect), field, font_mode, font_size)
        self.view.wheelEvent = self.wheel_event
        self.adding_field = False
        self.drag_start = None
        self.temp_rect_item = None
        self.view.mousePressEvent = self.view_mouse_press_event
        self.view.mouseMoveEvent = self.view_mouse_move_event
        self.view.mouseReleaseEvent = self.view_mouse_release_event
    def wheel_event(self, event):
        factor = 1.15 if event.angleDelta().y() > 0 else 1/1.15
        self.view.scale(factor, factor)
        event.accept()

    def view_mouse_press_event(self, event):
        if self.adding_field and event.button() == Qt.LeftButton:
            self.drag_start = self.view.mapToScene(_mouse_pos(event))
            self.temp_rect_item = QGraphicsRectItem(QRectF(self.drag_start, self.drag_start))
            self.temp_rect_item.setPen(QPen(QColor("#ffd700"), 2, Qt.DashLine))
            self.scene.addItem(self.temp_rect_item)
        else:
            QGraphicsView.mousePressEvent(self.view, event)

    def view_mouse_move_event(self, event):
        if self.adding_field and self.drag_start is not None and self.temp_rect_item is not None:
            current = self.view.mapToScene(_mouse_pos(event))
            rect = QRectF(self.drag_start, current).normalized()
            self.temp_rect_item.setRect(rect)
        else:
            QGraphicsView.mouseMoveEvent(self.view, event)

    def view_mouse_release_event(self, event):
        if self.adding_field and self.drag_start is not None:
            current = self.view.mapToScene(_mouse_pos(event))
            rect = QRectF(self.drag_start, current).normalized()
            if self.temp_rect_item is not None:
                self.scene.removeItem(self.temp_rect_item)
                self.temp_rect_item = None
            self.drag_start = None
            self.adding_field = False
            if rect.width() < 5 or rect.height() < 5:
                rect = QRectF(rect.x(), rect.y(), max(rect.width(), 40), max(rect.height(), 20))
            self.finish_add_field(rect)
        else:
            QGraphicsView.mouseReleaseEvent(self.view, event)

    def add_field(self):
        self.adding_field = True
        self.status_label.setText("Drag on the image to draw the field rectangle...")

    def finish_add_field(self, rect: QRectF):
        item = ResizableFieldItem(rect)
        item.setFlag(QGraphicsRectItem.ItemIsFocusable, True)
        self.scene.addItem(item)

        dlg = FieldSelectionDialog(self)
        if dlg.exec() == QDialog.Accepted:
            name = dlg.get_field_name()
            if name:
                item.font_mode = dlg.get_font_mode()
                item.font_size = dlg.get_font_size()
                self.fields.append((item, name))
                item.setToolTip(f"{name} ({item.font_mode})")
                self.unsaved_changes = True
                self.status_label.setText(f"✓ '{name}' added — {len(self.fields)} field(s) total, not yet saved.")
        else:
            self.scene.removeItem(item)

    def add_existing_field(self, rectf: QRectF, field_name: str, font_mode="auto", font_size=12):
        rect = ResizableFieldItem(rectf, field_name)
        rect.font_mode = font_mode
        rect.font_size = font_size
        rect.setToolTip(f"{field_name} ({font_mode})")
        self.scene.addItem(rect)
        self.fields.append((rect, field_name))
    def delete_selected(self):
        for item in self.scene.selectedItems():
            if isinstance(item, QGraphicsRectItem):
                for i, (r, _) in enumerate(self.fields):
                    if r == item:
                        self.fields.pop(i)
                        self.unsaved_changes = True
                        break
                self.scene.removeItem(item)

    def save_fields(self):
        rects_data = []
        for rect, name in self.fields:
            rf = rect.rect()
            rects_data.append({
                "field": name,
                "rect": [rf.x(), rf.y(), rf.width(), rf.height()],
                "font_mode": getattr(rect, "font_mode", "auto"),
                "font_size": getattr(rect, "font_size", 12)
            })
        self.settings.set("field_rects", rects_data)
        self.status_label.setText(f"✓ Saved {len(rects_data)} field(s) successfully.")
        self.unsaved_changes = False 

    def closeEvent(self, event):
        if self.unsaved_changes:
            reply = QMessageBox.question(self, "Unsaved Changes",
                                         "You have unsaved field placements. Save before closing?",
                                         QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if reply == QMessageBox.Save:
                self.save_fields()
                event.accept()
            elif reply == QMessageBox.Discard:
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()

# ----------------------------------------------------------------------
# Pharmacy Page

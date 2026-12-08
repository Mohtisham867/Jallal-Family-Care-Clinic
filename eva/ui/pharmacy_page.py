"""
Pharmacy catalog: searchable drug list and add/edit form.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
    QAbstractItemView, QTableWidget, QTableWidgetItem, QTabWidget,
    QTextEdit, QVBoxLayout, QWidget,
)

from eva.core.config import DRUG_TYPE_OPTIONS
from eva.core.database import Drug, SessionLocal
from eva.core.settings import SettingsManager
from eva.core.utils import log_error
from eva.ui.widgets import enable_custom_drug_type

class PharmacyPage(QWidget):
    def __init__(self, settings: SettingsManager):
        super().__init__()
        self.settings = settings
        self.current_drug_id = None
        self.current_original_name = ""
        self.session = SessionLocal()
        self.setup_ui()
        self.load_drugs()
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Return:
            current = self._resolve_focus_target(QApplication.focusWidget())
            ordered = [
                self.name_edit, self.drug_type_combo, self.dosage_edit,
                self.times_left_spin, self.times_right_spin, self.time_combo,
                self.meal_combo, self.N_spin, self.duration_spin, self.details_edit
            ]
            if current in ordered:
                idx = ordered.index(current)
                if idx + 1 < len(ordered):
                    ordered[idx + 1].setFocus()
                    return True
        return super().eventFilter(obj, event)

    def _resolve_focus_target(self, widget):
        if widget is None:
            return None
        parent = widget.parentWidget()
        if isinstance(widget, QLineEdit) and isinstance(parent, QComboBox):
            return parent
        return widget
    def setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 16, 20, 16)
        main_layout.setSpacing(12)

        ph_title = QLabel("Pharmacy")
        ph_title.setObjectName("PageTitle")
        main_layout.addWidget(ph_title)

        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)

        # ------------------ Tab 1: Drug List (display only) ------------------
        list_widget = QWidget()
        list_layout = QVBoxLayout(list_widget)
        list_layout.setSpacing(12)

        toolbar = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("🔍 Search drugs...")
        self.search_edit.textChanged.connect(self.filter_drugs)
        toolbar.addWidget(self.search_edit)
        list_layout.addLayout(toolbar)

        self.drug_table = QTableWidget()
        self.drug_table.setColumnCount(9)
        self.drug_table.setHorizontalHeaderLabels([
            "Drug Name", "Type", "Dosage", "Times", "Time", "Meal", "N", "Duration", "Details"
        ])
        self.drug_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.drug_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.drug_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.drug_table.setAlternatingRowColors(True)
        self.drug_table.doubleClicked.connect(self.edit_selected_drug)
        self.drug_table.setMinimumHeight(220)
        list_layout.addWidget(self.drug_table, 1)

        list_btn_layout = QHBoxLayout()
        edit_selected_btn = QPushButton("✏️ Edit Selected")
        edit_selected_btn.setMinimumHeight(45)
        edit_selected_btn.clicked.connect(self.edit_selected_drug)
        list_btn_layout.addWidget(edit_selected_btn)
        list_btn_layout.addStretch()
        list_layout.addLayout(list_btn_layout)

        self.tabs.addTab(list_widget, "Drug List")

        # ------------------ Tab 2: Add / Edit Drug form ------------------
        add_widget = QWidget()
        add_layout = QVBoxLayout(add_widget)
        add_layout.setSpacing(8)

        self.mode_label = QLabel("Mode: Add New Drug")
        self.mode_label.setStyleSheet("font-weight: 700; font-size: 14px;")
        add_layout.addWidget(self.mode_label)

        form_group = QGroupBox("Drug Details")
        form_layout = QFormLayout()
        form_layout.setSpacing(6)

        self.name_edit = QLineEdit()
        self.name_edit.setMinimumHeight(32)
        self.name_edit.textChanged.connect(self.on_name_changed)
        self.drug_type_combo = QComboBox()
        self.drug_type_combo.addItems(DRUG_TYPE_OPTIONS)
        self.drug_type_combo.setMinimumHeight(32)
        enable_custom_drug_type(self.drug_type_combo)
        self.dosage_edit = QLineEdit()
        self.dosage_edit.setMinimumHeight(32)

        # Times as 1 × 3 (default), editable
        times_widget = QWidget()
        times_row = QHBoxLayout(times_widget)
        times_row.setContentsMargins(0, 0, 0, 0)
        times_row.setSpacing(4)
        self.times_left_spin = QSpinBox()
        self.times_left_spin.setRange(1, 20)
        self.times_left_spin.setValue(1)
        self.times_left_spin.setMinimumHeight(32)
        self.times_left_spin.setFixedWidth(70)
        self.times_right_spin = QSpinBox()
        self.times_right_spin.setRange(1, 20)
        self.times_right_spin.setValue(3)
        self.times_right_spin.setMinimumHeight(32)
        self.times_right_spin.setFixedWidth(70)
        times_row.addWidget(self.times_left_spin)
        times_row.addWidget(QLabel("×"))
        times_row.addWidget(self.times_right_spin)
        times_row.addStretch()

        self.time_combo = QComboBox()
        self.time_combo.addItems(["Morning", "Afternoon", "Evening", "As needed", "."])
        self.time_combo.setMinimumHeight(32)

        self.meal_combo = QComboBox()
        self.meal_combo.addItems(["before meal", "after meal", "with meal", "either"])
        self.meal_combo.setMinimumHeight(32)

        self.N_spin = QSpinBox()
        self.N_spin.setRange(1, 1000)
        self.N_spin.setValue(1)
        self.N_spin.setMinimumHeight(32)

        self.duration_spin = QSpinBox()
        self.duration_spin.setRange(1, 9999)
        self.duration_spin.setValue(7)
        self.duration_spin.setMinimumHeight(32)

        self.details_edit = QTextEdit()
        self.details_edit.setMaximumHeight(70)

        form_layout.addRow("Drug Name*:", self.name_edit)
        form_layout.addRow("Type:", self.drug_type_combo)
        form_layout.addRow("Dosage:", self.dosage_edit)
        form_layout.addRow("Times:", times_widget)
        form_layout.addRow("Time:", self.time_combo)
        form_layout.addRow("Meal:", self.meal_combo)
        form_layout.addRow("N:", self.N_spin)
        form_layout.addRow("Duration (days):", self.duration_spin)
        form_layout.addRow("Details:", self.details_edit)
        form_group.setLayout(form_layout)
        add_layout.addWidget(form_group)

        btn_layout = QHBoxLayout()
        self.save_btn = QPushButton("Add Drug")
        self.save_btn.setObjectName("PrimaryButton")
        self.save_btn.setMinimumHeight(42)
        self.save_btn.clicked.connect(self.save_drug)
        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setMinimumHeight(38)
        self.clear_btn.clicked.connect(self.clear_form)
        btn_layout.addWidget(self.save_btn)
        btn_layout.addWidget(self.clear_btn)
        btn_layout.addStretch()
        add_layout.addLayout(btn_layout)
        add_layout.addStretch()

        self.tabs.addTab(add_widget, "Add Drug")

        
    # ---------- Drug methods ----------
    def load_drugs(self):
        drugs = self.session.query(Drug).order_by(Drug.name).all()
        # Close the implicit read transaction immediately. self.session lives
        # for the lifetime of the page (i.e. the whole app run), and every
        # SELECT on a not-yet-committed SQLAlchemy session opens a transaction
        # that stays open until the next commit/rollback. Left open across a
        # long-running clinic session, that pins the SQLite WAL file and stops
        # it from being checkpointed, so it grows without bound over days/weeks
        # of uptime instead of staying flat. expire_on_commit=False means this
        # commit is free — it does not invalidate the objects loaded above.
        self.session.commit()
        self.drug_table.setRowCount(0)
        for i, drug in enumerate(drugs):
            self.drug_table.insertRow(i)
            tl = getattr(drug, "times_left", None) or drug.times_per_day or 1
            tr = getattr(drug, "times_right", None) or 3
            tod = getattr(drug, "time_of_day", None) or "Morning"
            self.drug_table.setItem(i, 0, QTableWidgetItem(drug.name))
            self.drug_table.setItem(i, 1, QTableWidgetItem(drug.drug_type or ""))
            self.drug_table.setItem(i, 2, QTableWidgetItem(drug.dosage or ""))
            self.drug_table.setItem(i, 3, QTableWidgetItem(f"{tl}×{tr}"))
            self.drug_table.setItem(i, 4, QTableWidgetItem(tod))
            self.drug_table.setItem(i, 5, QTableWidgetItem(drug.before_after_meal or ""))
            self.drug_table.setItem(i, 6, QTableWidgetItem(str(drug.N if drug.N else 1)))
            self.drug_table.setItem(i, 7, QTableWidgetItem(str(drug.duration_days if drug.duration_days else 7)))
            self.drug_table.setItem(i, 8, QTableWidgetItem(drug.details or ""))

    def filter_drugs(self):
        text = self.search_edit.text().strip().lower()
        for row in range(self.drug_table.rowCount()):
            name = self.drug_table.item(row, 0).text().lower()
            self.drug_table.setRowHidden(row, text not in name)

    def clear_form(self):
        self.current_drug_id = None
        self.current_original_name = ""
        self.name_edit.clear()
        self.drug_type_combo.setCurrentIndex(0)
        self.dosage_edit.clear()
        self.times_left_spin.setValue(1)
        self.times_right_spin.setValue(3)
        self.time_combo.setCurrentIndex(0)
        self.meal_combo.setCurrentIndex(2)
        self.N_spin.setValue(1)
        self.duration_spin.setValue(7)
        self.details_edit.clear()
        self.save_btn.setText("Add Drug")
        self.mode_label.setText("Mode: Add New Drug")
        self.mode_label.setStyleSheet("font-size: 14px; font-weight: 600;")

    def edit_selected_drug(self):
        row = self.drug_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "No Selection", "Select a drug from the list first.")
            return
        name_item = self.drug_table.item(row, 0)
        if not name_item:
            return
        name = name_item.text()
        drug = self.session.query(Drug).filter_by(name=name).first()
        self.session.commit()  # end the read transaction; see load_drugs() note
        if drug:
            self.current_drug_id = drug.id
            self.current_original_name = drug.name
            self.name_edit.setText(drug.name)
            idx = self.drug_type_combo.findText(drug.drug_type or "")
            if idx >= 0:
                self.drug_type_combo.setCurrentIndex(idx)
            elif drug.drug_type:
                self.drug_type_combo.setCurrentText(drug.drug_type)
            else:
                self.drug_type_combo.setCurrentIndex(0)
            self.dosage_edit.setText(drug.dosage or "")
            tl = getattr(drug, "times_left", None) or drug.times_per_day or 1
            tr = getattr(drug, "times_right", None) or 3
            self.times_left_spin.setValue(tl)
            self.times_right_spin.setValue(tr)
            tod = getattr(drug, "time_of_day", None) or "Morning"
            t_idx = self.time_combo.findText(tod)
            self.time_combo.setCurrentIndex(t_idx if t_idx >= 0 else 0)
            idx = self.meal_combo.findText(drug.before_after_meal or "")
            if idx >= 0:
                self.meal_combo.setCurrentIndex(idx)
            self.details_edit.setPlainText(drug.details or "")
            self.N_spin.setValue(drug.N if drug.N else 1)
            self.duration_spin.setValue(drug.duration_days if drug.duration_days else 7)
            self.save_btn.setText("Update Drug")
            self.mode_label.setText(f"Mode: Editing '{name}'")
            self.mode_label.setStyleSheet("font-size: 14px; font-weight: 600;")
            self.tabs.setCurrentIndex(1)

    def on_name_changed(self, text):
        if self.current_drug_id is not None and text.strip() != self.current_original_name:
            self.current_drug_id = None
            self.save_btn.setText("Add Drug")
            self.mode_label.setText("Mode: Add New Drug")
            self.mode_label.setStyleSheet("font-size: 14px; font-weight: 600;")

    def save_drug(self):
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Missing Name", "Drug name is required.")
            return
        try:
            if self.current_drug_id is None:
                if self.session.query(Drug).filter_by(name=name).first():
                    QMessageBox.warning(self, "Duplicate", "A drug with this name already exists.")
                    return
                drug = Drug(name=name)
                self.session.add(drug)
            else:
                drug = self.session.query(Drug).get(self.current_drug_id)
                if not drug:
                    QMessageBox.critical(self, "Error", "Drug not found.")
                    return
                existing = self.session.query(Drug).filter_by(name=name).first()
                if existing and existing.id != self.current_drug_id:
                    QMessageBox.warning(self, "Duplicate", "Another drug with this name already exists.")
                    return
                drug.name = name
            drug.drug_type = self.drug_type_combo.currentText()
            drug.dosage = self.dosage_edit.text()
            drug.times_left = self.times_left_spin.value()
            drug.times_right = self.times_right_spin.value()
            drug.times_per_day = self.times_left_spin.value()
            drug.time_of_day = self.time_combo.currentText()
            drug.before_after_meal = self.meal_combo.currentText()
            drug.details = self.details_edit.toPlainText()
            drug.N = self.N_spin.value()
            drug.duration_days = self.duration_spin.value()
            self.session.commit()
            QMessageBox.information(self, "Saved", f"Drug '{name}' saved successfully.")
            self.clear_form()
            self.search_edit.clear()
            self.load_drugs()
        except Exception as e:
            self.session.rollback()
            log_error("save_drug failed")
            QMessageBox.critical(self, "Error", str(e))
    
# ----------------------------------------------------------------------
# Disease Presets Page

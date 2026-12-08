"""
Vector Prescription Slip Renderer & Pagination Engine.

Produces an exact visual match to the clinic's Consultation & Prescription Slip
with crisp vector typography, pure black-and-white print support, A4 and A5
paper sizes, multi-page pagination without clipping or blank pages, high-DPI
preview pixmaps, direct printing, and vector PDF export.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Callable, List, Optional

from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
    QPen,
    QPixmap,
    QTextLayout,
)
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from eva.core.config import APP_NAME, CLINIC_MARK
from eva.core.database import PrescriptionRecord, format_age
from eva.core.settings import SettingsManager
from eva.core.utils import generate_slip_pdf_filename, log_error

# Virtual canvas dimensions at 150 DPI (logical layout space; scaled vectorially
# to native printer/PDF resolution at paint time so layout & pagination are
# 100% deterministic across Preview, Print, and PDF).
PAPER_CANVAS = {
    "A4": (1240.0, 1754.0, QPageSize.A4),  # 210 x 297 mm @ 150 DPI
    "A5": (874.0, 1240.0, QPageSize.A5),   # 148 x 210 mm @ 150 DPI
}


@dataclass
class MedicationLine:
    drug_type: str = ""
    name: str = ""
    dosage: str = ""
    frequency: str = ""
    duration: str = ""
    notes: str = ""

    def format_line(self) -> str:
        parts = []
        lead = " ".join(p for p in (self.drug_type.strip(), self.name.strip()) if p)
        if lead:
            parts.append(lead)
        if self.dosage.strip():
            parts.append(self.dosage.strip())
        if self.frequency.strip():
            parts.append(self.frequency.strip())
        if self.duration.strip():
            parts.append(f"({self.duration.strip()})")
        line = "  ".join(parts)
        if self.notes.strip():
            line = f"{line} — {self.notes.strip()}" if line else self.notes.strip()
        return line or "—"


@dataclass
class SlipData:
    clinic_name: str = APP_NAME
    clinic_tagline: str = "Primary Healthcare | Family Medicine | Medical Record"
    clinic_address: str = ""
    clinic_phone: str = ""
    doctor_name: str = ""
    doctor_qualifications: str = ""
    doctor_reg_no: str = ""
    logo_path: str = ""
    footer_disclaimer: str = "Not valid for court and N.I.C."

    patient_id: str = ""
    patient_name: str = ""
    age_display: str = ""
    gender: str = ""
    cnic: str = ""
    phone: str = ""
    address: str = ""
    blood_group: str = ""
    visit_date: str = ""

    bp: str = ""
    temp: str = ""
    weight: str = ""
    bsr: str = ""
    pulse: str = ""

    clinical_assessment: str = ""
    diagnosis: str = ""
    medications: List[MedicationLine] = field(default_factory=list)
    advice: str = ""
    lab_tests: str = ""

    @classmethod
    def from_record(cls, rec: PrescriptionRecord, settings: SettingsManager) -> "SlipData":
        clinic = settings.get_clinic_info()
        meds: List[MedicationLine] = []
        try:
            raw_meds = json.loads(rec.drugs_json or "[]")
            if isinstance(raw_meds, list):
                for item in raw_meds:
                    if isinstance(item, dict):
                        meds.append(
                            MedicationLine(
                                drug_type=str(item.get("type", "") or ""),
                                name=str(item.get("name", "") or ""),
                                dosage=str(item.get("dosage", "") or ""),
                                frequency=str(item.get("frequency") or item.get("times") or ""),
                                duration=str(item.get("duration", "") or ""),
                                notes=str(item.get("notes") or item.get("meal") or ""),
                            )
                        )
        except Exception:
            pass

        age_disp = format_age(rec.age, getattr(rec, "age_unit", "Years") or "Years")
        return cls(
            clinic_name=clinic.get("name") or APP_NAME,
            clinic_tagline=clinic.get("tagline") or "Primary Healthcare | Family Medicine | Medical Record",
            clinic_address=clinic.get("address", ""),
            clinic_phone=clinic.get("phone", ""),
            doctor_name=clinic.get("doctor_name", ""),
            doctor_qualifications=clinic.get("qualifications", ""),
            doctor_reg_no=clinic.get("registration_no", ""),
            logo_path=clinic.get("logo_path", ""),
            footer_disclaimer=clinic.get("footer_disclaimer") or "Not valid for court and N.I.C.",
            patient_id=getattr(rec, "patient_uid", "") or "",
            patient_name=rec.patient_name or "",
            age_display=age_disp,
            gender=rec.gender or "",
            cnic=getattr(rec, "cnic", "") or "",
            phone=getattr(rec, "phone", "") or "",
            address=getattr(rec, "address", "") or "",
            blood_group=getattr(rec, "blood_group", "") or "",
            visit_date=rec.date or "",
            bp=rec.vital_bp or "",
            temp=rec.vital_temp or "",
            weight=getattr(rec, "vital_weight", "") or "",
            bsr=getattr(rec, "vital_bsr", "") or "",
            pulse=rec.vital_hr or "",
            clinical_assessment=getattr(rec, "clinical_assessment", "") or "",
            diagnosis=rec.diagnosis or "",
            medications=meds,
            advice=getattr(rec, "advice", "") or "",
            lab_tests=getattr(rec, "lab_tests", "") or "",
        )


def _dash(val: str) -> str:
    v = (val or "").strip()
    return v if v else "—"


def _format_unit(val: str, suffix: str) -> str:
    v = (val or "").strip()
    if not v:
        return "—"
    if suffix.lower() in v.lower():
        return v
    return f"{v} {suffix}"


def _wrap_text(text: str, font: QFont, max_width: float) -> List[str]:
    """Wrap multi-line text strictly to max_width using QTextLayout."""
    raw = (text or "").strip()
    if not raw:
        return ["—"]
    lines_out: List[str] = []
    for paragraph in raw.splitlines():
        p = paragraph.strip()
        if not p:
            lines_out.append("")
            continue
        layout = QTextLayout(p, font)
        layout.beginLayout()
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(max(40.0, max_width))
            start = line.textStart()
            length = line.textLength()
            lines_out.append(p[start : start + length].rstrip())
        layout.endLayout()
    return lines_out or ["—"]


def _draw_rx_symbol(painter: QPainter, x: float, y: float, size: float) -> None:
    """Draw a crisp vector Rx symbol matching standard medical prescription typography."""
    painter.save()
    painter.setPen(QPen(Qt.black, 1.0))
    r_font = QFont("Segoe UI", 10, QFont.Bold)
    r_font.setPixelSize(max(14, int(size * 0.86)))
    painter.setFont(r_font)
    painter.drawText(
        QRectF(x, y, size * 1.2, size * 1.2),
        Qt.AlignLeft | Qt.AlignTop | Qt.TextDontClip,
        "R",
    )
    x_font = QFont("Segoe UI", 10, QFont.Bold)
    x_font.setPixelSize(max(10, int(size * 0.56)))
    painter.setFont(x_font)
    painter.drawText(
        QRectF(x + size * 0.42, y + size * 0.36, size * 0.8, size * 0.8),
        Qt.AlignLeft | Qt.AlignTop | Qt.TextDontClip,
        "x",
    )
    painter.restore()


class SlipPaginator:
    """
    Plans exact page-by-page draw commands for a SlipData instance so that
    Preview, Printer, and PDF export share identical layout and page breaks.
    """

    def __init__(
        self,
        data: SlipData,
        paper_size: str = "A4",
        bw_mode: bool = True,
        margin_mm: float = 10.0,
    ) -> None:
        self.data = data
        self.paper_size = paper_size if paper_size in PAPER_CANVAS else "A4"
        self.bw_mode = bw_mode
        self.page_w, self.page_h, self.qpage_size = PAPER_CANVAS[self.paper_size]
        # Scale typography & padding cleanly for A5 vs A4
        self.scale = 1.0 if self.paper_size == "A4" else 0.72
        # 150 DPI -> ~5.9055 px/mm; clamp printable margin inside virtual canvas
        px_per_mm = 150.0 / 25.4
        self.margin = max(24.0, min(margin_mm * px_per_mm * 0.75, self.page_w * 0.08))
        self.content_w = self.page_w - 2.0 * self.margin

        self._build_fonts()
        self.pages: List[List[Callable[[QPainter, int, int], None]]] = []
        self._paginate()

    def _px(self, a4_px: float) -> float:
        return a4_px * self.scale

    def _font(self, pixel_size: float, bold: bool = False) -> QFont:
        f = QFont("Segoe UI")
        f.setPixelSize(max(9, int(round(pixel_size))))
        f.setWeight(QFont.Bold if bold else QFont.Normal)
        return f

    def _build_fonts(self) -> None:
        self.f_clinic = self._font(self._px(42), bold=True)
        self.f_tagline = self._font(self._px(19), bold=False)
        self.f_slip_title = self._font(self._px(25), bold=True)
        self.f_box_bold = self._font(self._px(20), bold=True)
        self.f_box_reg = self._font(self._px(20), bold=False)
        self.f_sec_head = self._font(self._px(22), bold=True)
        self.f_body = self._font(self._px(20.5), bold=False)
        self.f_rx = self._font(self._px(21.5), bold=False)
        self.f_sig_bold = self._font(self._px(19.5), bold=True)
        self.f_sig_sub = self._font(self._px(18), bold=False)
        self.f_footer_bold = self._font(self._px(18.5), bold=True)
        self.f_footer_reg = self._font(self._px(17.5), bold=False)
        self.f_cont = self._font(self._px(17), bold=True)

        # Reference paint device at 150 DPI for exact metrics
        self._ref_img = QImage(16, 16, QImage.Format_ARGB32)
        self._ref_img.setDotsPerMeterX(int(150 / 0.0254))
        self._ref_img.setDotsPerMeterY(int(150 / 0.0254))

    def _fm(self, font: QFont) -> QFontMetricsF:
        return QFontMetricsF(font, self._ref_img)

    def _load_logo(self) -> Optional[QImage]:
        lp = (self.data.logo_path or "").strip()
        img = QImage(lp) if lp else QImage()
        if img.isNull():
            img = QImage(str(CLINIC_MARK))
        if img.isNull():
            return None
        if self.bw_mode:
            alpha = img.convertToFormat(QImage.Format_Alpha8)
            img = img.convertToFormat(QImage.Format_Grayscale8).convertToFormat(QImage.Format_ARGB32)
            img.setAlphaChannel(alpha)
        return img

    def _footer_height(self) -> float:
        fm_b = self._fm(self.f_footer_bold)
        fm_r = self._fm(self.f_footer_reg)
        return self._px(14) + fm_b.height() + self._px(4) + fm_r.height() + self._px(6)

    def _signature_height(self) -> float:
        fm_b = self._fm(self.f_sig_bold)
        fm_s = self._fm(self.f_sig_sub)
        lines = 2  # "Authorised Physician" + clinic name
        if (self.data.doctor_name or "").strip():
            lines += 1
        if (self.data.doctor_qualifications or "").strip():
            lines += 1
        if (self.data.doctor_reg_no or "").strip():
            lines += 1
        return self._px(28) + fm_b.height() + (lines - 1) * (fm_s.height() + self._px(2)) + self._px(12)

    def _draw_footer(self, painter: QPainter, page_idx: int, total_pages: int) -> None:
        footer_h = self._footer_height()
        y_top = self.page_h - self.margin - footer_h
        x0 = self.margin
        w = self.content_w

        painter.setPen(QPen(Qt.black, max(1.0, self._px(1.5))))
        painter.drawLine(QPointF(x0, y_top), QPointF(x0 + w, y_top))

        fm_b = self._fm(self.f_footer_bold)
        fm_r = self._fm(self.f_footer_reg)
        y = y_top + self._px(8)
        painter.setFont(self.f_footer_bold)
        painter.setPen(Qt.black)
        painter.drawText(
            QRectF(x0, y, w, fm_b.height() + 4),
            Qt.AlignHCenter | Qt.AlignTop,
            self.data.footer_disclaimer or "Not valid for court and N.I.C.",
        )
        y += fm_b.height() + self._px(3)

        parts = [self.data.clinic_name.strip() or APP_NAME]
        if (self.data.clinic_address or "").strip():
            parts.append(self.data.clinic_address.strip())
        if (self.data.clinic_phone or "").strip():
            parts.append(f"Ph: {self.data.clinic_phone.strip()}")
        footer_line = " | ".join(parts)

        painter.setFont(self.f_footer_reg)
        painter.drawText(
            QRectF(x0, y, w, fm_r.height() + 4),
            Qt.AlignHCenter | Qt.AlignTop,
            footer_line,
        )
        if total_pages > 1:
            painter.drawText(
                QRectF(x0, y, w, fm_r.height() + 4),
                Qt.AlignRight | Qt.AlignTop,
                f"Page {page_idx + 1} of {total_pages}",
            )

    def _measure_first_header(self) -> float:
        fm_c = self._fm(self.f_clinic)
        fm_t = self._fm(self.f_tagline)
        fm_s = self._fm(self.f_slip_title)
        return (
            fm_c.height()
            + self._px(4)
            + fm_t.height()
            + self._px(10)
            + self._px(12)
            + fm_s.height()
            + self._px(14)
        )

    def _make_first_header_cmd(self, y0: float) -> Callable[[QPainter, int, int], None]:
        logo_img = self._load_logo()

        def draw(painter: QPainter, _pi: int, _tp: int) -> None:
            x0 = self.margin
            w = self.content_w
            fm_c = self._fm(self.f_clinic)
            fm_t = self._fm(self.f_tagline)
            fm_s = self._fm(self.f_slip_title)

            y = y0
            if logo_img is not None:
                scale = min(self._px(90) / logo_img.width(), self._px(52) / logo_img.height())
                logo_w, logo_h = logo_img.width() * scale, logo_img.height() * scale
                painter.drawImage(
                    QRectF(x0, y + self._px(2), logo_w, logo_h),
                    logo_img,
                )

            painter.setPen(Qt.black)
            painter.setFont(self.f_clinic)
            painter.drawText(
                QRectF(x0, y, w, fm_c.height() + 6),
                Qt.AlignHCenter | Qt.AlignTop,
                (self.data.clinic_name or APP_NAME).upper(),
            )
            y += fm_c.height() + self._px(3)

            painter.setFont(self.f_tagline)
            painter.drawText(
                QRectF(x0, y, w, fm_t.height() + 4),
                Qt.AlignHCenter | Qt.AlignTop,
                self.data.clinic_tagline,
            )
            y += fm_t.height() + self._px(10)

            painter.setPen(QPen(Qt.black, max(1.2, self._px(2.0))))
            painter.drawLine(QPointF(x0, y), QPointF(x0 + w, y))
            y += self._px(10)

            painter.setFont(self.f_slip_title)
            painter.setPen(Qt.black)
            painter.drawText(
                QRectF(x0, y, w, fm_s.height() + 4),
                Qt.AlignHCenter | Qt.AlignTop,
                "DOCTOR’S CONSULTATION & PRESCRIPTION SLIP",
            )

        return draw

    def _measure_cont_header(self) -> float:
        fm = self._fm(self.f_cont)
        return fm.height() + self._px(16)

    def _make_cont_header_cmd(self, y0: float) -> Callable[[QPainter, int, int], None]:
        def draw(painter: QPainter, _pi: int, _tp: int) -> None:
            x0 = self.margin
            w = self.content_w
            fm = self._fm(self.f_cont)
            painter.setFont(self.f_cont)
            painter.setPen(Qt.black)
            pid = f" ({self.data.patient_id})" if self.data.patient_id else ""
            text = (
                f"{(self.data.clinic_name or APP_NAME).upper()}  —  "
                f"Patient: {(self.data.patient_name or '—').upper()}{pid}  (Continued)"
            )
            painter.drawText(
                QRectF(x0, y0, w, fm.height() + 4),
                Qt.AlignLeft | Qt.AlignTop,
                text,
            )
            y_line = y0 + fm.height() + self._px(6)
            painter.setPen(QPen(Qt.black, max(1.0, self._px(1.5))))
            painter.drawLine(QPointF(x0, y_line), QPointF(x0 + w, y_line))

        return draw

    def _draw_label_value_line(
        self,
        painter: QPainter,
        x: float,
        y: float,
        max_w: float,
        segments: List[tuple[str, str]],
    ) -> float:
        """Draw bold-label / regular-value pairs on a wrapped block; return height used."""
        fm_b = self._fm(self.f_box_bold)
        fm_r = self._fm(self.f_box_reg)
        line_h = max(fm_b.height(), fm_r.height()) + self._px(4)

        # Single-line fast check if all segments fit cleanly on one line
        total_w = 0.0
        for lbl, val in segments:
            total_w += fm_b.horizontalAdvance(lbl) + fm_r.horizontalAdvance(val)
        if total_w <= max_w:
            cx = x
            for lbl, val in segments:
                if lbl:
                    painter.setFont(self.f_box_bold)
                    painter.drawText(QRectF(cx, y, max_w - (cx - x), line_h), Qt.AlignLeft | Qt.AlignTop, lbl)
                    cx += fm_b.horizontalAdvance(lbl)
                if val:
                    painter.setFont(self.f_box_reg)
                    painter.drawText(QRectF(cx, y, max_w - (cx - x), line_h), Qt.AlignLeft | Qt.AlignTop, val)
                    cx += fm_r.horizontalAdvance(val)
            return line_h

        # Wrapped fallback for long addresses / names
        first_lbl, first_val = segments[0]
        full_rest = "".join(f"{l}{v}" for l, v in segments[1:])
        combined_text = f"{first_lbl}{first_val}{full_rest}"
        wrapped = _wrap_text(combined_text, self.f_box_reg, max_w)
        cy = y
        for idx, wline in enumerate(wrapped):
            if idx == 0 and first_lbl and wline.startswith(first_lbl):
                painter.setFont(self.f_box_bold)
                painter.drawText(QRectF(x, cy, max_w, line_h), Qt.AlignLeft | Qt.AlignTop, first_lbl)
                lw = fm_b.horizontalAdvance(first_lbl)
                painter.setFont(self.f_box_reg)
                painter.drawText(
                    QRectF(x + lw, cy, max(20.0, max_w - lw), line_h),
                    Qt.AlignLeft | Qt.AlignTop,
                    wline[len(first_lbl) :],
                )
            else:
                painter.setFont(self.f_box_reg)
                painter.drawText(QRectF(x, cy, max_w, line_h), Qt.AlignLeft | Qt.AlignTop, wline)
            cy += line_h
        return cy - y

    def _measure_label_value_height(
        self, max_w: float, segments: List[tuple[str, str]]
    ) -> float:
        fm_b = self._fm(self.f_box_bold)
        fm_r = self._fm(self.f_box_reg)
        line_h = max(fm_b.height(), fm_r.height()) + self._px(4)
        total_w = sum(
            fm_b.horizontalAdvance(lbl) + fm_r.horizontalAdvance(val)
            for lbl, val in segments
        )
        if total_w <= max_w:
            return line_h
        combined = "".join(f"{l}{v}" for l, v in segments)
        return len(_wrap_text(combined, self.f_box_reg, max_w)) * line_h

    def _prepare_patient_and_vitals(self):
        pad_x = self._px(14)
        pad_y = self._px(10)
        col_w = self.content_w / 2.0
        inner_w = col_w - 2.0 * pad_x

        pid_part = f"  ({self.data.patient_id})" if self.data.patient_id else ""
        pname = (self.data.patient_name or "").strip().upper() or "—"
        age_str = _dash(self.data.age_display)
        gender_str = _dash(self.data.gender)

        left_rows = [
            [("Patient: ", f"{pname}{pid_part}")],
            [("Age / Gender: ", f"{age_str} / {gender_str}")],
            [("Address: ", _dash(self.data.address))],
        ]
        right_rows = [
            [("CNIC: ", _dash(self.data.cnic))],
            [
                ("Phone: ", _dash(self.data.phone)),
                ("  |  ", ""),
                ("Blood: ", _dash(self.data.blood_group)),
            ],
            [("Visit Date: ", _dash(self.data.visit_date))],
        ]

        lh = sum(self._measure_label_value_height(inner_w, segs) for segs in left_rows)
        rh = sum(self._measure_label_value_height(inner_w, segs) for segs in right_rows)
        pbox_h = max(lh, rh) + 2.0 * pad_y

        # Vitals bar
        vitals_items = [
            ("BP: ", _dash(self.data.bp)),
            ("Temp: ", _format_unit(self.data.temp, "°F")),
            ("Weight: ", _format_unit(self.data.weight, "kg")),
            ("BSR: ", _dash(self.data.bsr)),
            ("Pulse: ", _dash(self.data.pulse)),
        ]
        fm_b = self._fm(self.f_box_bold)
        fm_r = self._fm(self.f_box_reg)
        sep = "   |   "
        v_line_h = max(fm_b.height(), fm_r.height()) + self._px(4)
        total_vw = sum(
            fm_b.horizontalAdvance(l) + fm_r.horizontalAdvance(v) for l, v in vitals_items
        ) + fm_r.horizontalAdvance(sep) * (len(vitals_items) - 1)
        vbox_pad_y = self._px(9)
        if total_vw <= self.content_w - 2 * pad_x:
            vbox_lines = [vitals_items]
        else:
            # Clean 2-row split on narrow A5 when values are long
            vbox_lines = [vitals_items[:3], vitals_items[3:]]
        vbox_h = len(vbox_lines) * v_line_h + 2.0 * vbox_pad_y

        return {
            "pbox_h": pbox_h,
            "vbox_h": vbox_h,
            "pad_x": pad_x,
            "pad_y": pad_y,
            "col_w": col_w,
            "inner_w": inner_w,
            "left_rows": left_rows,
            "right_rows": right_rows,
            "vbox_lines": vbox_lines,
            "vbox_pad_y": vbox_pad_y,
            "v_line_h": v_line_h,
            "sep": sep,
        }

    def _make_patient_vitals_cmd(
        self, y_start: float, info: dict
    ) -> Callable[[QPainter, int, int], None]:
        def draw(painter: QPainter, _pi: int, _tp: int) -> None:
            x0 = self.margin
            w = self.content_w
            pbox_h = info["pbox_h"]
            col_w = info["col_w"]
            pad_x = info["pad_x"]
            pad_y = info["pad_y"]
            inner_w = info["inner_w"]

            painter.setPen(QPen(Qt.black, max(1.0, self._px(1.5))))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(QRectF(x0, y_start, w, pbox_h))
            painter.drawLine(QPointF(x0 + col_w, y_start), QPointF(x0 + col_w, y_start + pbox_h))

            cy = y_start + pad_y
            for segs in info["left_rows"]:
                cy += self._draw_label_value_line(painter, x0 + pad_x, cy, inner_w, segs)

            cy = y_start + pad_y
            for segs in info["right_rows"]:
                cy += self._draw_label_value_line(painter, x0 + col_w + pad_x, cy, inner_w, segs)

            # Vitals box
            yv = y_start + pbox_h + self._px(12)
            vbox_h = info["vbox_h"]
            painter.setPen(QPen(Qt.black, max(1.0, self._px(1.5))))
            painter.drawRect(QRectF(x0, yv, w, vbox_h))

            fm_b = self._fm(self.f_box_bold)
            fm_r = self._fm(self.f_box_reg)
            cy = yv + info["vbox_pad_y"]
            for row_items in info["vbox_lines"]:
                row_w = sum(
                    fm_b.horizontalAdvance(l) + fm_r.horizontalAdvance(v)
                    for l, v in row_items
                ) + fm_r.horizontalAdvance(info["sep"]) * (len(row_items) - 1)
                cx = x0 + max(pad_x, (w - row_w) / 2.0)
                for idx, (lbl, val) in enumerate(row_items):
                    if idx > 0:
                        painter.setFont(self.f_box_reg)
                        painter.drawText(
                            QRectF(cx, cy, w, info["v_line_h"]),
                            Qt.AlignLeft | Qt.AlignTop,
                            info["sep"],
                        )
                        cx += fm_r.horizontalAdvance(info["sep"])
                    painter.setFont(self.f_box_bold)
                    painter.drawText(
                        QRectF(cx, cy, w, info["v_line_h"]),
                        Qt.AlignLeft | Qt.AlignTop,
                        lbl,
                    )
                    cx += fm_b.horizontalAdvance(lbl)
                    painter.setFont(self.f_box_reg)
                    painter.drawText(
                        QRectF(cx, cy, w, info["v_line_h"]),
                        Qt.AlignLeft | Qt.AlignTop,
                        val,
                    )
                    cx += fm_r.horizontalAdvance(val)
                cy += info["v_line_h"]

        return draw

    def _make_signature_cmd(self, y_bottom_anchor: float) -> Callable[[QPainter, int, int], None]:
        def draw(painter: QPainter, _pi: int, _tp: int) -> None:
            sig_w = self._px(280)
            x_right = self.margin + self.content_w
            x_sig = x_right - sig_w

            fm_b = self._fm(self.f_sig_bold)
            fm_s = self._fm(self.f_sig_sub)

            details = []
            if (self.data.doctor_name or "").strip():
                details.append(self.data.doctor_name.strip())
            if (self.data.doctor_qualifications or "").strip():
                details.append(self.data.doctor_qualifications.strip())
            if (self.data.doctor_reg_no or "").strip():
                details.append(f"Reg. No: {self.data.doctor_reg_no.strip()}")
            details.append(self.data.clinic_name.strip() or APP_NAME)

            block_h = fm_b.height() + len(details) * (fm_s.height() + self._px(2)) + self._px(10)
            y_line = y_bottom_anchor - block_h

            painter.setPen(QPen(Qt.black, max(1.0, self._px(1.5))))
            painter.drawLine(QPointF(x_sig, y_line), QPointF(x_right, y_line))

            cy = y_line + self._px(6)
            painter.setFont(self.f_sig_bold)
            painter.drawText(
                QRectF(x_sig, cy, sig_w, fm_b.height() + 4),
                Qt.AlignHCenter | Qt.AlignTop | Qt.TextDontClip,
                "Authorised Physician",
            )
            cy += fm_b.height() + self._px(2)

            painter.setFont(self.f_sig_sub)
            for line in details:
                painter.drawText(
                    QRectF(x_sig, cy, sig_w, fm_s.height() + 4),
                    Qt.AlignHCenter | Qt.AlignTop | Qt.TextDontClip,
                    line,
                )
                cy += fm_s.height() + self._px(2)

        return draw

    def _paginate(self) -> None:
        footer_h = self._footer_height()
        max_y = self.page_h - self.margin - footer_h - self._px(10)

        current_cmds: List[Callable[[QPainter, int, int], None]] = []
        y = self.margin

        def start_page(first: bool = False) -> None:
            nonlocal current_cmds, y
            if current_cmds:
                self.pages.append(current_cmds)
            current_cmds = []
            y = self.margin
            if first:
                current_cmds.append(self._make_first_header_cmd(y))
                y += self._measure_first_header()
            else:
                current_cmds.append(self._make_cont_header_cmd(y))
                y += self._measure_cont_header()

        start_page(first=True)

        # Patient box + Vitals bar
        pv_info = self._prepare_patient_and_vitals()
        pv_total_h = pv_info["pbox_h"] + self._px(12) + pv_info["vbox_h"] + self._px(16)
        current_cmds.append(self._make_patient_vitals_cmd(y, pv_info))
        y += pv_total_h

        fm_head = self._fm(self.f_sec_head)
        fm_body = self._fm(self.f_body)
        body_line_h = fm_body.height() + self._px(4)
        indent = self._px(20)

        def emit_text_section(heading: str, content: str) -> None:
            nonlocal y
            wrapped = _wrap_text(content, self.f_body, self.content_w - indent)
            head_h = fm_head.height() + self._px(5)
            # Keep heading + at least 1 line together
            if y + head_h + body_line_h > max_y:
                start_page(first=False)

            y_h = y
            def draw_head(painter: QPainter, _pi: int, _tp: int, yy=y_h, hd=heading) -> None:
                painter.setFont(self.f_sec_head)
                painter.setPen(Qt.black)
                painter.drawText(
                    QRectF(self.margin, yy, self.content_w, fm_head.height() + 4),
                    Qt.AlignLeft | Qt.AlignTop,
                    hd,
                )
            current_cmds.append(draw_head)
            y += head_h

            idx = 0
            while idx < len(wrapped):
                if y + body_line_h > max_y:
                    start_page(first=False)
                batch_y = y
                batch_lines: List[str] = []
                while idx < len(wrapped) and (y + body_line_h <= max_y):
                    batch_lines.append(wrapped[idx])
                    y += body_line_h
                    idx += 1

                def draw_lines(
                    painter: QPainter,
                    _pi: int,
                    _tp: int,
                    yy=batch_y,
                    lines=batch_lines,
                ) -> None:
                    painter.setFont(self.f_body)
                    painter.setPen(Qt.black)
                    cy = yy
                    for ln in lines:
                        if ln:
                            painter.drawText(
                                QRectF(
                                    self.margin + indent,
                                    cy,
                                    self.content_w - indent,
                                    body_line_h,
                                ),
                                Qt.AlignLeft | Qt.AlignTop,
                                ln,
                            )
                        cy += body_line_h

                current_cmds.append(draw_lines)
            y += self._px(12)

        # 1. Clinical Assessment & Presenting Symptoms
        emit_text_section(
            "Clinical Assessment & Presenting Symptoms:",
            self.data.clinical_assessment,
        )

        # 2. Clinical Diagnosis
        emit_text_section("Clinical Diagnosis:", self.data.diagnosis)

        # 3. Rx — Prescribed Medications & Dosages (bordered box, paginates cleanly)
        rx_heading = "Rx — Prescribed Medications & Dosages:"
        fm_rx = self._fm(self.f_rx)
        rx_line_h = fm_rx.height() + self._px(5)
        rx_box_pad_y = self._px(14)
        rx_gutter = self._px(78)
        rx_text_w = self.content_w - rx_gutter - self._px(16)

        med_lines_formatted: List[str] = []
        if self.data.medications:
            for med in self.data.medications:
                txt = med.format_line()
                med_lines_formatted.extend(_wrap_text(txt, self.f_rx, rx_text_w))
        else:
            med_lines_formatted = ["—"]

        head_h = fm_head.height() + self._px(6)
        min_box_h = rx_box_pad_y * 2 + rx_line_h
        if y + head_h + min_box_h > max_y:
            start_page(first=False)

        y_rx_head = y
        def draw_rx_heading(painter: QPainter, _pi: int, _tp: int, yy=y_rx_head) -> None:
            painter.setFont(self.f_sec_head)
            painter.setPen(Qt.black)
            painter.drawText(
                QRectF(self.margin, yy, self.content_w, fm_head.height() + 4),
                Qt.AlignLeft | Qt.AlignTop,
                rx_heading,
            )
        current_cmds.append(draw_rx_heading)
        y += head_h

        med_idx = 0
        first_rx_box = True
        while med_idx < len(med_lines_formatted):
            avail = max_y - y - rx_box_pad_y * 2
            max_lines_here = max(1, int(avail // rx_line_h))
            chunk = med_lines_formatted[med_idx : med_idx + max_lines_here]
            med_idx += len(chunk)

            # Give the Rx box comfortable visual breathing room when short
            content_h = len(chunk) * rx_line_h
            if first_rx_box and med_idx >= len(med_lines_formatted):
                content_h = max(content_h, self._px(110))
            box_h = content_h + rx_box_pad_y * 2
            # Clamp to max_y just in case
            if y + box_h > max_y:
                box_h = max(len(chunk) * rx_line_h + rx_box_pad_y * 2, max_y - y)

            box_y = y
            show_symbol = first_rx_box
            first_rx_box = False

            def draw_rx_box(
                painter: QPainter,
                _pi: int,
                _tp: int,
                yy=box_y,
                bh=box_h,
                lines=chunk,
                sym=show_symbol,
            ) -> None:
                painter.setPen(QPen(Qt.black, max(1.0, self._px(1.5))))
                painter.setBrush(Qt.NoBrush)
                painter.drawRect(QRectF(self.margin, yy, self.content_w, bh))

                if sym:
                    _draw_rx_symbol(
                        painter,
                        self.margin + self._px(18),
                        yy + rx_box_pad_y - self._px(4),
                        self._px(46),
                    )
                painter.setFont(self.f_rx)
                painter.setPen(Qt.black)
                cy = yy + rx_box_pad_y
                for ln in lines:
                    if ln:
                        painter.drawText(
                            QRectF(
                                self.margin + rx_gutter,
                                cy,
                                rx_text_w,
                                rx_line_h,
                            ),
                            Qt.AlignLeft | Qt.AlignTop,
                            ln,
                        )
                    cy += rx_line_h

            current_cmds.append(draw_rx_box)
            y += box_h
            if med_idx < len(med_lines_formatted):
                start_page(first=False)
            else:
                y += self._px(14)

        # 4. Doctor's Advice & Instructions
        emit_text_section("Doctor's Advice & Instructions:", self.data.advice)

        # 5. Recommended Laboratory Tests (only show section if entered, or show '—')
        emit_text_section("Recommended Laboratory Tests:", self.data.lab_tests)

        # 6. Signature block anchored cleanly above footer on final page
        sig_h = self._signature_height()
        if y + sig_h > max_y:
            start_page(first=False)
        sig_anchor = max_y - self._px(4)
        current_cmds.append(self._make_signature_cmd(sig_anchor))

        if current_cmds:
            self.pages.append(current_cmds)

    def page_count(self) -> int:
        return len(self.pages)

    def render_page_to_painter(self, painter: QPainter, page_idx: int) -> None:
        total = len(self.pages)
        for cmd in self.pages[page_idx]:
            cmd(painter, page_idx, total)
        self._draw_footer(painter, page_idx, total)

    def render_preview_pixmaps(self) -> List[QPixmap]:
        """Render crisp high-DPI QPixmaps for on-screen Print Preview."""
        pixmaps: List[QPixmap] = []
        w = int(round(self.page_w))
        h = int(round(self.page_h))
        for idx in range(len(self.pages)):
            img = QImage(w, h, QImage.Format_RGB32)
            img.setDotsPerMeterX(int(150 / 0.0254))
            img.setDotsPerMeterY(int(150 / 0.0254))
            img.fill(Qt.white)
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setRenderHint(QPainter.TextAntialiasing, True)
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            self.render_page_to_painter(p, idx)
            p.end()
            pixmaps.append(QPixmap.fromImage(img))
        return pixmaps


def _configure_paged_device(
    device, paper_size: str, bw_mode: bool = True
) -> None:
    _, _, qps = PAPER_CANVAS.get(paper_size, PAPER_CANVAS["A4"])
    layout = QPageLayout(
        QPageSize(qps),
        QPageLayout.Portrait,
        QMarginsF(0, 0, 0, 0),
        QPageLayout.Millimeter,
    )
    device.setPageLayout(layout)
    if isinstance(device, QPrinter):
        device.setFullPage(True)
        device.setColorMode(QPrinter.GrayScale if bw_mode else QPrinter.Color)


def paint_paginator_to_device(paginator: SlipPaginator, device) -> None:
    """Paint all pages of a SlipPaginator vectorially onto a QPrinter or QPdfWriter."""
    painter = QPainter()
    if not painter.begin(device):
        raise RuntimeError("Could not initialize print/PDF painter.")
    try:
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        for i in range(paginator.page_count()):
            if i > 0:
                device.newPage()
            if isinstance(device, QPrinter):
                rect = device.pageRect(QPrinter.DevicePixel)
                dw, dh = rect.width(), rect.height()
            else:
                dw = float(device.width())
                dh = float(device.height())
            sx = dw / paginator.page_w
            sy = dh / paginator.page_h
            scale = min(sx, sy)
            tx = (dw - paginator.page_w * scale) / 2.0
            ty = (dh - paginator.page_h * scale) / 2.0
            painter.save()
            painter.translate(tx, ty)
            painter.scale(scale, scale)
            painter.fillRect(
                QRectF(0, 0, paginator.page_w, paginator.page_h),
                QColor(Qt.white),
            )
            paginator.render_page_to_painter(painter, i)
            painter.restore()
    finally:
        painter.end()


def export_slip_to_pdf(
    data: SlipData,
    dest_path: str,
    paper_size: str = "A4",
    bw_mode: bool = True,
    margin_mm: float = 10.0,
) -> str:
    paginator = SlipPaginator(
        data, paper_size=paper_size, bw_mode=bw_mode, margin_mm=margin_mm
    )
    writer = QPdfWriter(dest_path)
    writer.setResolution(300)
    writer.setTitle(f"Prescription Slip - {data.patient_name} ({data.patient_id})")
    writer.setCreator(data.clinic_name or APP_NAME)
    _configure_paged_device(writer, paper_size, bw_mode=bw_mode)
    paint_paginator_to_device(paginator, writer)
    return dest_path


def print_slip_via_dialog(
    parent,
    data: SlipData,
    settings: SettingsManager,
    paper_size: Optional[str] = None,
    bw_mode: Optional[bool] = None,
) -> bool:
    ps = settings.get("print_settings", {})
    chosen_paper = paper_size or ps.get("paper_size", "A4")
    chosen_bw = ps.get("bw_mode", True) if bw_mode is None else bw_mode
    margin_mm = float(ps.get("margin_mm", 10))

    printer = QPrinter(QPrinter.HighResolution)
    _configure_paged_device(printer, chosen_paper, bw_mode=chosen_bw)

    dlg = QPrintDialog(printer, parent)
    dlg.setWindowTitle(f"Print Prescription Slip ({chosen_paper})")
    if dlg.exec() != QDialog.Accepted:
        return False

    # Respect user selection if they switched paper size or color in print dialog
    actual_page_id = printer.pageLayout().pageSize().id()
    actual_paper = "A5" if actual_page_id == QPageSize.A5 else "A4"
    actual_bw = chosen_bw or (printer.colorMode() == QPrinter.GrayScale)

    paginator = SlipPaginator(
        data, paper_size=actual_paper, bw_mode=actual_bw, margin_mm=margin_mm
    )
    try:
        paint_paginator_to_device(paginator, printer)
        return True
    except Exception as e:
        log_error("print_slip_via_dialog failed", e)
        QMessageBox.critical(parent, "Print Error", f"Failed to print prescription:\n{e}")
        return False


def export_slip_via_dialog(
    parent,
    data: SlipData,
    settings: SettingsManager,
    paper_size: Optional[str] = None,
    bw_mode: Optional[bool] = None,
) -> Optional[str]:
    ps = settings.get("print_settings", {})
    chosen_paper = paper_size or ps.get("paper_size", "A4")
    chosen_bw = ps.get("bw_mode", True) if bw_mode is None else bw_mode
    margin_mm = float(ps.get("margin_mm", 10))

    default_name = generate_slip_pdf_filename(
        data.patient_id, data.patient_name, data.visit_date
    )
    dest, _ = QFileDialog.getSaveFileName(
        parent,
        "Export Prescription Slip as PDF",
        default_name,
        "PDF Files (*.pdf)",
    )
    if not dest:
        return None
    if not dest.lower().endswith(".pdf"):
        dest += ".pdf"
    try:
        export_slip_to_pdf(
            data,
            dest,
            paper_size=chosen_paper,
            bw_mode=chosen_bw,
            margin_mm=margin_mm,
        )
        QMessageBox.information(
            parent, "PDF Exported", f"Prescription slip saved to:\n{dest}"
        )
        return dest
    except Exception as e:
        log_error("export_slip_via_dialog failed", e)
        QMessageBox.critical(parent, "PDF Export Error", f"Could not export PDF:\n{e}")
        return None

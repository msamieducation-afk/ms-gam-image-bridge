"""Metric summary card widget and status badge helpers."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout

from ms_gam_bridge.ui.theme import STATUS_COLORS


class StatCard(QFrame):
    """Dark-mode KPI stat card."""

    def __init__(self, title: str, value: str = "0", subtitle: str = "", accent: str = "#6366f1", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setMinimumHeight(96)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(4)

        self.title_lbl = QLabel(title)
        self.title_lbl.setStyleSheet("color: #94a3b8; font-size: 12px; font-weight: 600;")
        self.value_lbl = QLabel(value)
        self.value_lbl.setStyleSheet(f"color: {accent}; font-size: 26px; font-weight: 700;")
        self.sub_lbl = QLabel(subtitle)
        self.sub_lbl.setStyleSheet("color: #64748b; font-size: 11px;")
        self.sub_lbl.setWordWrap(True)

        layout.addWidget(self.title_lbl)
        layout.addWidget(self.value_lbl)
        layout.addWidget(self.sub_lbl)

    def set_value(self, value: str, subtitle: str | None = None) -> None:
        self.value_lbl.setText(value)
        if subtitle is not None:
            self.sub_lbl.setText(subtitle)


def make_status_badge(status: str) -> QLabel:
    fg, bg = STATUS_COLORS.get(status, ("#cbd5e1", "#1e293b"))
    label = QLabel(status.replace("_", " ").upper())
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setStyleSheet(
        f"color: {fg}; background-color: {bg}; border: 1px solid {fg}; "
        "border-radius: 6px; padding: 3px 8px; font-size: 10px; font-weight: 700;"
    )
    return label

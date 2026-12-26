"""Modern dark theme stylesheet and status color tokens."""

from __future__ import annotations

DARK_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #0d1117;
    color: #e6edf3;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QFrame#Sidebar {
    background-color: #111827;
    border-right: 1px solid #1f2937;
}

QLabel#AppTitle {
    color: #f8fafc;
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 0.4px;
}

QLabel#AppSubtitle {
    color: #94a3b8;
    font-size: 11px;
}

QPushButton#NavButton {
    text-align: left;
    padding: 10px 14px;
    border-radius: 8px;
    border: 1px solid transparent;
    background-color: transparent;
    color: #cbd5e1;
    font-weight: 500;
}

QPushButton#NavButton:hover {
    background-color: #1e293b;
    color: #ffffff;
}

QPushButton#NavButton[active="true"] {
    background-color: #1e293b;
    border: 1px solid #4f46e5;
    color: #ffffff;
    font-weight: 600;
}

QFrame#HeaderBar {
    background-color: #111827;
    border-bottom: 1px solid #1f2937;
}

QFrame#Card {
    background-color: #161b22;
    border: 1px solid #263042;
    border-radius: 12px;
}

QFrame#HighlightCard {
    background-color: #161f33;
    border: 1px solid #3b82f6;
    border-radius: 12px;
}

QFrame#WarningBanner {
    background-color: #271e10;
    border: 1px solid #b45309;
    border-radius: 10px;
}

QLabel#PageTitle {
    font-size: 21px;
    font-weight: 700;
    color: #f8fafc;
}

QLabel#SectionTitle {
    font-size: 15px;
    font-weight: 600;
    color: #f1f5f9;
}

QLabel#MutedText {
    color: #94a3b8;
    font-size: 12px;
}

QPushButton {
    background-color: #1f2937;
    color: #f8fafc;
    border: 1px solid #374151;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #2d3748;
    border-color: #4b5563;
}

QPushButton:disabled {
    background-color: #141923;
    color: #64748b;
    border-color: #1f2937;
}

QPushButton#PrimaryButton {
    background-color: #4f46e5;
    border-color: #6366f1;
    color: #ffffff;
    font-weight: 600;
}

QPushButton#PrimaryButton:hover {
    background-color: #4338ca;
}

QPushButton#ApproveButton {
    background-color: #059669;
    border-color: #10b981;
    color: #ffffff;
    font-weight: 700;
}

QPushButton#ApproveButton:hover {
    background-color: #047857;
}

QPushButton#RejectButton {
    background-color: #991b1b;
    border-color: #dc2626;
    color: #ffffff;
    font-weight: 600;
}

QPushButton#RejectButton:hover {
    background-color: #7f1d1d;
}

QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {
    background-color: #0b0f17;
    color: #f1f5f9;
    border: 1px solid #2d3748;
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: #4f46e5;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {
    border-color: #6366f1;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QTableWidget, QListWidget {
    background-color: #0f141d;
    alternate-background-color: #131924;
    border: 1px solid #263042;
    border-radius: 10px;
    gridline-color: #1e293b;
}

QHeaderView::section {
    background-color: #161b22;
    color: #94a3b8;
    padding: 8px;
    border: none;
    border-bottom: 1px solid #263042;
    font-weight: 600;
    font-size: 12px;
}

QTableWidget::item:selected {
    background-color: #1e293b;
    color: #ffffff;
}

QScrollArea {
    border: none;
    background-color: transparent;
}

QScrollBar:vertical {
    background: #0d1117;
    width: 10px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #334155;
    border-radius: 5px;
    min-height: 24px;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QCheckBox {
    spacing: 8px;
}

QTabWidget::pane {
    border: 1px solid #263042;
    border-radius: 10px;
    background-color: #161b22;
}

QTabBar::tab {
    background-color: #111827;
    color: #94a3b8;
    padding: 8px 16px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    margin-right: 4px;
}

QTabBar::tab:selected {
    background-color: #1e293b;
    color: #ffffff;
    border-bottom: 2px solid #6366f1;
}
"""

STATUS_COLORS: dict[str, tuple[str, str]] = {
    "awaiting_approval": ("#f59e0b", "#2a1f0b"),
    "approved": ("#38bdf8", "#0d2334"),
    "generating": ("#818cf8", "#1a1d3d"),
    "downloading": ("#22d3ee", "#0b2730"),
    "completed": ("#10b981", "#0b2920"),
    "failed": ("#ef4444", "#2e1215"),
    "cancelled": ("#94a3b8", "#1e293b"),
    "rejected": ("#f87171", "#2c1316"),
    "provider_unavailable": ("#fb923c", "#2d1a0d"),
    "manual_browser_action_required": ("#c084fc", "#261638"),
}

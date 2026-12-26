"""8. Generation History Page — Searchable history with Retry, Cancel, and Open actions."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ms_gam_bridge.core.database import VALID_STATUSES
from ms_gam_bridge.ui.bridge_worker import BridgeRuntimeThread
from ms_gam_bridge.ui.widgets.image_preview_dialog import ImagePreviewDialog
from ms_gam_bridge.ui.widgets.stat_card import make_status_badge


class HistoryPage(QWidget):
    def __init__(self, runtime: BridgeRuntimeThread, parent=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("Generation History")
        title.setObjectName("PageTitle")
        sub = QLabel("Persistent SQLite history of every request, approval decision, error, and saved file.")
        sub.setObjectName("MutedText")
        root.addWidget(title)
        root.addWidget(sub)

        filters = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search request ID, prompt, or destination...")
        self.search_edit.textChanged.connect(self.refresh)

        self.status_combo = QComboBox()
        self.status_combo.addItem("All Statuses", "")
        for s in sorted(VALID_STATUSES):
            self.status_combo.addItem(s.replace("_", " ").title(), s)
        self.status_combo.currentIndexChanged.connect(self.refresh)

        self.provider_combo = QComboBox()
        self.provider_combo.addItem("All Providers", "")
        self.provider_combo.addItem("Google Gemini", "gemini")
        self.provider_combo.addItem("ChatGPT / OpenAI", "chatgpt")
        self.provider_combo.currentIndexChanged.connect(self.refresh)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)

        filters.addWidget(self.search_edit, 1)
        filters.addWidget(self.status_combo)
        filters.addWidget(self.provider_combo)
        filters.addWidget(refresh_btn)
        root.addLayout(filters)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["ID", "Agent", "Provider", "Prompt", "Created", "Status", "Actions"]
        )
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        root.addWidget(self.table, 1)

    def _retry(self, req_id: str) -> None:
        try:
            self.runtime.engine.retry_request(req_id)
        except Exception as exc:
            QMessageBox.warning(self, "Retry Failed", str(exc))
        self.refresh()

    def _cancel(self, req_id: str) -> None:
        self.runtime.engine.cancel_request(req_id, actor="user")
        self.refresh()

    def refresh(self) -> None:
        status_val = self.status_combo.currentData()
        prov_val = self.provider_combo.currentData()
        rows = self.runtime.db.list_requests(
            statuses=[status_val] if status_val else None,
            provider=prov_val or None,
            search=self.search_edit.text().strip() or None,
            limit=200,
        )
        self.table.setRowCount(len(rows))
        for idx, rec in enumerate(rows):
            req_id = rec["request_id"]
            self.table.setItem(idx, 0, QTableWidgetItem(req_id))
            self.table.setItem(idx, 1, QTableWidgetItem(rec["requesting_agent"]))
            self.table.setItem(idx, 2, QTableWidgetItem(f"{rec['provider']} ({rec.get('model') or '-'})"))
            p_short = rec["prompt"][:85] + ("..." if len(rec["prompt"]) > 85 else "")
            item = QTableWidgetItem(p_short)
            if rec.get("error_message"):
                item.setToolTip(f"Error: {rec['error_message']}")
            self.table.setItem(idx, 3, item)
            self.table.setItem(idx, 4, QTableWidgetItem(rec["created_at"]))
            self.table.setCellWidget(idx, 5, make_status_badge(rec["status"]))

            actions = QWidget()
            al = QHBoxLayout(actions)
            al.setContentsMargins(4, 2, 4, 2)
            al.setSpacing(6)
            if rec["status"] == "completed":
                view_btn = QPushButton("View")
                view_btn.clicked.connect(lambda _c=False, r=rec: ImagePreviewDialog(r, self).exec())
                al.addWidget(view_btn)
                if rec.get("final_image_path"):
                    dir_btn = QPushButton("Folder")
                    dir_btn.clicked.connect(
                        lambda _c=False, p=rec["final_image_path"]: os.startfile(str(Path(p).parent))  # type: ignore[attr-defined]
                    )
                    al.addWidget(dir_btn)
            elif rec["status"] in {"failed", "provider_unavailable", "cancelled", "rejected"}:
                retry_btn = QPushButton("Retry")
                retry_btn.setObjectName("PrimaryButton")
                retry_btn.clicked.connect(lambda _c=False, rid=req_id: self._retry(rid))
                al.addWidget(retry_btn)
            else:
                cancel_btn = QPushButton("Cancel")
                cancel_btn.clicked.connect(lambda _c=False, rid=req_id: self._cancel(rid))
                al.addWidget(cancel_btn)
            self.table.setCellWidget(idx, 6, actions)

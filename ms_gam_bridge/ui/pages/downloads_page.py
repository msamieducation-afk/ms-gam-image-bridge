"""6. Download Manager Page — Destination folders, browser download watching, and saved files."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ms_gam_bridge.ui.bridge_worker import BridgeRuntimeThread
from ms_gam_bridge.ui.widgets.image_preview_dialog import ImagePreviewDialog


class DownloadsPage(QWidget):
    def __init__(self, runtime: BridgeRuntimeThread, parent=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self._records: list[dict] = []
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Download Manager")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Tracks automatic image downloads, staging watch folders, verification, and exact destination paths."
        )
        sub.setObjectName("MutedText")
        tbox.addWidget(title)
        tbox.addWidget(sub)
        header.addLayout(tbox)
        header.addStretch(1)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        header.addWidget(refresh_btn)
        root.addLayout(header)

        watch_card = QFrame()
        watch_card.setObjectName("Card")
        wl = QVBoxLayout(watch_card)
        wl.setContentsMargins(16, 14, 16, 14)
        wl.setSpacing(8)
        self.watch_info_lbl = QLabel()
        self.watch_info_lbl.setWordWrap(True)
        wl.addWidget(self.watch_info_lbl)

        wrow = QHBoxLayout()
        self.watch_sys_cb = QCheckBox(
            "Also watch Windows ~/Downloads folder while a browser-handoff request is active"
        )
        self.watch_sys_cb.toggled.connect(self._toggle_sys_watch)
        open_staging_btn = QPushButton("Open Staging Folder")
        open_staging_btn.clicked.connect(self._open_staging)
        wrow.addWidget(self.watch_sys_cb)
        wrow.addStretch(1)
        wrow.addWidget(open_staging_btn)
        wl.addLayout(wrow)
        root.addWidget(watch_card)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["Request ID", "Agent", "Provider", "Dimensions", "Size", "Saved File Path", "Actions"]
        )
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        root.addWidget(self.table, 1)

    def _toggle_sys_watch(self, checked: bool) -> None:
        self.runtime.config_manager.update(watch_system_downloads=checked)

    def _open_staging(self) -> None:
        p = Path(self.runtime.config_manager.get().browser_download_watch_dir)
        p.mkdir(parents=True, exist_ok=True)
        os.startfile(str(p))  # type: ignore[attr-defined]

    def _open_folder(self, file_path: str) -> None:
        p = Path(file_path)
        target = p.parent if p.parent.exists() else p
        if target.exists():
            os.startfile(str(target))  # type: ignore[attr-defined]

    def _preview(self, rec: dict) -> None:
        dlg = ImagePreviewDialog(rec, self)
        dlg.exec()

    def refresh(self) -> None:
        cfg = self.runtime.config_manager.get()
        self.watch_sys_cb.blockSignals(True)
        self.watch_sys_cb.setChecked(cfg.watch_system_downloads)
        self.watch_sys_cb.blockSignals(False)

        approved_str = " | ".join(cfg.approved_folders)
        self.watch_info_lbl.setText(
            f"<b>Browser Staging Watch Folder:</b> {cfg.browser_download_watch_dir}<br>"
            f"<b>Approved Agent Destination Roots:</b> {approved_str}"
        )

        rows = self.runtime.db.list_requests(statuses=["completed"], limit=100)
        self._records = rows
        self.table.setRowCount(len(rows))
        for idx, rec in enumerate(rows):
            self.table.setItem(idx, 0, QTableWidgetItem(rec["request_id"]))
            self.table.setItem(idx, 1, QTableWidgetItem(rec["requesting_agent"]))
            self.table.setItem(idx, 2, QTableWidgetItem(rec["provider"]))
            dims = f"{rec.get('image_width') or '?'}x{rec.get('image_height') or '?'} {rec.get('image_format') or ''}"
            self.table.setItem(idx, 3, QTableWidgetItem(dims.strip()))
            kb = (int(rec.get("file_size_bytes") or 0)) / 1024.0
            self.table.setItem(idx, 4, QTableWidgetItem(f"{kb:.1f} KB"))
            self.table.setItem(idx, 5, QTableWidgetItem(rec.get("final_image_path") or ""))

            actions = QWidget()
            al = QHBoxLayout(actions)
            al.setContentsMargins(4, 2, 4, 2)
            al.setSpacing(6)
            prev_btn = QPushButton("Preview")
            prev_btn.clicked.connect(lambda _c=False, r=rec: self._preview(r))
            open_btn = QPushButton("Folder")
            open_btn.clicked.connect(lambda _c=False, p=(rec.get("final_image_path") or ""): self._open_folder(p))
            al.addWidget(prev_btn)
            al.addWidget(open_btn)
            self.table.setCellWidget(idx, 6, actions)

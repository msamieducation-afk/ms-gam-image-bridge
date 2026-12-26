"""7. Image Gallery Page — Thumbnail grid of completed verified images."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ms_gam_bridge.ui.bridge_worker import BridgeRuntimeThread
from ms_gam_bridge.ui.widgets.image_preview_dialog import ImagePreviewDialog


class GalleryPage(QWidget):
    def __init__(self, runtime: BridgeRuntimeThread, parent=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(14)

        header = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Image Gallery")
        title.setObjectName("PageTitle")
        sub = QLabel("Visual gallery of verified images saved to your Windows folders.")
        sub.setObjectName("MutedText")
        tbox.addWidget(title)
        tbox.addWidget(sub)
        header.addLayout(tbox)
        header.addStretch(1)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        header.addWidget(refresh_btn)
        outer.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(14)
        scroll.setWidget(self.grid_host)
        outer.addWidget(scroll, 1)

    def _clear_grid(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _make_tile(self, rec: dict[str, Any]) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        card.setFixedWidth(250)
        v = QVBoxLayout(card)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(6)

        img_lbl = QLabel()
        img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        img_lbl.setFixedSize(228, 170)
        img_lbl.setStyleSheet("background-color: #0b0f17; border-radius: 8px;")
        thumb = rec.get("preview_thumbnail_path") or rec.get("final_image_path") or ""
        if thumb and Path(thumb).exists():
            pix = QPixmap(thumb)
            if not pix.isNull():
                img_lbl.setPixmap(
                    pix.scaled(
                        228,
                        170,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        else:
            img_lbl.setText("Missing file")
        v.addWidget(img_lbl)

        title = QLabel(f"<b>{rec['request_id']}</b> • {rec['provider']}")
        prompt = QLabel(rec["prompt"][:65] + ("..." if len(rec["prompt"]) > 65 else ""))
        prompt.setWordWrap(True)
        prompt.setObjectName("MutedText")
        open_btn = QPushButton("Inspect / Open")
        open_btn.clicked.connect(lambda _c=False, r=rec: ImagePreviewDialog(r, self).exec())

        v.addWidget(title)
        v.addWidget(prompt)
        v.addWidget(open_btn)
        return card

    def refresh(self) -> None:
        self._clear_grid()
        rows = self.runtime.db.list_requests(statuses=["completed"], limit=60)
        if not rows:
            empty = QLabel("No completed images yet.")
            empty.setObjectName("MutedText")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.grid.addWidget(empty, 0, 0)
            return

        cols = 3
        for idx, rec in enumerate(rows):
            self.grid.addWidget(self._make_tile(rec), idx // cols, idx % cols)

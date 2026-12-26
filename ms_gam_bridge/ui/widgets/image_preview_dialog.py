"""Modal dialog for inspecting a generated image and its request metadata."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)


class ImagePreviewDialog(QDialog):
    """Full-size preview dialog with prompt metadata and Windows Explorer actions."""

    def __init__(self, record: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.record = record
        self.setWindowTitle(f"Image Preview — {record.get('request_id', '')}")
        self.resize(840, 680)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        img_path = record.get("final_image_path") or ""
        img_label = QLabel()
        img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        img_label.setStyleSheet(
            "background-color: #0b0f17; border: 1px solid #263042; border-radius: 10px;"
        )
        img_label.setMinimumHeight(420)

        if img_path and Path(img_path).exists():
            pix = QPixmap(img_path)
            if not pix.isNull():
                img_label.setPixmap(
                    pix.scaled(
                        780,
                        460,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            else:
                img_label.setText("Unable to render image preview.")
        else:
            img_label.setText("Image file not found on disk.")
        layout.addWidget(img_label, 1)

        meta = QLabel(
            f"<b>ID:</b> {record.get('request_id')} &nbsp;|&nbsp; "
            f"<b>Agent:</b> {record.get('requesting_agent')} &nbsp;|&nbsp; "
            f"<b>Provider:</b> {record.get('provider')} ({record.get('model') or '-'}) &nbsp;|&nbsp; "
            f"<b>Size:</b> {record.get('image_width') or '?'}x{record.get('image_height') or '?'} "
            f"({record.get('image_format') or ''})<br>"
            f"<b>Saved Path:</b> {img_path}<br>"
            f"<b>Prompt:</b> {record.get('prompt', '')}"
        )
        meta.setWordWrap(True)
        meta.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(meta)

        btns = QHBoxLayout()
        btns.addStretch(1)

        open_folder_btn = QPushButton("Open Containing Folder")
        open_folder_btn.clicked.connect(lambda: self._open_folder(img_path))
        open_file_btn = QPushButton("Open Image")
        open_file_btn.setObjectName("PrimaryButton")
        open_file_btn.clicked.connect(lambda: self._open_file(img_path))
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)

        btns.addWidget(open_folder_btn)
        btns.addWidget(open_file_btn)
        btns.addWidget(close_btn)
        layout.addLayout(btns)

    @staticmethod
    def _open_folder(path_str: str) -> None:
        if not path_str:
            return
        p = Path(path_str)
        target = p.parent if p.parent.exists() else p
        if target.exists():
            os.startfile(str(target))  # type: ignore[attr-defined]

    @staticmethod
    def _open_file(path_str: str) -> None:
        if path_str and Path(path_str).exists():
            os.startfile(path_str)  # type: ignore[attr-defined]

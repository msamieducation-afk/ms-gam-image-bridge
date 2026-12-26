"""5. Image Generator Page — Manual prompt submission and active job monitor."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ms_gam_bridge.core.database import ACTIVE_QUEUE_STATUSES
from ms_gam_bridge.ui.bridge_worker import BridgeRuntimeThread
from ms_gam_bridge.ui.widgets.stat_card import make_status_badge


class GeneratorPage(QWidget):
    def __init__(self, runtime: BridgeRuntimeThread, parent=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Image Generator")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Submit manual generation prompts directly from the desktop app and monitor active queue progress."
        )
        sub.setObjectName("MutedText")
        tbox.addWidget(title)
        tbox.addWidget(sub)
        header.addLayout(tbox)
        header.addStretch(1)
        self.pause_btn = QPushButton("Pause Queue")
        self.pause_btn.clicked.connect(self._toggle_pause)
        header.addWidget(self.pause_btn)
        root.addLayout(header)

        form_card = QFrame()
        form_card.setObjectName("Card")
        fl = QVBoxLayout(form_card)
        fl.setContentsMargins(18, 16, 18, 16)
        fl.setSpacing(10)

        fl.addWidget(QLabel("Image Prompt:"))
        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setPlaceholderText(
            "Describe the image to generate, lighting, camera style, composition..."
        )
        self.prompt_edit.setMaximumHeight(110)
        fl.addWidget(self.prompt_edit)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Provider:"))
        self.provider_combo = QComboBox()
        self.provider_combo.addItem("Google Gemini", "gemini")
        self.provider_combo.addItem("ChatGPT / OpenAI", "chatgpt")
        self.provider_combo.currentIndexChanged.connect(self._update_models_for_provider)
        row1.addWidget(self.provider_combo)

        row1.addWidget(QLabel("Model:"))
        self.model_combo = QComboBox()
        row1.addWidget(self.model_combo, 1)

        row1.addWidget(QLabel("Aspect Ratio:"))
        self.aspect_combo = QComboBox()
        for r in ["1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3"]:
            self.aspect_combo.addItem(r, r)
        row1.addWidget(self.aspect_combo)

        row1.addWidget(QLabel("Resolution:"))
        self.res_combo = QComboBox()
        for res in ["auto", "1K", "2K", "standard", "hd", "high", "medium", "low"]:
            self.res_combo.addItem(res, res)
        row1.addWidget(self.res_combo)
        fl.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Destination Folder:"))
        self.dest_edit = QLineEdit()
        row2.addWidget(self.dest_edit, 1)
        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self._browse_dest)
        row2.addWidget(browse_btn)

        row2.addWidget(QLabel("Filename (opt):"))
        self.filename_edit = QLineEdit()
        self.filename_edit.setPlaceholderText("e.g. SCENE_001")
        self.filename_edit.setMaximumWidth(160)
        row2.addWidget(self.filename_edit)
        fl.addLayout(row2)

        btns = QHBoxLayout()
        queue_btn = QPushButton("Send to Approval Queue")
        queue_btn.clicked.connect(lambda: self._submit(auto_approve=False))
        gen_btn = QPushButton("Approve & Generate Now")
        gen_btn.setObjectName("PrimaryButton")
        gen_btn.clicked.connect(lambda: self._submit(auto_approve=True))
        btns.addStretch(1)
        btns.addWidget(queue_btn)
        btns.addWidget(gen_btn)
        fl.addLayout(btns)
        root.addWidget(form_card)

        active_lbl = QLabel("Active Queue & Progress")
        active_lbl.setObjectName("SectionTitle")
        root.addWidget(active_lbl)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["ID", "Provider", "Model", "Prompt", "Progress", "Status"]
        )
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        root.addWidget(self.table, 1)

        self._update_models_for_provider()

    def _update_models_for_provider(self) -> None:
        prov_id = self.provider_combo.currentData()
        self.model_combo.clear()
        prov = self.runtime.providers.get(prov_id)
        if prov:
            for m in prov.list_models():
                self.model_combo.addItem(f"{m.id} ({m.mode})", m.id)

    def _browse_dest(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Destination Folder", self.dest_edit.text())
        if folder:
            self.dest_edit.setText(folder)

    def _toggle_pause(self) -> None:
        if self.runtime.engine.is_paused():
            self.runtime.engine.resume()
        else:
            self.runtime.engine.pause()
        self.refresh()

    def _submit(self, *, auto_approve: bool) -> None:
        prompt = self.prompt_edit.toPlainText().strip()
        if not prompt:
            QMessageBox.warning(self, "Prompt Required", "Please enter an image prompt.")
            return
        dest = self.dest_edit.text().strip() or self.runtime.config_manager.get().default_output_folder
        try:
            rec, dup = self.runtime.engine.submit_request(
                prompt=prompt,
                provider=self.provider_combo.currentData(),
                aspect_ratio=self.aspect_combo.currentData(),
                resolution=self.res_combo.currentData(),
                model=self.model_combo.currentData(),
                destination=dest,
                preferred_filename=self.filename_edit.text().strip() or None,
                requesting_agent="desktop_user",
                enforce_folder_permissions=False,
            )
            if auto_approve and rec["status"] == "awaiting_approval":
                self.runtime.engine.approve_request(rec["request_id"])
            self.prompt_edit.clear()
            self.filename_edit.clear()
        except Exception as exc:
            QMessageBox.warning(self, "Submit Failed", str(exc))
        self.refresh()

    def refresh(self) -> None:
        cfg = self.runtime.config_manager.get()
        if not self.dest_edit.text().strip():
            self.dest_edit.setText(cfg.default_output_folder)
        self.pause_btn.setText("Resume Queue" if self.runtime.engine.is_paused() else "Pause Queue")

        rows = self.runtime.db.list_requests(statuses=sorted(ACTIVE_QUEUE_STATUSES), limit=50)
        self.table.setRowCount(len(rows))
        for idx, rec in enumerate(rows):
            self.table.setItem(idx, 0, QTableWidgetItem(rec["request_id"]))
            self.table.setItem(idx, 1, QTableWidgetItem(rec["provider"]))
            self.table.setItem(idx, 2, QTableWidgetItem(rec.get("model") or "-"))
            p_short = rec["prompt"][:80] + ("..." if len(rec["prompt"]) > 80 else "")
            self.table.setItem(idx, 3, QTableWidgetItem(p_short))

            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(int(rec.get("progress_percent") or 0))
            bar.setTextVisible(True)
            self.table.setCellWidget(idx, 4, bar)
            self.table.setCellWidget(idx, 5, make_status_badge(rec["status"]))

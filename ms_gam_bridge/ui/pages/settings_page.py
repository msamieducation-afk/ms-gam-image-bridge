"""9. Settings Page — Folder permissions, concurrency, security, bridge server, and audit logs."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ms_gam_bridge.core.file_manager import FolderPermissionError
from ms_gam_bridge.ui.bridge_worker import BridgeRuntimeThread


class SettingsPage(QWidget):
    def __init__(self, runtime: BridgeRuntimeThread, parent=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        title = QLabel("Settings & Security")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Configure approved agent destination folders, concurrency limits, bridge security, and inspect audit logs."
        )
        sub.setObjectName("MutedText")
        layout.addWidget(title)
        layout.addWidget(sub)

        # Card 1: Approved Folders (Filesystem Sandboxing)
        fcard = QFrame()
        fcard.setObjectName("Card")
        fl = QVBoxLayout(fcard)
        fl.setContentsMargins(18, 16, 18, 16)
        fl.setSpacing(10)
        ft = QLabel("Approved Destination Folders (Agent Filesystem Restriction)")
        ft.setObjectName("SectionTitle")
        fl.addWidget(ft)

        self.restrict_folders_cb = QCheckBox(
            "Restrict external AI agents to only write inside the approved folders below (Recommended)"
        )
        fl.addWidget(self.restrict_folders_cb)

        self.folders_list = QListWidget()
        self.folders_list.setMaximumHeight(130)
        fl.addWidget(self.folders_list)

        fbtns = QHBoxLayout()
        add_f_btn = QPushButton("Add Approved Folder...")
        add_f_btn.setObjectName("PrimaryButton")
        add_f_btn.clicked.connect(self._add_folder)
        rem_f_btn = QPushButton("Remove Selected")
        rem_f_btn.clicked.connect(self._remove_folder)
        def_f_btn = QPushButton("Set Selected as Default")
        def_f_btn.clicked.connect(self._set_default_folder)
        fbtns.addWidget(add_f_btn)
        fbtns.addWidget(rem_f_btn)
        fbtns.addWidget(def_f_btn)
        fbtns.addStretch(1)
        fl.addLayout(fbtns)
        self.default_folder_lbl = QLabel()
        self.default_folder_lbl.setObjectName("MutedText")
        fl.addWidget(self.default_folder_lbl)
        layout.addWidget(fcard)

        # Card 2: Bridge, Concurrency & Behavior
        bcard = QFrame()
        bcard.setObjectName("Card")
        bl = QVBoxLayout(bcard)
        bl.setContentsMargins(18, 16, 18, 16)
        bl.setSpacing(10)
        bt = QLabel("Bridge Server, Concurrency & Reliability")
        bt.setObjectName("SectionTitle")
        bl.addWidget(bt)

        r1 = QHBoxLayout()
        r1.addWidget(QLabel("Bridge Port:"))
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1024, 65535)
        r1.addWidget(self.port_spin)

        r1.addWidget(QLabel("Gemini Concurrency:"))
        self.gem_conc_spin = QSpinBox()
        self.gem_conc_spin.setRange(1, 3)
        r1.addWidget(self.gem_conc_spin)

        r1.addWidget(QLabel("ChatGPT Concurrency:"))
        self.gpt_conc_spin = QSpinBox()
        self.gpt_conc_spin.setRange(1, 3)
        r1.addWidget(self.gpt_conc_spin)

        r1.addWidget(QLabel("Max Retries:"))
        self.retries_spin = QSpinBox()
        self.retries_spin.setRange(0, 5)
        r1.addWidget(self.retries_spin)
        r1.addStretch(1)
        bl.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel("Browser Profile Engine:"))
        self.browser_combo = QComboBox()
        self.browser_combo.addItem("Auto (Chrome / Edge / Chromium)", "auto")
        self.browser_combo.addItem("Google Chrome", "chrome")
        self.browser_combo.addItem("Microsoft Edge", "msedge")
        self.browser_combo.addItem("Playwright Chromium", "chromium")
        r2.addWidget(self.browser_combo)

        r2.addWidget(QLabel("Duplicate Window (sec):"))
        self.dup_spin = QSpinBox()
        self.dup_spin.setRange(0, 86400)
        r2.addWidget(self.dup_spin)
        r2.addStretch(1)
        bl.addLayout(r2)

        self.require_token_cb = QCheckBox("Require local Bearer auth token on bridge API & /mcp (Recommended)")
        self.tray_cb = QCheckBox("Minimize to Windows system tray when closing window")
        self.file_handoff_cb = QCheckBox("Enable file-based handoff inbox/outbox watcher")
        self.auto_approve_cb = QCheckBox("Auto-approve agent requests (generate immediately, no manual APPROVE click)")
        bl.addWidget(self.auto_approve_cb)
        bl.addWidget(self.require_token_cb)
        bl.addWidget(self.tray_cb)
        bl.addWidget(self.file_handoff_cb)

        bbtns = QHBoxLayout()
        save_btn = QPushButton("Save Settings & Apply")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._save_settings)
        rotate_btn = QPushButton("Rotate Local Auth Token")
        rotate_btn.clicked.connect(self._rotate_token)
        bbtns.addWidget(save_btn)
        bbtns.addWidget(rotate_btn)
        bbtns.addStretch(1)
        bl.addLayout(bbtns)
        layout.addWidget(bcard)

        # Card 3: Security Audit Logs
        acard = QFrame()
        acard.setObjectName("Card")
        al = QVBoxLayout(acard)
        al.setContentsMargins(18, 16, 18, 16)
        al.setSpacing(8)
        ahead = QHBoxLayout()
        at = QLabel("Security & Approval Audit Log")
        at.setObjectName("SectionTitle")
        ref_audit = QPushButton("Refresh Logs")
        ref_audit.clicked.connect(self.refresh)
        ahead.addWidget(at)
        ahead.addStretch(1)
        ahead.addWidget(ref_audit)
        al.addLayout(ahead)

        self.audit_table = QTableWidget(0, 5)
        self.audit_table.setHorizontalHeaderLabels(["Timestamp", "Actor", "Action", "Request ID", "Details"])
        self.audit_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.audit_table.verticalHeader().setVisible(False)
        self.audit_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.audit_table.setMinimumHeight(220)
        al.addWidget(self.audit_table)
        layout.addWidget(acard)

        scroll.setWidget(container)
        outer.addWidget(scroll)

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Approved Root Folder")
        if not folder:
            return
        try:
            fm = self.runtime.engine.get_file_manager()
            resolved = fm.can_approve_root(folder)
        except FolderPermissionError as exc:
            QMessageBox.warning(self, "Unsafe Folder", str(exc))
            return
        cfg = self.runtime.config_manager.get()
        if str(resolved) not in cfg.approved_folders:
            self.runtime.config_manager.update(approved_folders=cfg.approved_folders + [str(resolved)])
            self.runtime.db.add_audit_log("user", "add_approved_folder", details=str(resolved))
        self.refresh()

    def _remove_folder(self) -> None:
        item = self.folders_list.currentItem()
        if not item:
            return
        cfg = self.runtime.config_manager.get()
        if len(cfg.approved_folders) <= 1:
            QMessageBox.warning(self, "Approved Folders", "At least one approved folder must remain.")
            return
        remaining = [f for f in cfg.approved_folders if f != item.text()]
        new_default = cfg.default_output_folder if cfg.default_output_folder in remaining else remaining[0]
        self.runtime.config_manager.update(approved_folders=remaining, default_output_folder=new_default)
        self.runtime.db.add_audit_log("user", "remove_approved_folder", details=item.text())
        self.refresh()

    def _set_default_folder(self) -> None:
        item = self.folders_list.currentItem()
        if not item:
            return
        self.runtime.config_manager.update(default_output_folder=item.text())
        self.refresh()

    def _save_settings(self) -> None:
        old_port = self.runtime.config_manager.get().bridge_port
        new_port = self.port_spin.value()
        self.runtime.config_manager.update(
            allow_only_approved_folders=self.restrict_folders_cb.isChecked(),
            bridge_port=new_port,
            gemini_concurrency=self.gem_conc_spin.value(),
            chatgpt_concurrency=self.gpt_conc_spin.value(),
            max_retries=self.retries_spin.value(),
            browser_channel=self.browser_combo.currentData(),
            duplicate_window_seconds=self.dup_spin.value(),
            require_local_token=self.require_token_cb.isChecked(),
            minimize_to_tray=self.tray_cb.isChecked(),
            auto_approve_agent_requests=self.auto_approve_cb.isChecked(),
            file_handoff_enabled=self.file_handoff_cb.isChecked(),
        )
        self.runtime.db.add_audit_log("user", "update_settings", details={"port": new_port})
        if new_port != old_port:
            self.runtime.restart_http_server()
        QMessageBox.information(self, "Settings Saved", "Configuration updated.")
        self.refresh()

    def _rotate_token(self) -> None:
        self.runtime.credentials.rotate_bridge_token()
        self.runtime.db.add_audit_log("user", "rotate_bridge_token")
        QMessageBox.information(
            self,
            "Token Rotated",
            "Generated a new local bridge token in Windows Credential Manager. Stdio MCP picks it up automatically.",
        )

    def refresh(self) -> None:
        cfg = self.runtime.config_manager.get()
        self.restrict_folders_cb.setChecked(cfg.allow_only_approved_folders)
        self.folders_list.clear()
        for f in cfg.approved_folders:
            self.folders_list.addItem(f)
        self.default_folder_lbl.setText(f"Default Destination Folder: {cfg.default_output_folder}")

        self.port_spin.setValue(cfg.bridge_port)
        self.gem_conc_spin.setValue(cfg.gemini_concurrency)
        self.gpt_conc_spin.setValue(cfg.chatgpt_concurrency)
        self.retries_spin.setValue(cfg.max_retries)
        self.dup_spin.setValue(cfg.duplicate_window_seconds)
        b_idx = self.browser_combo.findData(cfg.browser_channel)
        if b_idx >= 0:
            self.browser_combo.setCurrentIndex(b_idx)
        self.require_token_cb.setChecked(cfg.require_local_token)
        self.tray_cb.setChecked(cfg.minimize_to_tray)
        self.auto_approve_cb.setChecked(cfg.auto_approve_agent_requests)
        self.file_handoff_cb.setChecked(cfg.file_handoff_enabled)

        logs = self.runtime.db.list_audit_logs(limit=100)
        self.audit_table.setRowCount(len(logs))
        for idx, row in enumerate(logs):
            self.audit_table.setItem(idx, 0, QTableWidgetItem(row["timestamp"]))
            self.audit_table.setItem(idx, 1, QTableWidgetItem(row["actor"]))
            self.audit_table.setItem(idx, 2, QTableWidgetItem(row["action"]))
            self.audit_table.setItem(idx, 3, QTableWidgetItem(row.get("request_id") or "-"))
            self.audit_table.setItem(idx, 4, QTableWidgetItem(row.get("details") or ""))

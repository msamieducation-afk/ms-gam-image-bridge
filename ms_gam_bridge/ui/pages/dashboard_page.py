"""1. Dashboard Page — Live overview of agents, providers, approvals, jobs, and downloads."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ms_gam_bridge.bridge.agent_integrations import get_integration_status
from ms_gam_bridge.ui.bridge_worker import BridgeRuntimeThread
from ms_gam_bridge.ui.widgets.stat_card import StatCard, make_status_badge


class DashboardPage(QWidget):
    navigate_to = Signal(int)
    _providers_loaded = Signal(list)

    def __init__(self, runtime: BridgeRuntimeThread, parent=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self._providers_loaded.connect(self._apply_provider_statuses)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("Dashboard")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Shared approval-controlled image generation hub for Claude Code & Google Antigravity."
        )
        sub.setObjectName("MutedText")
        title_box.addWidget(title)
        title_box.addWidget(sub)
        header.addLayout(title_box)
        header.addStretch(1)

        self.pause_btn = QPushButton("Pause Queue")
        self.pause_btn.clicked.connect(self._toggle_pause)
        self.open_queue_btn = QPushButton("Review Approvals")
        self.open_queue_btn.setObjectName("PrimaryButton")
        self.open_queue_btn.clicked.connect(lambda: self.navigate_to.emit(3))
        header.addWidget(self.pause_btn)
        header.addWidget(self.open_queue_btn)
        root.addLayout(header)

        # KPI Cards Grid
        grid = QGridLayout()
        grid.setSpacing(12)
        self.card_agents = StatCard("Connected Agents", "0 / 2", "Claude Code & Antigravity", "#38bdf8")
        self.card_providers = StatCard("Image Providers", "0 / 2", "Gemini & ChatGPT/OpenAI", "#818cf8")
        self.card_pending = StatCard("Pending Approvals", "0", "Mandatory user gate", "#f59e0b")
        self.card_active = StatCard("Active Jobs", "0", "Approved / Generating / Browser", "#c084fc")
        self.card_completed = StatCard("Completed Images", "0", "Verified & saved to disk", "#10b981")
        self.card_failed = StatCard("Failed / Unavailable", "0", "Retryable from History", "#ef4444")

        grid.addWidget(self.card_agents, 0, 0)
        grid.addWidget(self.card_providers, 0, 1)
        grid.addWidget(self.card_pending, 0, 2)
        grid.addWidget(self.card_active, 1, 0)
        grid.addWidget(self.card_completed, 1, 1)
        grid.addWidget(self.card_failed, 1, 2)
        root.addLayout(grid)

        # Download & Bridge Status Strip
        strip = QFrame()
        strip.setObjectName("Card")
        strip_layout = QHBoxLayout(strip)
        strip_layout.setContentsMargins(16, 12, 16, 12)
        self.download_status_lbl = QLabel("Download Manager: Ready")
        self.download_status_lbl.setWordWrap(True)
        strip_layout.addWidget(self.download_status_lbl, 1)
        open_dl_btn = QPushButton("Open Downloads")
        open_dl_btn.clicked.connect(lambda: self.navigate_to.emit(5))
        strip_layout.addWidget(open_dl_btn)
        root.addWidget(strip)

        # Recent Requests Table
        recent_lbl = QLabel("Recent Requests")
        recent_lbl.setObjectName("SectionTitle")
        root.addWidget(recent_lbl)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["ID", "Agent", "Provider", "Prompt", "Destination", "Status"]
        )
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        root.addWidget(self.table, 1)

    def _toggle_pause(self) -> None:
        if self.runtime.engine.is_paused():
            self.runtime.engine.resume()
        else:
            self.runtime.engine.pause()
        self.refresh()

    def refresh(self) -> None:
        counts = self.runtime.db.get_dashboard_counts()
        self.card_pending.set_value(str(counts.get("awaiting_approval", 0)))
        self.card_active.set_value(str(counts.get("active_jobs", 0)))
        self.card_completed.set_value(str(counts.get("completed", 0)))
        failed_cnt = counts.get("failed", 0) + counts.get("provider_unavailable", 0)
        self.card_failed.set_value(str(failed_cnt))

        paused = self.runtime.engine.is_paused()
        self.pause_btn.setText("Resume Queue" if paused else "Pause Queue")

        # Agents summary
        activity = self.runtime.db.list_agent_activity()
        istatus = get_integration_status(activity)
        connected_agents = int(bool(istatus["claude_code"]["mcp_registered"])) + int(
            bool(istatus["antigravity"]["mcp_registered"])
        )
        agent_parts = [
            f"Claude Code: {'Registered' if istatus['claude_code']['mcp_registered'] else 'Not Registered'}",
            f"Antigravity: {'Registered' if istatus['antigravity']['mcp_registered'] else 'Not Registered'}",
        ]
        self.card_agents.set_value(f"{connected_agents} / 2", " | ".join(agent_parts))

        # Provider status asynchronously (marshalled to GUI thread via Signal)
        fut = self.runtime.submit_coro(self.runtime.engine.get_all_provider_statuses())
        if fut is not None:
            def _on_done(f):
                try:
                    self._providers_loaded.emit(f.result())
                except Exception:
                    pass
            fut.add_done_callback(_on_done)

    def _apply_provider_statuses(self, statuses: list) -> None:
        conn_cnt = sum(1 for s in statuses if s.connected)
        details = " | ".join(
            f"{s.display_name.split()[0]}: {'Ready' if s.connected else 'Setup Needed'}"
            for s in statuses
        )
        self.card_providers.set_value(f"{conn_cnt} / {len(statuses)}", details)

        cfg = self.runtime.config_manager.get()
        latest = self.runtime.db.list_requests(statuses=["completed"], limit=1)
        if latest:
            self.download_status_lbl.setText(
                f"Download Manager: Last verified file saved to {latest[0].get('final_image_path')} | "
                f"Watching staging folder: {cfg.browser_download_watch_dir}"
            )
        else:
            self.download_status_lbl.setText(
                f"Download Manager: Ready | Approved folders: {len(cfg.approved_folders)} | "
                f"Staging watch: {cfg.browser_download_watch_dir}"
            )

        rows = self.runtime.db.list_requests(limit=12)
        self.table.setRowCount(len(rows))
        for r_idx, rec in enumerate(rows):
            self.table.setItem(r_idx, 0, QTableWidgetItem(rec["request_id"]))
            self.table.setItem(r_idx, 1, QTableWidgetItem(rec["requesting_agent"]))
            self.table.setItem(r_idx, 2, QTableWidgetItem(f"{rec['provider']} ({rec.get('model') or '-'})"))
            prompt_preview = rec["prompt"][:90] + ("..." if len(rec["prompt"]) > 90 else "")
            self.table.setItem(r_idx, 3, QTableWidgetItem(prompt_preview))
            self.table.setItem(r_idx, 4, QTableWidgetItem(rec["destination_dir"]))
            self.table.setCellWidget(r_idx, 5, make_status_badge(rec["status"]))

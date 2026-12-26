"""2. Agent Connections Page — Claude Code & Google Antigravity integration & diagnostics."""

from __future__ import annotations

import json

from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ms_gam_bridge.app_info import get_handoff_dir
from ms_gam_bridge.bridge.agent_integrations import (
    build_antigravity_http_snippet,
    build_antigravity_stdio_snippet,
    build_claude_http_command,
    build_claude_stdio_command,
    get_integration_status,
    install_antigravity_mcp,
    install_claude_code_mcp,
    uninstall_antigravity_mcp,
    uninstall_claude_code_mcp,
)
from ms_gam_bridge.ui.bridge_worker import BridgeRuntimeThread


class AgentsPage(QWidget):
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

        header = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Agent Connections")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Connect Claude Code and Google Antigravity to this shared approval-controlled image bridge."
        )
        sub.setObjectName("MutedText")
        tbox.addWidget(title)
        tbox.addWidget(sub)
        header.addLayout(tbox)
        header.addStretch(1)

        test_btn = QPushButton("Simulate Agent Test Request")
        test_btn.clicked.connect(self._send_test_request)
        refresh_btn = QPushButton("Refresh Status")
        refresh_btn.clicked.connect(self.refresh)
        header.addWidget(test_btn)
        header.addWidget(refresh_btn)
        layout.addLayout(header)

        # Card 1: Claude Code
        claude_card = QFrame()
        claude_card.setObjectName("Card")
        cl = QVBoxLayout(claude_card)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(10)

        cl_head = QHBoxLayout()
        cl_title = QLabel("Claude Code (Official MCP Integration)")
        cl_title.setObjectName("SectionTitle")
        self.claude_badge = QLabel("Checking...")
        cl_head.addWidget(cl_title)
        cl_head.addStretch(1)
        cl_head.addWidget(self.claude_badge)
        cl.addLayout(cl_head)

        self.claude_detail = QLabel()
        self.claude_detail.setObjectName("MutedText")
        self.claude_detail.setWordWrap(True)
        cl.addWidget(self.claude_detail)

        cl_btns = QHBoxLayout()
        self.claude_install_btn = QPushButton("Register MCP in Claude Code (User Scope)")
        self.claude_install_btn.setObjectName("PrimaryButton")
        self.claude_install_btn.clicked.connect(self._install_claude)
        self.claude_remove_btn = QPushButton("Unregister")
        self.claude_remove_btn.clicked.connect(self._uninstall_claude)
        cl_copy_btn = QPushButton("Copy CLI Command")
        cl_copy_btn.clicked.connect(lambda: self._copy_text(build_claude_stdio_command(), "Claude CLI command"))
        cl_btns.addWidget(self.claude_install_btn)
        cl_btns.addWidget(self.claude_remove_btn)
        cl_btns.addWidget(cl_copy_btn)
        cl_btns.addStretch(1)
        cl.addLayout(cl_btns)

        self.claude_snippet = QPlainTextEdit()
        self.claude_snippet.setReadOnly(True)
        self.claude_snippet.setMaximumHeight(90)
        cl.addWidget(self.claude_snippet)
        layout.addWidget(claude_card)

        # Card 2: Google Antigravity
        agy_card = QFrame()
        agy_card.setObjectName("Card")
        al = QVBoxLayout(agy_card)
        al.setContentsMargins(18, 16, 18, 16)
        al.setSpacing(10)

        al_head = QHBoxLayout()
        al_title = QLabel("Google Antigravity (Documented MCP + File Handoff)")
        al_title.setObjectName("SectionTitle")
        self.agy_badge = QLabel("Checking...")
        al_head.addWidget(al_title)
        al_head.addStretch(1)
        al_head.addWidget(self.agy_badge)
        al.addLayout(al_head)

        self.agy_detail = QLabel()
        self.agy_detail.setObjectName("MutedText")
        self.agy_detail.setWordWrap(True)
        al.addWidget(self.agy_detail)

        al_btns = QHBoxLayout()
        self.agy_install_stdio_btn = QPushButton("Register Stdio MCP in Antigravity (Recommended)")
        self.agy_install_stdio_btn.setObjectName("PrimaryButton")
        self.agy_install_stdio_btn.clicked.connect(lambda: self._install_agy(False))
        self.agy_remove_btn = QPushButton("Unregister")
        self.agy_remove_btn.clicked.connect(self._uninstall_agy)
        al_copy_btn = QPushButton("Copy mcp_config.json Snippet")
        al_copy_btn.clicked.connect(
            lambda: self._copy_text(
                json.dumps(build_antigravity_stdio_snippet(), indent=2),
                "Antigravity MCP JSON",
            )
        )
        al_btns.addWidget(self.agy_install_stdio_btn)
        al_btns.addWidget(self.agy_remove_btn)
        al_btns.addWidget(al_copy_btn)
        al_btns.addStretch(1)
        al.addLayout(al_btns)

        self.agy_snippet = QPlainTextEdit()
        self.agy_snippet.setReadOnly(True)
        self.agy_snippet.setMaximumHeight(140)
        al.addWidget(self.agy_snippet)
        layout.addWidget(agy_card)

        # Card 3: Local REST API + File Handoff + Exposed Tools
        api_card = QFrame()
        api_card.setObjectName("Card")
        rl = QVBoxLayout(api_card)
        rl.setContentsMargins(18, 16, 18, 16)
        rl.setSpacing(8)
        rl_title = QLabel("Local Bridge API, Streamable HTTP MCP & File-Based Handoff")
        rl_title.setObjectName("SectionTitle")
        rl.addWidget(rl_title)

        self.api_info = QPlainTextEdit()
        self.api_info.setReadOnly(True)
        self.api_info.setMaximumHeight(180)
        rl.addWidget(self.api_info)

        api_btns = QHBoxLayout()
        copy_url_btn = QPushButton("Copy Local API URL")
        copy_url_btn.clicked.connect(self._copy_api_url)
        copy_token_btn = QPushButton("Copy Local Auth Token (For Manual HTTP Clients)")
        copy_token_btn.clicked.connect(self._copy_token)
        api_btns.addWidget(copy_url_btn)
        api_btns.addWidget(copy_token_btn)
        api_btns.addStretch(1)
        rl.addLayout(api_btns)
        layout.addWidget(api_card)

        layout.addStretch(1)
        scroll.setWidget(container)
        outer.addWidget(scroll)

    @staticmethod
    def _copy_text(text: str, label: str) -> None:
        QApplication.clipboard().setText(text)
        QMessageBox.information(None, "Copied", f"Copied {label} to clipboard.")

    def _copy_api_url(self) -> None:
        cfg = self.runtime.config_manager.get()
        self._copy_text(f"http://{cfg.bridge_host}:{cfg.bridge_port}", "Local Bridge URL")

    def _copy_token(self) -> None:
        token = self.runtime.credentials.ensure_bridge_token()
        self._copy_text(token, "Local Bridge Bearer Token")

    def _install_claude(self) -> None:
        ok, msg = install_claude_code_mcp()
        QMessageBox.information(self, "Claude Code MCP", msg) if ok else QMessageBox.warning(self, "Claude Code MCP", msg)
        self.refresh()

    def _uninstall_claude(self) -> None:
        ok, msg = uninstall_claude_code_mcp()
        QMessageBox.information(self, "Claude Code MCP", msg) if ok else QMessageBox.warning(self, "Claude Code MCP", msg)
        self.refresh()

    def _install_agy(self, use_http: bool) -> None:
        ok, msg = install_antigravity_mcp(use_http=use_http, cfg=self.runtime.config_manager.get())
        QMessageBox.information(self, "Google Antigravity MCP", msg) if ok else QMessageBox.warning(self, "Google Antigravity MCP", msg)
        self.refresh()

    def _uninstall_agy(self) -> None:
        ok, msg = uninstall_antigravity_mcp()
        QMessageBox.information(self, "Google Antigravity MCP", msg) if ok else QMessageBox.warning(self, "Google Antigravity MCP", msg)
        self.refresh()

    def _send_test_request(self) -> None:
        cfg = self.runtime.config_manager.get()
        try:
            rec, dup = self.runtime.engine.submit_request(
                prompt="Cinematic sunlit library with ancient scrolls and brass astrolabe, photorealistic",
                provider=cfg.default_provider,
                aspect_ratio="16:9",
                destination=cfg.default_output_folder,
                requesting_agent="claude_code",
            )
            QMessageBox.information(
                self,
                "Test Request Queued",
                f"Submitted {rec['request_id']} ({rec['status']}) to the Approval Queue.",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Test Request Failed", str(exc))

    def refresh(self) -> None:
        cfg = self.runtime.config_manager.get()
        activity = self.runtime.db.list_agent_activity()
        status = get_integration_status(activity)

        cl = status["claude_code"]
        self.claude_badge.setText("REGISTERED" if cl["mcp_registered"] else "NOT REGISTERED")
        self.claude_badge.setStyleSheet(
            "color: #10b981; font-weight: 700;" if cl["mcp_registered"] else "color: #f59e0b; font-weight: 700;"
        )
        cl_last = cl.get("last_activity")
        cl_seen = (
            f"Last tool call: {cl_last['last_tool']} via {cl_last['last_transport']} at {cl_last['last_seen_at']}"
            if cl_last
            else "No tool calls recorded yet."
        )
        self.claude_detail.setText(
            f"CLI: {cl['cli_path']} | Config: {cl['config_path']} | {cl_seen}"
        )
        self.claude_snippet.setPlainText(
            f"# Stdio MCP (Recommended — zero token in config):\n{build_claude_stdio_command()}\n\n"
            f"# Streamable HTTP MCP alternative:\n{build_claude_http_command(cfg)}"
        )

        ag = status["antigravity"]
        self.agy_badge.setText("REGISTERED" if ag["mcp_registered"] else "NOT REGISTERED")
        self.agy_badge.setStyleSheet(
            "color: #10b981; font-weight: 700;" if ag["mcp_registered"] else "color: #f59e0b; font-weight: 700;"
        )
        ag_last = ag.get("last_activity")
        ag_seen = (
            f"Last tool call: {ag_last['last_tool']} via {ag_last['last_transport']} at {ag_last['last_seen_at']}"
            if ag_last
            else "No tool calls recorded yet."
        )
        self.agy_detail.setText(
            f"Global MCP Config: {ag['config_path']} | {ag_seen}"
        )
        self.agy_snippet.setPlainText(
            json.dumps(build_antigravity_stdio_snippet(), indent=2)
            + "\n\n// Streamable HTTP alternative:\n"
            + json.dumps(build_antigravity_http_snippet(cfg), indent=2)
        )

        handoff_dir = get_handoff_dir()
        self.api_info.setPlainText(
            f"Local REST API: http://{cfg.bridge_host}:{cfg.bridge_port}/api/v1/requests\n"
            f"Streamable HTTP MCP: http://{cfg.bridge_host}:{cfg.bridge_port}/mcp\n"
            f"File-Based Handoff Inbox: {handoff_dir / 'inbox'}\n"
            f"File-Based Handoff Outbox: {handoff_dir / 'outbox'}\n\n"
            "Exposed MCP & REST Tools:\n"
            "1. submit_image_request  2. get_request_status  3. get_pending_requests\n"
            "4. get_image_preview     5. get_completed_image_path  6. list_available_providers\n"
            "7. list_available_models 8. get_provider_status  9. cancel_image_request  10. get_generation_history"
        )

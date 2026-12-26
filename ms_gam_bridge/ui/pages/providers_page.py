"""3. Image Providers Page — Google Gemini and ChatGPT/OpenAI setup & status."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ms_gam_bridge.providers.gemini_provider import (
    GEMINI_API_MODELS,
    GEMINI_BROWSER_MODELS,
    GEMINI_LIMITATION_NOTICE,
)
from ms_gam_bridge.providers.openai_provider import (
    CHATGPT_BROWSER_MODELS,
    CHATGPT_LIMITATION_NOTICE,
    OPENAI_API_MODELS,
)
from ms_gam_bridge.ui.bridge_worker import BridgeRuntimeThread


class ProvidersPage(QWidget):
    _statuses_loaded = Signal(list)
    _browser_result = Signal(bool, str)

    def __init__(self, runtime: BridgeRuntimeThread, parent=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self._statuses_loaded.connect(self._apply_statuses)
        self._browser_result.connect(self._on_browser_result)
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
        title = QLabel("Image Providers")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Connect your Google Gemini and ChatGPT/OpenAI accounts via persistent user-controlled browser profiles or official APIs."
        )
        sub.setObjectName("MutedText")
        tbox.addWidget(title)
        tbox.addWidget(sub)
        header.addLayout(tbox)
        header.addStretch(1)
        refresh_btn = QPushButton("Refresh Provider Status")
        refresh_btn.clicked.connect(self.refresh)
        header.addWidget(refresh_btn)
        layout.addLayout(header)

        # --- Provider A: Google Gemini ---
        self.gemini_card = self._build_provider_card(
            provider_id="gemini",
            heading="Provider A: Google Gemini",
            notice=GEMINI_LIMITATION_NOTICE,
            key_label="Official Gemini API Key (Google AI Studio — optional for unattended automation):",
            browser_models=[m.id for m in GEMINI_BROWSER_MODELS],
            api_models=[m.id for m in GEMINI_API_MODELS],
        )
        layout.addWidget(self.gemini_card["frame"])

        # --- Provider B: ChatGPT / OpenAI ---
        self.chatgpt_card = self._build_provider_card(
            provider_id="chatgpt",
            heading="Provider B: ChatGPT / OpenAI",
            notice=CHATGPT_LIMITATION_NOTICE,
            key_label="Official OpenAI Platform API Key (Fallback only — separate from ChatGPT Plus/Pro):",
            browser_models=[m.id for m in CHATGPT_BROWSER_MODELS],
            api_models=[m.id for m in OPENAI_API_MODELS],
        )
        layout.addWidget(self.chatgpt_card["frame"])

        layout.addStretch(1)
        scroll.setWidget(container)
        outer.addWidget(scroll)

    def _build_provider_card(
        self,
        *,
        provider_id: str,
        heading: str,
        notice: str,
        key_label: str,
        browser_models: list[str],
        api_models: list[str],
    ) -> dict:
        frame = QFrame()
        frame.setObjectName("Card")
        v = QVBoxLayout(frame)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)

        head = QHBoxLayout()
        title_lbl = QLabel(heading)
        title_lbl.setObjectName("SectionTitle")
        badge = QLabel("Checking...")
        head.addWidget(title_lbl)
        head.addStretch(1)
        head.addWidget(badge)
        v.addLayout(head)

        status_lbl = QLabel("Status: ...")
        status_lbl.setWordWrap(True)
        v.addWidget(status_lbl)

        notice_box = QFrame()
        notice_box.setObjectName("WarningBanner")
        nl = QVBoxLayout(notice_box)
        nl.setContentsMargins(12, 10, 12, 10)
        n_lbl = QLabel(notice)
        n_lbl.setWordWrap(True)
        n_lbl.setStyleSheet("color: #fde68a; font-size: 12px;")
        nl.addWidget(n_lbl)
        v.addWidget(notice_box)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Workflow Mode:"))
        mode_combo = QComboBox()
        mode_combo.addItem("Account Browser Profile (Guided Handoff + Auto Download)", "browser_profile")
        mode_combo.addItem("Official Provider API (100% Automated Post-Approval)", "official_api")
        row1.addWidget(mode_combo, 1)

        row1.addWidget(QLabel("Default Model:"))
        model_combo = QComboBox()
        for m in browser_models + api_models:
            model_combo.addItem(m, m)
        row1.addWidget(model_combo, 1)

        save_mode_btn = QPushButton("Apply Mode & Model")
        save_mode_btn.setObjectName("PrimaryButton")
        save_mode_btn.clicked.connect(lambda: self._save_provider_mode(provider_id))
        row1.addWidget(save_mode_btn)
        v.addLayout(row1)

        # Browser controls
        brow = QHBoxLayout()
        open_browser_btn = QPushButton("Open Sign-In Browser Profile")
        open_browser_btn.setObjectName("PrimaryButton")
        open_browser_btn.clicked.connect(lambda: self._open_browser(provider_id))
        reset_browser_btn = QPushButton("Reset Browser Profile")
        reset_browser_btn.clicked.connect(lambda: self._reset_browser(provider_id))
        brow.addWidget(open_browser_btn)
        brow.addWidget(reset_browser_btn)
        brow.addStretch(1)
        v.addLayout(brow)

        # API Key controls (stored in Windows Credential Manager)
        v.addWidget(QLabel(key_label))
        krow = QHBoxLayout()
        key_input = QLineEdit()
        key_input.setEchoMode(QLineEdit.EchoMode.Password)
        key_input.setPlaceholderText("Stored securely in Windows Credential Manager (never exposed to agents)")
        save_key_btn = QPushButton("Save Key")
        save_key_btn.clicked.connect(lambda: self._save_api_key(provider_id))
        clear_key_btn = QPushButton("Clear Key")
        clear_key_btn.clicked.connect(lambda: self._clear_api_key(provider_id))
        krow.addWidget(key_input, 1)
        krow.addWidget(save_key_btn)
        krow.addWidget(clear_key_btn)
        v.addLayout(krow)

        return {
            "frame": frame,
            "badge": badge,
            "status_lbl": status_lbl,
            "mode_combo": mode_combo,
            "model_combo": model_combo,
            "key_input": key_input,
        }

    def _save_provider_mode(self, provider_id: str) -> None:
        card = self.gemini_card if provider_id == "gemini" else self.chatgpt_card
        mode = card["mode_combo"].currentData()
        model = card["model_combo"].currentData()
        if provider_id == "gemini":
            if mode == "official_api":
                self.runtime.config_manager.update(gemini_mode=mode, gemini_api_model=model)
            else:
                self.runtime.config_manager.update(gemini_mode=mode, gemini_default_model=model)
        else:
            if mode == "official_api":
                self.runtime.config_manager.update(chatgpt_mode=mode, chatgpt_api_model=model)
            else:
                self.runtime.config_manager.update(chatgpt_mode=mode, chatgpt_default_model=model)
        self.runtime.db.add_audit_log("user", "update_provider_mode", details={"provider": provider_id, "mode": mode, "model": model})
        self.refresh()

    def _open_browser(self, provider_id: str) -> None:
        fut = self.runtime.submit_coro(self.runtime.browser_manager.open_or_focus(provider_id))
        if fut is not None:
            def _done(f):
                try:
                    ok, msg = f.result()
                    self._browser_result.emit(ok, msg)
                except Exception as exc:
                    self._browser_result.emit(False, str(exc))
            fut.add_done_callback(_done)

    def _on_browser_result(self, ok: bool, msg: str) -> None:
        if not ok:
            QMessageBox.warning(self, "Browser Launch", msg)
        self.refresh()

    def _reset_browser(self, provider_id: str) -> None:
        reply = QMessageBox.question(
            self,
            "Reset Persistent Profile",
            f"Clear saved browser session data for {provider_id}?",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        fut = self.runtime.submit_coro(self.runtime.browser_manager.reset_profile(provider_id))
        if fut is not None:
            fut.add_done_callback(lambda _f: self._browser_result.emit(True, ""))

    def _save_api_key(self, provider_id: str) -> None:
        card = self.gemini_card if provider_id == "gemini" else self.chatgpt_card
        val = card["key_input"].text().strip()
        if not val:
            QMessageBox.warning(self, "API Key", "Enter an API key before saving.")
            return
        secret_name = "gemini_api_key" if provider_id == "gemini" else "openai_api_key"
        self.runtime.credentials.set_secret(secret_name, val)
        card["key_input"].clear()
        self.runtime.db.add_audit_log("user", "save_api_key", details={"provider": provider_id})
        QMessageBox.information(self, "Saved", "API key saved securely in Windows Credential Manager.")
        self.refresh()

    def _clear_api_key(self, provider_id: str) -> None:
        secret_name = "gemini_api_key" if provider_id == "gemini" else "openai_api_key"
        self.runtime.credentials.delete_secret(secret_name)
        self.runtime.db.add_audit_log("user", "clear_api_key", details={"provider": provider_id})
        self.refresh()

    def refresh(self) -> None:
        cfg = self.runtime.config_manager.get()
        g_idx = self.gemini_card["mode_combo"].findData(cfg.gemini_mode)
        if g_idx >= 0:
            self.gemini_card["mode_combo"].setCurrentIndex(g_idx)
        gm_target = cfg.gemini_api_model if cfg.gemini_mode == "official_api" else cfg.gemini_default_model
        gm_idx = self.gemini_card["model_combo"].findData(gm_target)
        if gm_idx >= 0:
            self.gemini_card["model_combo"].setCurrentIndex(gm_idx)

        c_idx = self.chatgpt_card["mode_combo"].findData(cfg.chatgpt_mode)
        if c_idx >= 0:
            self.chatgpt_card["mode_combo"].setCurrentIndex(c_idx)
        cm_target = cfg.chatgpt_api_model if cfg.chatgpt_mode == "official_api" else cfg.chatgpt_default_model
        cm_idx = self.chatgpt_card["model_combo"].findData(cm_target)
        if cm_idx >= 0:
            self.chatgpt_card["model_combo"].setCurrentIndex(cm_idx)

        fut = self.runtime.submit_coro(self.runtime.engine.get_all_provider_statuses())
        if fut is not None:
            def _on_done(f):
                try:
                    self._statuses_loaded.emit(f.result())
                except Exception:
                    pass
            fut.add_done_callback(_on_done)

    def _apply_statuses(self, statuses: list) -> None:
        for s in statuses:
            card = self.gemini_card if s.provider_id == "gemini" else self.chatgpt_card
            card["badge"].setText("CONNECTED" if s.connected else "ACTION NEEDED")
            card["badge"].setStyleSheet(
                "color: #10b981; font-weight: 700;" if s.connected else "color: #f59e0b; font-weight: 700;"
            )
            card["status_lbl"].setText(
                f"<b>Summary:</b> {s.authenticated_summary}<br>"
                f"<b>Detail:</b> {s.status_detail}"
            )

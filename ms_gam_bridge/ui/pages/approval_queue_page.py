"""4. Approval Queue Page — Mandatory user approval & guided browser handoff controls."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ms_gam_bridge.ui.bridge_worker import BridgeRuntimeThread
from ms_gam_bridge.ui.widgets.stat_card import make_status_badge


class ApprovalQueuePage(QWidget):
    _import_done = Signal(bool, str)

    def __init__(self, runtime: BridgeRuntimeThread, parent=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self._import_done.connect(self._on_import_done)
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(14)

        header = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Approval Queue")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Mandatory review gate: no external agent request starts generating until you click APPROVE."
        )
        sub.setObjectName("MutedText")
        tbox.addWidget(title)
        tbox.addWidget(sub)
        header.addLayout(tbox)
        header.addStretch(1)

        approve_all_btn = QPushButton("Approve All Pending")
        approve_all_btn.setObjectName("ApproveButton")
        approve_all_btn.clicked.connect(self._approve_all)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        header.addWidget(approve_all_btn)
        header.addWidget(refresh_btn)
        outer.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.list_container = QWidget()
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 0, 8, 0)
        self.list_layout.setSpacing(12)
        scroll.setWidget(self.list_container)
        outer.addWidget(scroll, 1)

    def _clear_cards(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _make_pending_card(self, rec: dict[str, Any]) -> QFrame:
        req_id = rec["request_id"]
        card = QFrame()
        card.setObjectName("HighlightCard" if rec["status"] == "manual_browser_action_required" else "Card")
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)

        top = QHBoxLayout()
        id_lbl = QLabel(f"<b>{req_id}</b> &nbsp;•&nbsp; Agent: <b>{rec['requesting_agent']}</b>")
        prov_lbl = QLabel(
            f"Provider: <b>{rec['provider']}</b> ({rec.get('model') or '-'}) &nbsp;|&nbsp; "
            f"Aspect: <b>{rec['aspect_ratio']}</b> &nbsp;|&nbsp; "
            f"Resolution: <b>{rec.get('resolution') or 'auto'}</b>"
        )
        ts_lbl = QLabel(rec["created_at"])
        ts_lbl.setObjectName("MutedText")
        top.addWidget(id_lbl)
        top.addSpacing(12)
        top.addWidget(prov_lbl, 1)
        top.addWidget(ts_lbl)
        top.addWidget(make_status_badge(rec["status"]))
        v.addLayout(top)

        prompt_lbl = QLabel(rec["prompt"])
        prompt_lbl.setWordWrap(True)
        prompt_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        prompt_lbl.setStyleSheet(
            "background-color: #0b0f17; border: 1px solid #263042; border-radius: 8px; padding: 10px;"
        )
        v.addWidget(prompt_lbl)

        dest_lbl = QLabel(f"<b>Destination Folder:</b> {rec['destination_dir']}")
        dest_lbl.setWordWrap(True)
        dest_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(dest_lbl)

        if rec.get("status_message"):
            msg_lbl = QLabel(rec["status_message"])
            msg_lbl.setObjectName("MutedText")
            msg_lbl.setWordWrap(True)
            v.addWidget(msg_lbl)

        btns = QHBoxLayout()
        if rec["status"] == "awaiting_approval":
            approve_btn = QPushButton("APPROVE")
            approve_btn.setObjectName("ApproveButton")
            approve_btn.clicked.connect(lambda: self._approve(req_id))

            reject_btn = QPushButton("REJECT")
            reject_btn.setObjectName("RejectButton")
            reject_btn.clicked.connect(lambda: self._reject(req_id))

            edit_btn = QPushButton("EDIT PROMPT")
            edit_btn.clicked.connect(lambda: self._edit_prompt(rec))

            prov_btn = QPushButton("CHANGE PROVIDER")
            prov_btn.clicked.connect(lambda: self._change_provider(rec))

            folder_btn = QPushButton("CHANGE FOLDER")
            folder_btn.clicked.connect(lambda: self._change_folder(rec))

            btns.addWidget(approve_btn)
            btns.addWidget(reject_btn)
            btns.addWidget(edit_btn)
            btns.addWidget(prov_btn)
            btns.addWidget(folder_btn)
            btns.addStretch(1)
        elif rec["status"] == "manual_browser_action_required":
            copy_btn = QPushButton("Copy Prompt")
            copy_btn.setObjectName("PrimaryButton")
            copy_btn.clicked.connect(lambda: self._copy_prompt_for_browser(rec))

            focus_btn = QPushButton("Open / Focus Browser")
            focus_btn.clicked.connect(lambda: self._focus_browser(rec))

            import_btn = QPushButton("Import Downloaded Image...")
            import_btn.setObjectName("ApproveButton")
            import_btn.clicked.connect(lambda: self._import_manual_image(req_id))

            cancel_btn = QPushButton("Cancel")
            cancel_btn.setObjectName("RejectButton")
            cancel_btn.clicked.connect(lambda: self._cancel(req_id))

            btns.addWidget(copy_btn)
            btns.addWidget(focus_btn)
            btns.addWidget(import_btn)
            btns.addWidget(cancel_btn)
            btns.addStretch(1)
        else:
            cancel_btn = QPushButton("Cancel")
            cancel_btn.clicked.connect(lambda: self._cancel(req_id))
            btns.addWidget(cancel_btn)
            btns.addStretch(1)

        v.addLayout(btns)
        return card

    def _approve(self, req_id: str) -> None:
        try:
            self.runtime.engine.approve_request(req_id)
        except Exception as exc:
            QMessageBox.warning(self, "Approve Failed", str(exc))
        self.refresh()

    def _approve_all(self) -> None:
        pending = self.runtime.db.list_requests(statuses=["awaiting_approval"], limit=100)
        for rec in reversed(pending):
            try:
                self.runtime.engine.approve_request(rec["request_id"])
            except Exception:
                pass
        self.refresh()

    def _reject(self, req_id: str) -> None:
        reason, ok = QInputDialog.getText(self, "Reject Request", "Rejection reason:", text="Rejected by user.")
        if not ok:
            return
        self.runtime.engine.reject_request(req_id, reason=reason.strip() or "Rejected by user.")
        self.refresh()

    def _cancel(self, req_id: str) -> None:
        self.runtime.engine.cancel_request(req_id, actor="user")
        self.refresh()

    def _edit_prompt(self, rec: dict[str, Any]) -> None:
        new_prompt, ok = QInputDialog.getMultiLineText(
            self,
            f"Edit Prompt — {rec['request_id']}",
            "Prompt:",
            rec["prompt"],
        )
        if not ok:
            return
        try:
            self.runtime.engine.edit_prompt(rec["request_id"], new_prompt)
        except Exception as exc:
            QMessageBox.warning(self, "Edit Prompt", str(exc))
        self.refresh()

    def _change_provider(self, rec: dict[str, Any]) -> None:
        providers = ["gemini", "chatgpt"]
        cur_idx = 0 if rec["provider"] == "gemini" else 1
        choice, ok = QInputDialog.getItem(
            self,
            f"Change Provider — {rec['request_id']}",
            "Select Provider:",
            providers,
            cur_idx,
            False,
        )
        if not ok:
            return
        try:
            self.runtime.engine.change_provider(rec["request_id"], choice)
        except Exception as exc:
            QMessageBox.warning(self, "Change Provider", str(exc))
        self.refresh()

    def _change_folder(self, rec: dict[str, Any]) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            f"Select Destination Folder — {rec['request_id']}",
            rec["destination_dir"],
        )
        if not folder:
            return
        try:
            self.runtime.engine.change_folder(rec["request_id"], folder, add_to_approved=True)
        except Exception as exc:
            QMessageBox.warning(self, "Change Folder", str(exc))
        self.refresh()

    def _copy_prompt_for_browser(self, rec: dict[str, Any]) -> None:
        self.runtime.engine.set_active_handoff_target(rec["provider"], rec["request_id"])
        text = rec["prompt"]
        if rec.get("aspect_ratio") and rec["aspect_ratio"] not in text:
            text = f"{text} -- aspect ratio {rec['aspect_ratio']}"
        QApplication.clipboard().setText(text)
        QMessageBox.information(
            self,
            "Prompt Copied",
            f"Copied prompt for {rec['request_id']} and set it as the active download capture target.",
        )

    def _focus_browser(self, rec: dict[str, Any]) -> None:
        self.runtime.engine.set_active_handoff_target(rec["provider"], rec["request_id"])
        self.runtime.submit_coro(self.runtime.browser_manager.open_or_focus(rec["provider"]))

    def _import_manual_image(self, req_id: str) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            f"Select Downloaded Image for {req_id}",
            str(Path.home() / "Downloads"),
            "Images (*.png *.jpg *.jpeg *.webp)",
        )
        if not file_path:
            return
        fut = self.runtime.submit_coro(
            self.runtime.engine.complete_manual_browser_request(req_id, Path(file_path), delete_source=False)
        )
        if fut is not None:
            def _done(f):
                try:
                    f.result()
                    self._import_done.emit(True, "")
                except Exception as exc:
                    self._import_done.emit(False, str(exc))
            fut.add_done_callback(_done)

    def _on_import_done(self, ok: bool, err: str) -> None:
        if not ok:
            QMessageBox.warning(self, "Import Failed", err)
        self.refresh()

    def refresh(self) -> None:
        self._clear_cards()
        awaiting = self.runtime.db.list_requests(statuses=["awaiting_approval"], limit=100)
        handoff = self.runtime.db.list_requests(
            statuses=["manual_browser_action_required", "approved", "generating", "downloading"],
            limit=50,
        )

        if not awaiting and not handoff:
            empty = QLabel("No requests are currently awaiting approval or active.")
            empty.setObjectName("MutedText")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setMinimumHeight(140)
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch(1)
            return

        if awaiting:
            lbl1 = QLabel(f"Awaiting Your Approval ({len(awaiting)})")
            lbl1.setObjectName("SectionTitle")
            self.list_layout.addWidget(lbl1)
            for rec in awaiting:
                self.list_layout.addWidget(self._make_pending_card(rec))

        if handoff:
            lbl2 = QLabel(f"Active / Browser Handoff Queue ({len(handoff)})")
            lbl2.setObjectName("SectionTitle")
            self.list_layout.addWidget(lbl2)
            for rec in handoff:
                self.list_layout.addWidget(self._make_pending_card(rec))

        self.list_layout.addStretch(1)

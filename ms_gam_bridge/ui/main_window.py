"""Main PySide6 desktop window with 9-page navigation, tray support, and live updates."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from ms_gam_bridge.app_info import APP_NAME, APP_VERSION, get_bundle_root
from ms_gam_bridge.ui.bridge_worker import BridgeRuntimeThread
from ms_gam_bridge.ui.pages.agents_page import AgentsPage
from ms_gam_bridge.ui.pages.approval_queue_page import ApprovalQueuePage
from ms_gam_bridge.ui.pages.dashboard_page import DashboardPage
from ms_gam_bridge.ui.pages.downloads_page import DownloadsPage
from ms_gam_bridge.ui.pages.gallery_page import GalleryPage
from ms_gam_bridge.ui.pages.generator_page import GeneratorPage
from ms_gam_bridge.ui.pages.history_page import HistoryPage
from ms_gam_bridge.ui.pages.providers_page import ProvidersPage
from ms_gam_bridge.ui.pages.settings_page import SettingsPage
from ms_gam_bridge.ui.theme import DARK_STYLESHEET


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.resize(1320, 840)
        self.setMinimumSize(1080, 700)

        icon_path = get_bundle_root() / "assets" / "icon.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self._force_quit = False
        self.runtime = BridgeRuntimeThread(self)
        self.runtime.engine_event.connect(self._on_engine_event)
        self.runtime.server_status.connect(self._on_server_status)
        self.runtime.ready.connect(self._refresh_current_and_badges)

        self._build_ui()
        self._init_tray(icon_path)
        self.runtime.start()

        self._periodic_timer = QTimer(self)
        self._periodic_timer.setInterval(4000)
        self._periodic_timer.timeout.connect(self._refresh_badges_only)
        self._periodic_timer.start()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(240)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(14, 18, 14, 16)
        sb.setSpacing(6)

        title = QLabel("MS GAM")
        title.setObjectName("AppTitle")
        sub = QLabel("IMAGE GENERATOR BRIDGE")
        sub.setObjectName("AppSubtitle")
        sb.addWidget(title)
        sb.addWidget(sub)
        sb.addSpacing(14)

        self.nav_buttons: list[QPushButton] = []
        nav_items = [
            "1. Dashboard",
            "2. Agent Connections",
            "3. Image Providers",
            "4. Approval Queue",
            "5. Image Generator",
            "6. Download Manager",
            "7. Image Gallery",
            "8. Generation History",
            "9. Settings",
        ]
        for idx, label in enumerate(nav_items):
            btn = QPushButton(label)
            btn.setObjectName("NavButton")
            btn.setProperty("active", "true" if idx == 0 else "false")
            btn.clicked.connect(lambda _c=False, i=idx: self.switch_page(i))
            self.nav_buttons.append(btn)
            sb.addWidget(btn)

        sb.addStretch(1)
        ver_lbl = QLabel(f"v{APP_VERSION} • Local Bridge")
        ver_lbl.setObjectName("AppSubtitle")
        sb.addWidget(ver_lbl)
        root.addWidget(sidebar)

        # Main Area (Header + Stack)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)

        header = QFrame()
        header.setObjectName("HeaderBar")
        header.setFixedHeight(52)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 8, 20, 8)
        self.server_lbl = QLabel("Starting local bridge...")
        self.server_lbl.setObjectName("MutedText")
        hl.addWidget(self.server_lbl)
        hl.addStretch(1)

        self.pending_pill = QPushButton("Pending Approvals: 0")
        self.pending_pill.clicked.connect(lambda: self.switch_page(3))
        hl.addWidget(self.pending_pill)
        right.addWidget(header)

        self.stack = QStackedWidget()
        self.pages = [
            DashboardPage(self.runtime),
            AgentsPage(self.runtime),
            ProvidersPage(self.runtime),
            ApprovalQueuePage(self.runtime),
            GeneratorPage(self.runtime),
            DownloadsPage(self.runtime),
            GalleryPage(self.runtime),
            HistoryPage(self.runtime),
            SettingsPage(self.runtime),
        ]
        self.pages[0].navigate_to.connect(self.switch_page)  # type: ignore[attr-defined]
        for p in self.pages:
            self.stack.addWidget(p)
        right.addWidget(self.stack, 1)

        root.addLayout(right, 1)

    def _init_tray(self, icon_path: Path) -> None:
        self.tray_icon: QSystemTrayIcon | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(self)
        if icon_path.exists():
            tray.setIcon(QIcon(str(icon_path)))
        tray.setToolTip(APP_NAME)
        menu = QMenu(self)
        show_act = QAction("Open Window", self)
        show_act.triggered.connect(self.bring_to_front)
        queue_act = QAction("Open Approval Queue", self)
        queue_act.triggered.connect(lambda: (self.bring_to_front(), self.switch_page(3)))
        quit_act = QAction("Quit Completely", self)
        quit_act.triggered.connect(self.quit_completely)
        menu.addAction(show_act)
        menu.addAction(queue_act)
        menu.addSeparator()
        menu.addAction(quit_act)
        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda reason: self.bring_to_front()
            if reason == QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
        tray.show()
        self.tray_icon = tray

    def bring_to_front(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def switch_page(self, index: int) -> None:
        if index < 0 or index >= len(self.pages):
            return
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setProperty("active", "true" if i == index else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._refresh_page(index)

    def _refresh_page(self, index: int) -> None:
        page = self.pages[index]
        if hasattr(page, "refresh"):
            page.refresh()  # type: ignore[attr-defined]
        self._refresh_badges_only()

    def _refresh_current_and_badges(self) -> None:
        self._refresh_page(self.stack.currentIndex())

    def _refresh_badges_only(self) -> None:
        counts = self.runtime.db.get_dashboard_counts()
        pending = counts.get("awaiting_approval", 0)
        handoff = counts.get("manual_browser_action_required", 0)
        self.pending_pill.setText(f"Pending Approvals: {pending}" + (f" | Browser Action: {handoff}" if handoff else ""))
        self.pending_pill.setStyleSheet(
            "background-color: #92400e; border-color: #f59e0b; color: #fef3c7; font-weight: 700;"
            if pending > 0
            else ""
        )
        self.nav_buttons[3].setText(f"4. Approval Queue ({pending})" if pending else "4. Approval Queue")

    def _on_server_status(self, running: bool, message: str) -> None:
        color = "#10b981" if running else "#ef4444"
        self.server_lbl.setText(f"Bridge Server: {message}")
        self.server_lbl.setStyleSheet(f"color: {color}; font-weight: 600; font-size: 12px;")

    def _on_engine_event(self, event_type: str, payload: dict) -> None:
        self._refresh_current_and_badges()
        if event_type == "request_created" and self.tray_icon is not None:
            req_id = payload.get("request_id", "")
            agent = payload.get("requesting_agent", "agent")
            self.tray_icon.showMessage(
                "Approval Required",
                f"{req_id} submitted by {agent}. Click to review & approve.",
                QSystemTrayIcon.MessageIcon.Information,
                4000,
            )

    def quit_completely(self) -> None:
        self._force_quit = True
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        cfg = self.runtime.config_manager.get()
        if not self._force_quit and cfg.minimize_to_tray and self.tray_icon is not None:
            event.ignore()
            self.hide()
            self.tray_icon.showMessage(
                APP_NAME,
                "Running in system tray so Claude Code & Antigravity stay connected.",
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )
            return

        self._periodic_timer.stop()
        if self.tray_icon is not None:
            self.tray_icon.hide()
        self.runtime.shutdown()
        event.accept()
        QApplication.quit()

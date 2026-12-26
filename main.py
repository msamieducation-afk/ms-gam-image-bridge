"""Desktop GUI entrypoint for MS GAM Image Generator Bridge."""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import Qt
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from ms_gam_bridge.app_info import APP_NAME, get_logs_dir
from ms_gam_bridge.core.config import ConfigManager
from ms_gam_bridge.ui.main_window import MainWindow
from ms_gam_bridge.ui.theme import DARK_STYLESHEET

INSTANCE_SOCKET_NAME = "MS_GAM_Image_Generator_Bridge_SingleInstance"


def _configure_logging() -> None:
    log_file = get_logs_dir() / "app.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
    )


def main() -> int:
    _configure_logging()
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(DARK_STYLESHEET)

    # Single-instance check: focus running window if already open
    probe = QLocalSocket()
    probe.connectToServer(INSTANCE_SOCKET_NAME)
    if probe.waitForConnected(400):
        probe.write(b"SHOW")
        probe.flush()
        probe.waitForBytesWritten(300)
        probe.disconnectFromServer()
        return 0

    QLocalServer.removeServer(INSTANCE_SOCKET_NAME)
    ipc_server = QLocalServer()
    ipc_server.listen(INSTANCE_SOCKET_NAME)

    win = MainWindow()

    def _on_new_instance_conn() -> None:
        sock = ipc_server.nextPendingConnection()
        if sock:
            sock.waitForReadyRead(300)
            sock.close()
        win.bring_to_front()

    ipc_server.newConnection.connect(_on_new_instance_conn)

    cfg = ConfigManager().get()
    if cfg.start_minimized:
        win.hide()
    else:
        win.show()

    exit_code = app.exec()
    ipc_server.close()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())

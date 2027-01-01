# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import os
import signal
import sys
from pathlib import Path

# Ensure pyqtgraph binds strictly to PySide6 before any Qt or pyqtgraph imports
os.environ.setdefault("PYQTGRAPH_QT_LIB", "PySide6")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

import config
import icons
import theme
from console import ConsoleManager
from ui import RelaiquaryApp


def ensure_desktop_integration():
    """Generates the .desktop file dynamically so Wayland finds the application icon."""
    if not sys.platform.startswith("linux"):
        return

    desktop_dir = Path.home() / ".local" / "share" / "applications"
    desktop_dir.mkdir(parents=True, exist_ok=True)
    desktop_file = desktop_dir / "relaiquary.desktop"

    pixi_env = os.environ.get("PIXI_ENVIRONMENT_NAME", "").strip()
    run_cmd = (
        f"pixi run -e {pixi_env} start"
        if pixi_env and pixi_env != "default" and pixi_env.replace("-", "_").isidentifier()
        else "pixi run start"
    )
    # Login shell ensures ~/.pixi/bin is resolved when launched outside an interactive terminal
    exec_cmd = f"bash -lc 'cd \"{config.PROJECT_ROOT}\" && {run_cmd}'"

    desktop_content = f"""[Desktop Entry]
Name=Relaiquary
Exec={exec_cmd}
Icon={config.LOGO_PATH}
Type=Application
Terminal=false
"""
    desktop_file.write_text(desktop_content, encoding="utf-8")


if __name__ == "__main__":
    app = QApplication(sys.argv)

    console_manager = ConsoleManager()
    console_manager.install()

    exit_code = 0
    try:
        # Auto-configure Linux desktop integration before GUI initialization
        ensure_desktop_integration()

        theme.apply_theme(app)
        app.setWindowIcon(icons.load_svg_app_icon(config.LOGO_PATH))
        app.setDesktopFileName("relaiquary")

        print("Relaiquary: Initializing Memory Sanctum...")
        window = RelaiquaryApp(console_manager=console_manager)

        # Allow Ctrl+C in terminal to close the window cleanly (triggering VRAM cleanup)
        def _handle_sigint(_sig, _frame):
            window.close()

        signal.signal(signal.SIGINT, _handle_sigint)
        sigint_timer = QTimer()
        sigint_timer.start(250)
        sigint_timer.timeout.connect(lambda: None)

        window.show()
        exit_code = app.exec()
    finally:
        console_manager.uninstall()

    sys.exit(exit_code)
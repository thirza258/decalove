"""``python -m desktop`` (or the packaged DecaLove binary).

One binary serves both processes: with ``--engine`` it is the engine sidecar, which never
imports Qt (and so never shows up as a second app); otherwise it is the window, which
launches that sidecar and talks to it over the local socket.
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--engine" in argv:
        argv.remove("--engine")
        from engine.__main__ import main as engine_main

        return engine_main(argv)

    import argparse

    parser = argparse.ArgumentParser(prog="decalove")
    parser.add_argument("--data-dir", default=None, help="where stories, settings and art are kept")
    parser.add_argument("--version", action="store_true")
    args, qt_args = parser.parse_known_args(argv)
    from desktop import __version__

    if args.version:
        print(f"DecaLove {__version__}")
        return 0

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from desktop.ui.main_window import MainWindow

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("DecaLove")
    app.setApplicationVersion(__version__)
    window = MainWindow(args.data_dir)
    window.show()
    window.start()
    return app.exec()


if __name__ == "__main__":
    # PyInstaller on Windows/macOS re-executes the binary for multiprocessing helpers.
    import multiprocessing

    multiprocessing.freeze_support()
    sys.exit(main())

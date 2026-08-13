"""
PRELOT-Video-Architect - Entry point
----------------------------------------
Launches the storyboard / prompt-architect desktop UI.

Run:
    .venv\\Scripts\\python.exe main.py
"""

import sys

from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("PRELOT-Video-Architect")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

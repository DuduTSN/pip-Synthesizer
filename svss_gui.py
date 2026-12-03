#!/usr/bin/env python3
"""Lança só a aba SVSS (TSDevKit) numa janela própria."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor"))

from PySide6.QtWidgets import QApplication, QMainWindow
from ui.svss_tab import SVSSTab

def main():
    app = QApplication(sys.argv)
    win = QMainWindow()
    win.setWindowTitle("SVSS — TSDevKit")
    win.resize(900, 700)
    win.setCentralWidget(SVSSTab())
    win.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()

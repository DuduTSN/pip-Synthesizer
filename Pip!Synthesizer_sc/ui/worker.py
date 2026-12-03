from PySide6.QtCore import QThread, Signal


class Worker(QThread):
    """Corre fn(*args, progress=callable) numa thread e devolve o resultado."""
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int)

    def __init__(self, fn, *args, parent=None):
        super().__init__(parent)
        self.fn, self.args = fn, args

    def run(self):
        try:
            self.done.emit(self.fn(*self.args, progress=lambda a, b: self.progress.emit(a, b)))
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"{type(e).__name__}: {e}")

from PySide6.QtCore import QThread, Signal


class Worker(QThread):
    """Corre fn(*args, progress=callable) numa thread e devolve o resultado."""
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int)
    chunk = Signal(object)

    def __init__(self, fn, *args, parent=None):
        super().__init__(parent)
        self.fn, self.args = fn, args
        self.chunked = False

    def enable_chunks(self):
        self.chunked = True
        return self

    def run(self):
        try:
            progress = lambda a, b: self.progress.emit(a, b)
            if self.chunked:
                self.done.emit(self.fn(*self.args, progress=progress, chunk_callback=lambda value: self.chunk.emit(value)))
            else:
                self.done.emit(self.fn(*self.args, progress=progress))
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"{type(e).__name__}: {e}")

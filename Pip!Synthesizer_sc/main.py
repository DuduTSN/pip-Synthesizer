import os
import sys
import traceback

# Garante que «core» e «ui» são encontrados, qualquer que seja a pasta de onde se corre
# (duplo-clique, outro cwd, ou executável do PyInstaller).
BASE_DIR = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
if not getattr(sys, "frozen", False):
    os.chdir(BASE_DIR)

# Idioma guardado (puro Python, sem Qt): serve também para as mensagens de erro de arranque.
try:
    from core import i18n
    from core.settings import Settings
    _SETTINGS = Settings()
    i18n.set_language(_SETTINGS.get("language"))
    tr = i18n.tr
except Exception:  # noqa: BLE001
    _SETTINGS = None

    def tr(text, **kw):
        return text.format(**kw) if kw else text

LOG_DIR = os.path.join(os.path.expanduser("~"), ".pip_synth")
LOG_FILE = os.path.join(LOG_DIR, "crash.log")


def _report_crash(exc_type, exc, tb):
    """Em vez de a janela desaparecer sem explicação, grava o erro e mostra-o."""
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError:
        pass
    try:
        sys.stderr.write(text)
    except Exception:  # noqa: BLE001  (pythonw / exe sem consola: stderr é None)
        pass
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
        if QApplication.instance() is not None:
            box = QMessageBox(QMessageBox.Critical, tr("pip!Synthesizer – erro"),
                              tr("Ocorreu um erro inesperado.\nDetalhes gravados em:\n") + LOG_FILE)
            box.setDetailedText(text)
            box.exec()
    except Exception:  # noqa: BLE001
        pass


sys.excepthook = _report_crash

try:
    from PySide6.QtCore import (QElapsedTimer, QEasingCurve, QLibraryInfo, QLocale, QPropertyAnimation,
                                QTimer, QTranslator)
    from PySide6.QtWidgets import QApplication

    from ui import branding, theme
    from ui.splash import Splash
except Exception:  # noqa: BLE001
    _report_crash(*sys.exc_info())
    if os.name == "nt":  # sem PySide6 etc.: mostra uma caixa nativa
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            0, tr("Falta instalar dependências ou há um erro de importação.\n\n"
                  "Corra «iniciar.bat» (instala tudo) ou veja:\n") + LOG_FILE,
            "pip!Synthesizer", 0x10)
    sys.exit(1)


def _install_qt_translations(app):
    """Botões e diálogos padrão do Qt (Guardar, Cancelar, ficheiros, cores) no idioma escolhido."""
    code = i18n.language()
    if code == "en":
        return
    try:
        path = QLibraryInfo.path(QLibraryInfo.TranslationsPath)
        for base in ("qtbase", "qt"):
            tl = QTranslator(app)
            if tl.load(QLocale(code), base, "_", path):
                app.installTranslator(tl)
    except Exception:  # noqa: BLE001  (sem ficheiros de tradução: fica em inglês nos diálogos do Qt)
        pass


def main():
    if os.name == "nt":  # ícone próprio na barra de tarefas (em vez do do Python)
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("pip.synthesizer.1")
        except Exception:  # noqa: BLE001
            pass
    app = QApplication(sys.argv)
    app.setApplicationName("pip!Synthesizer")
    app.setWindowIcon(branding.app_icon())
    settings = _SETTINGS or Settings()
    i18n.set_language(settings.get("language"))
    _install_qt_translations(app)
    theme.apply(app, settings.get("theme"))

    clock = QElapsedTimer()
    clock.start()
    splash = Splash() if settings.get("show_splash") else None
    if splash:
        splash.show()

    def step(value, text):
        if splash:
            splash.set_progress(value, text)
        app.processEvents()

    step(0.10, tr("A iniciar…"))
    step(0.30, tr("A carregar motor de síntese…"))
    import core.resamplers  # noqa: F401  (scipy)
    step(0.55, tr("A carregar cantores…"))
    from core.library import Library
    library = Library()
    step(0.68, tr("A carregar suplementos…"))
    from core import ext
    ext_errors = ext.init(library)
    step(0.80, tr("A preparar a interface…"))
    from ui.main_window import MainWindow
    win = MainWindow(settings, library)
    step(1.00, tr("Pronto!"))
    if ext_errors:   # suplementos com erro ficam na lista, mas avisa-se (e guarda-se no log)
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write("suplementos:\n" + "\n".join("  " + e for e in ext_errors) + "\n")
        except OSError:
            pass
        win.statusBar().showMessage(tr("Suplementos com problemas: {n} (ver {log})",
                                       n=len(ext_errors), log=LOG_FILE), 12000)

    def finish():
        animate = settings.get("animations")
        if animate:
            win.setWindowOpacity(0.0)
        win.show()
        win.show_home()
        if animate:
            anim = QPropertyAnimation(win, b"windowOpacity", win)
            anim.setDuration(350)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.OutQuad)
            anim.start()
            win._intro = anim
        if splash:
            splash.fade_out(300) if animate else splash.close()
        QTimer.singleShot(700, win.maybe_show_whatsnew)

    QTimer.singleShot(max(0, 1900 - clock.elapsed()) if splash else 0, finish)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

"""Temas da aplicação: paleta + QSS global + cores usadas pelos widgets pintados à mão."""
from __future__ import annotations

from dataclasses import dataclass
from string import Template

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette


@dataclass(frozen=True)
class Theme:
    id: str
    label: str
    dark: bool
    bg: str
    panel: str
    panel2: str
    text: str
    dim: str
    accent: str
    accent2: str
    border: str
    lcd_bg: str
    lcd_fg: str
    roll_bg: str
    key_white: str
    key_black: str
    grid: str
    playhead: str
    splash: tuple
    row_sat: float
    row_light: float

    def row_color(self, pitch_class: int, black: bool) -> QColor:
        """Cor da linha do piano roll: um tom por nota (como na referência), pretas mais escuras."""
        h = ((pitch_class * 30 + 20) % 360) / 360.0
        light = self.row_light * (0.82 if (black and self.dark) else 0.93 if black else 1.0)
        return QColor.fromHslF(h, self.row_sat, min(light, 0.97))


THEMES = [
    # Estúdio (predefinido): grafite quente, laranja de marcador e dourado discreto.
    Theme("noite", "Estúdio", True, "#17191d", "#23262c", "#2d3037", "#f4f1e8", "#aaa99f",
          "#df6a43", "#e0b84d", "#3b3d44", "#111216", "#d1c78e", "#1c1f24", "#f0eddf",
          "#32343a", "#f7f4eb", "#25282e", ("#3a3f48", "#df6a43", "#e0b84d"),
          0.18, 0.25),
    # Verde: o mesmo desenho em verde
    Theme("verde", "Verde", True, "#0f1a15", "#162620", "#20372c", "#e8f6ee", "#8fb09f", "#2fcf7a",
          "#b6e24a", "#2d4b3c", "#07110c", "#b9f25c", "#12211b", "#e4f3ea", "#1a2d24", "#ffffff",
          "#ffffff", ("#14573a", "#25935f", "#8bdc86"), 0.45, 0.27),
    Theme("claro", "Claro", False, "#eef0f8", "#ffffff", "#e4e8f5", "#25283d", "#6b7191", "#ff4f8b",
          "#2bb5e6", "#cfd5ea", "#1f2233", "#ffc247", "#ffffff", "#ffffff", "#3a3d52", "#5b6288",
          "#ff4f8b", ("#ff7eb3", "#7c6cf0", "#4dd0e1"), 0.70, 0.88),
    Theme("sakura", "Sakura", False, "#fff1f6", "#ffffff", "#ffe0ec", "#4a2a3a", "#a06a82", "#e8467c",
          "#9b6bff", "#f3c3d6", "#3b1530", "#ff9ad5", "#fff8fb", "#ffffff", "#6a3a52", "#b06a88",
          "#e8467c", ("#ff9ac1", "#c78bff", "#ffd3a5"), 0.80, 0.90),
    Theme("ciano", "Ciano", True, "#0e1726", "#14233a", "#1b3050", "#e6f4ff", "#8fb0d0", "#00d4ff",
          "#7cffcb", "#27456b", "#06120d", "#6dff9c", "#0f1c30", "#dbeaf7", "#16263d", "#8fb8e8",
          "#7cffcb", ("#00d4ff", "#3b82f6", "#7cffcb"), 0.50, 0.24),
    Theme("classico", "Clássico (cinza + laranja)", True, "#2b2c30", "#36373d", "#43444b", "#ececec",
          "#a3a4ab", "#ff9f1a", "#7ac7ff", "#55565e", "#1a1305", "#ffa51f", "#3a3b41", "#f2f2f2",
          "#2a2a2e", "#ffffff", "#ffffff", ("#ff9f1a", "#ff5d5d", "#7ac7ff"), 0.30, 0.42),
]
_BY_ID = {t.id: t for t in THEMES}
_current = THEMES[0]


class _Bus(QObject):
    changed = Signal()


bus = _Bus()


def current() -> Theme:
    return _current


def get(theme_id: str) -> Theme:
    return _BY_ID.get(theme_id, THEMES[0])


def register(t: Theme) -> None:
    """Regista um tema novo (vem de um suplemento .pipsynth da pasta ext/)."""
    global _current
    _BY_ID[t.id] = t
    if t not in THEMES:
        THEMES.append(t)
    if _current.id not in _BY_ID:        # o tema ativo foi removido entretanto
        _current = THEMES[0]


def unregister(theme_id: str) -> bool:
    """Remove um tema (suplemento desativado). Devolve True se era o tema ativo."""
    global _current
    t = _BY_ID.pop(theme_id, None)
    if t is None:
        return False
    if t in THEMES:
        THEMES.remove(t)
    was_current = _current.id == theme_id
    if was_current:
        _current = THEMES[0]
    return was_current


QSS = Template("""
QWidget { color: $text; font-family: "Segoe UI", "Bahnschrift", sans-serif; font-size: 10pt; }
QMainWindow, QDialog, QWidget#page { background: $bg; }
QToolTip { background: $panel2; color: $text; border: 1px solid $accent; padding: 4px; }
QMenuBar { background: $panel; color: $text; }
QMenuBar::item { padding: 5px 10px; background: transparent; border-radius: 5px; }
QMenuBar::item:selected { background: $accent; color: white; }
QMenu { background: $panel; border: 1px solid $border; padding: 4px; }
QMenu::item { padding: 6px 22px; border-radius: 5px; }
QMenu::item:selected { background: $accent; color: white; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }
QStatusBar { background: $panel; color: $dim; }

QPushButton { background: $panel2;
  border: 1px solid $border; border-radius: 6px; padding: 6px 14px; }
QPushButton:hover { border-color: $accent; }
QPushButton:pressed, QPushButton:checked { background: $accent; color: white; border-color: $accent; }
QPushButton:disabled { color: $dim; }
QPushButton#primary { background: $accent;
  color: white; font-weight: 600; border: none; }
QPushButton#primary:hover { border: 2px solid white; }
QPushButton#card { min-height: 92px; font-size: 12pt; border-radius: 16px; padding: 10px 18px; }
QPushButton#card:hover { background: $accent;
  color: white; border: none; }
QPushButton#nav { text-align: left; padding: 10px 14px; border: none; border-radius: 7px;
  background: transparent; font-size: 11pt; }
QPushButton#nav:hover { background: $panel2; }
QPushButton#nav:checked { background: $accent;
  color: white; font-weight: 600; }
QFrame#homeDivider { background: $border; max-height: 1px; }
QLabel#homeTitle { color: $text; font-size: 23pt; font-weight: 600; }
QLabel#homeRecentTitle { color: $text; font-size: 12pt; font-weight: 600; }
QLabel#homeMuted { color: $dim; }
QPushButton#homePrimary { background: $accent; color: white; border: none; border-radius: 9px;
  padding: 11px 18px; font-size: 11pt; font-weight: 700; }
QPushButton#homePrimary:hover { background: $accent2; border: none; }
QPushButton#homeSecondary { background: $panel2; color: $text; border: 1px solid $border;
  border-radius: 5px; padding: 8px 12px; }
QPushButton#homeSecondary:hover { border-color: $accent; color: $accent; }
/* --- menu principal (ecrã inicial) --- */
QPushButton#texBtn { border: none; background: transparent; padding: 0; }
QPushButton#linkBtn { background: transparent; border: none; color: $accent; padding: 3px 6px;
  font-size: 10pt; }
QPushButton#linkBtn:hover { color: $accent2; text-decoration: underline; }
QLabel#pageHeading { color: $text; font-size: 20pt; font-weight: 700; }
QLabel#infoHeading { color: $text; font-size: 15pt; font-weight: 700; }
QLabel#sectionTitle { color: $accent; font-size: 10pt; font-weight: 700; }
QLabel#menuHint { color: $dim; font-size: 9pt; }
/* --- página Tools (devkit SVS, definições, suplementos) --- */
QTabWidget#tools { background: transparent; }
QTabWidget#tools::pane { border: 1px solid $border; border-radius: 8px; background: $panel; }
QTabWidget#tools::tab-bar { left: 8px; }
QTabBar::tab { background: $panel2; color: $text; border: 1px solid $border; border-bottom: none;
  border-top-left-radius: 8px; border-top-right-radius: 8px; padding: 8px 18px; margin-right: 3px;
  font-size: 10pt; }
QTabBar::tab:selected { background: $panel; color: $accent; font-weight: 600; }
QTabBar::tab:hover { color: $accent; border-color: $accent; }
QPushButton#compactTool { background: transparent; color: $text; border: 1px solid $border;
  border-radius: 8px; padding: 5px 9px; font-size: 9pt; }
QPushButton#compactTool:hover { border-color: $accent; color: $accent; }
QPushButton#compactTool:checked { background: $accent; color: white; border-color: $accent; }
QFrame#rollToolbar { background: $panel; border: 1px solid $border; border-radius: 4px; }
QFrame#rollDivider { background: $border; }
QLabel#rollToolbarLabel { color: $dim; font-size: 8pt; font-weight: 700; letter-spacing: 1px; }
QPushButton#homeText { background: transparent; border: none; color: $accent; padding: 4px 2px; }
QPushButton#homeText:hover { border: none; color: $accent2; }
QListWidget#recentList { background: transparent; border: none; border-radius: 0; padding: 0; }
QListWidget#recentList::item { background: transparent; border: none; border-bottom: 1px solid $border;
  border-radius: 0; padding: 11px 8px; margin: 0; }
QListWidget#recentList::item:hover { background: $panel; color: $text; }
QListWidget#recentList::item:selected { background: $panel2; color: $text; border-bottom: 1px solid $accent; }
QPushButton#tbtn { min-width: 42px; max-width: 42px; min-height: 42px; max-height: 42px;
  border-radius: 21px; font-size: 15pt; padding: 0; }
QPushButton#tbtn:hover { background: $accent; color: white; }
QPushButton#toolbtn { min-width: 32px; max-width: 32px; min-height: 32px; max-height: 32px; padding: 0;
  border-radius: 5px; }
QPushButton#toolbtn:checked { background: $accent; border-color: $accent; }
QFrame#enginebox { background: $lcd_bg; border: 1px solid $border; border-radius: 10px; }
#enginebox QLabel { color: $text; background: transparent; font-size: 9pt; }
QFrame#portraitpanel { background: $panel; border: 1px solid $border; border-radius: 14px; }
#portraitpanel QLabel { background: transparent; color: $text; font-weight: 600; }
QPushButton#addtrack { border-radius: 0; border: none; border-top: 1px solid $border; background: $panel;
  color: $accent; font-weight: 600; }

QToolButton { background: $panel2; border: 1px solid $border; border-radius: 4px; padding: 0;
  font-size: 8pt; font-weight: 700; }
QToolButton:hover { border-color: $accent; }
QToolButton#mute:checked { background: #ff9f43; color: #222; border-color: #ff9f43; }
QToolButton#solo:checked { background: #4cd964; color: #222; border-color: #4cd964; }

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit { background: $panel2; border: 1px solid $border;
  border-radius: 6px; padding: 4px 8px; selection-background-color: $accent; }
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QLineEdit:focus { border-color: $accent; }
QComboBox QAbstractItemView { background: $panel; selection-background-color: $accent; border: 1px solid $border; }
QGroupBox { border: 1px solid $border; border-radius: 10px; margin-top: 14px; padding-top: 12px; background: $panel; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: $accent; font-weight: 600; }
QListWidget { background: $panel; border: 1px solid $border; border-radius: 10px; padding: 4px; outline: none; }
QListWidget::item { padding: 9px; border-radius: 7px; }
QListWidget::item:hover { background: $panel2; }
QListWidget::item:selected { background: $accent; color: white; }
QCheckBox::indicator { width: 18px; height: 18px; border-radius: 5px; border: 1px solid $border; background: $panel2; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 11px; margin: 0; }
QScrollBar::handle:vertical { background: $border; border-radius: 5px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: $accent; }
QScrollBar:horizontal { background: transparent; height: 11px; margin: 0; }
QScrollBar::handle:horizontal { background: $border; border-radius: 5px; min-width: 28px; }
QScrollBar::handle:horizontal:hover { background: $accent; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QSlider::groove:horizontal { height: 4px; background: $border; border-radius: 2px; }
QSlider::sub-page:horizontal { background: $accent; border-radius: 2px; }
QSlider::handle:horizontal { background: white; border: 2px solid $accent; width: 10px; height: 10px;
  margin: -5px 0; border-radius: 7px; }
QProgressBar, QProgressDialog { background: $panel; }
QProgressBar { border: 1px solid $border; border-radius: 6px; text-align: center; }
QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 $accent, stop:1 $accent2); border-radius: 5px; }
QSplitter::handle { background: $border; }
QSplitter::handle:vertical { height: 4px; }
QFrame#panel { background: $panel; border: 1px solid $border; border-radius: 12px; }
QFrame#nav { background: $panel; border-right: 1px solid $border; }

QFrame#transport { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 $panel2, stop:1 $panel);
  border: 1px solid $border; border-bottom: 3px solid $accent; border-radius: 12px; }
QFrame#lcd { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 $lcd_bg, stop:1 $lcd_bg);
  border: 2px solid $border; border-radius: 10px; }
#lcd QLabel { color: $lcd_fg; font-family: Consolas, "Courier New", monospace; font-size: 17pt; font-weight: bold; background: transparent; }
#lcd QLabel#cap { font-size: 7pt; font-family: inherit; color: $lcd_fg; }
#lcd QComboBox { background: transparent; color: $lcd_fg; border: none; padding: 0;
  font-family: Consolas, "Courier New", monospace; font-size: 17pt; font-weight: bold; }
#lcd QComboBox QAbstractItemView { background: $lcd_bg; color: $lcd_fg; }
#lcd QLineEdit#bpm { background: transparent; color: $lcd_fg; border: none; border-bottom: 1px dashed $lcd_fg;
  border-radius: 0; padding: 0 2px; margin: 0; selection-background-color: $accent; selection-color: #ffffff;
  font-family: Consolas, "Courier New", monospace; font-size: 17pt; font-weight: bold; }
#lcd QLineEdit#bpm:hover, #lcd QLineEdit#bpm:focus { border-bottom: 1px solid $accent; }
""")


def build_qss(t: Theme) -> str:
    return QSS.safe_substitute({k: getattr(t, k) for k in (
        "bg", "panel", "panel2", "text", "dim", "accent", "accent2", "border", "lcd_bg", "lcd_fg")})


def apply(app, theme_id: str):
    global _current
    t = get(theme_id)
    _current = t
    app.setStyle("Fusion")
    families = set(QFontDatabase.families())
    ui_family = "Segoe UI" if "Segoe UI" in families else \
        "Bahnschrift" if "Bahnschrift" in families else app.font().family()
    app.setFont(QFont(ui_family, 10))
    p = QPalette()
    for role, col in ((QPalette.Window, t.bg), (QPalette.WindowText, t.text), (QPalette.Base, t.panel),
                      (QPalette.AlternateBase, t.panel2), (QPalette.Text, t.text),
                      (QPalette.Button, t.panel2), (QPalette.ButtonText, t.text),
                      (QPalette.Highlight, t.accent), (QPalette.HighlightedText, "#ffffff"),
                      (QPalette.ToolTipBase, t.panel2), (QPalette.ToolTipText, t.text)):
        p.setColor(role, QColor(col))
    app.setPalette(p)
    app.setStyleSheet(build_qss(t))
    bus.changed.emit()

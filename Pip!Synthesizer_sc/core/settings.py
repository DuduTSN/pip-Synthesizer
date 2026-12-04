"""Definições da aplicação (tema, projetos recentes, cantor padrão…) em ~/.pip_synth/settings.json."""
from __future__ import annotations

import json
import os

DATA_DIR = os.path.join(os.path.expanduser("~"), ".pip_synth")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
DEFAULTS = {"theme": "noite", "recent": [], "default_singer": "", "show_splash": True,
            "animations": True, "language": "pt", "whatsnew_seen": "",
            "portrait_mode": "roll",       # retrato do cantor: "roll" = sobre o piano roll, "panel" = painel lateral
            "portrait_opacity": 100}       # opacidade do retrato (%)


class Settings:
    def __init__(self):
        self.data = dict(DEFAULTS)
        self.load()

    def load(self):
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                self.data.update(json.load(f))
        except (OSError, ValueError):
            pass

    def save(self):
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
        except OSError:
            pass

    def get(self, key):
        return self.data.get(key, DEFAULTS.get(key))

    def set(self, key, value):
        self.data[key] = value
        self.save()

    @property
    def recent(self) -> list[str]:
        return list(self.data.get("recent", []))

    def add_recent(self, path: str):
        path = os.path.abspath(path)
        r = [p for p in self.recent if p != path]
        self.set("recent", [path] + r[:11])

    def remove_recent(self, path: str):
        self.set("recent", [p for p in self.recent if p != path])

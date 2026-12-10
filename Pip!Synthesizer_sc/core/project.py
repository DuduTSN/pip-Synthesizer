"""Formato .chrproject (v2): JSON com várias faixas; abre também projetos v1 (uma faixa).

Suporta faixas SONG (canto com piano roll) e TALK (fala com editor de frases).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Literal

from core.i18n import tr

FORMAT = "chrproject"
VERSION = 2
TRACK_COLORS = ["#ffd23f", "#ff6b9d", "#4cc9f0", "#7bd88f", "#b583ff", "#ff9f43", "#5eead4",
                "#f87171"]

TrackType = Literal["song", "talk"]


@dataclass
class Note:
    start: float   # beats
    length: float  # beats
    pitch: int     # MIDI (60 = C4)
    lyric: str = "a"
    phonemes: str = ""   # fonemas à mão (vazio = automático), ex.: «k a»
    cons: float = 1.0    # multiplicador da duração da consonante

    @property
    def end(self) -> float:
        return self.start + self.length


@dataclass
class Phrase:
    """Uma frase de fala (TALK VOICE).

    - text: texto a sintetizar
    - pause_after: pausa em segundos depois desta frase
    - speed: multiplicador de velocidade (1.0 = normal)
    - pitch: deslocamento de pitch em semitons (0 = tom natural do voicebank)
    - emphasis: 0.0–1.0 (ênfase / energia)
    """
    text: str = ""
    pause_after: float = 0.35
    speed: float = 1.0
    pitch: float = 0.0
    emphasis: float = 0.5

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Phrase":
        return cls(
            text=str(d.get("text", "")),
            pause_after=float(d.get("pause_after", 0.35)),
            speed=float(d.get("speed", 1.0)),
            pitch=float(d.get("pitch", 0.0)),
            emphasis=float(d.get("emphasis", 0.5)),
        )


@dataclass
class Track:
    name: str = field(default_factory=lambda: tr("Faixa 1"))
    singer_name: str = ""
    singer_path: str = ""
    color: str = TRACK_COLORS[0]
    volume: float = 1.0   # 0..1.5
    pan: float = 0.0      # -1..1
    mute: bool = False
    solo: bool = False
    track_type: TrackType = "song"   # "song" | "talk"
    gender: float = 0.0   # timbre da voz em semitons: − grave / + agudo (formantes; 0 = original)
    notes: list[Note] = field(default_factory=list)
    pitch: list = field(default_factory=list)   # curva de pitch desenhada: [[beat, cêntimos], …]
    phrases: list[Phrase] = field(default_factory=list)  # só usado em track_type == "talk"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["notes"] = [asdict(n) for n in sorted(self.notes, key=lambda n: n.start)]
        d["phrases"] = [p.to_dict() for p in self.phrases]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Track":
        ttype = d.get("track_type", "song")
        if ttype not in ("song", "talk"):
            ttype = "song"
        return cls(
            name=d.get("name", "Faixa"),
            singer_name=d.get("singer_name", ""),
            singer_path=d.get("singer_path", ""),
            color=d.get("color", TRACK_COLORS[0]),
            volume=float(d.get("volume", 1.0)),
            pan=float(d.get("pan", 0.0)),
            mute=bool(d.get("mute", False)),
            solo=bool(d.get("solo", False)),
            track_type=ttype,
            gender=float(d.get("gender", 0.0)),
            notes=[Note(float(n["start"]), float(n["length"]), int(n["pitch"]),
                        str(n.get("lyric", "a")), str(n.get("phonemes", "")),
                        float(n.get("cons", 1.0))) for n in d.get("notes", [])],
            pitch=[[float(b), float(c)] for b, c in d.get("pitch", [])],
            phrases=[Phrase.from_dict(p) for p in d.get("phrases", [])],
        )


@dataclass
class Project:
    name: str = field(default_factory=lambda: tr("Sem título"))
    tempo: float = 120.0
    beats_per_bar: int = 4
    engine: dict = field(default_factory=dict)  # phonemizer/resampler/opções
    tracks: list[Track] = field(default_factory=lambda: [Track()])

    @property
    def end_beat(self) -> float:
        # Para faixas de canto usamos notas; para fala usamos uma estimativa simples
        ends = []
        for t in self.tracks:
            if t.track_type == "song":
                ends.extend(n.end for n in t.notes)
            else:
                # Estimativa grosseira: ~0.4 s por sílaba + pausas (convertido para beats)
                total_sec = 0.0
                for p in t.phrases:
                    # aproximação muito simples
                    total_sec += max(0.8, len(p.text.split()) * 0.35) / max(p.speed, 0.3)
                    total_sec += p.pause_after
                ends.append(total_sec * (self.tempo / 60.0))
        return max(ends) if ends else 0.0

    def new_track(self, singer_name: str = "", singer_path: str = "",
                  track_type: TrackType = "song") -> Track:
        i = len(self.tracks)
        t = Track(
            name=tr("Faixa {n}", n=i + 1),
            singer_name=singer_name,
            singer_path=singer_path,
            color=TRACK_COLORS[i % len(TRACK_COLORS)],
            track_type=track_type,
        )
        self.tracks.append(t)
        return t

    def to_dict(self) -> dict:
        return {
            "format": FORMAT,
            "version": VERSION,
            "name": self.name,
            "tempo": self.tempo,
            "beats_per_bar": self.beats_per_bar,
            "engine": self.engine,
            "tracks": [t.to_dict() for t in self.tracks],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Project":
        if d.get("format") != FORMAT:
            raise ValueError(tr("Não é um ficheiro .chrproject válido."))
        if int(d.get("version", 1)) > VERSION:
            raise ValueError(tr("Projeto criado por uma versão mais recente."))
        if "tracks" in d:
            tracks = [Track.from_dict(t) for t in d["tracks"]] or [Track()]
        else:  # v1: notas e cantor ao nível do projeto
            tracks = [Track.from_dict({
                "name": "Faixa 1",
                "singer_name": d.get("singer_name", ""),
                "singer_path": d.get("singer_path", ""),
                "notes": d.get("notes", []),
                "track_type": "song",
            })]
        return cls(
            name=d.get("name", "Sem título"),
            tempo=float(d.get("tempo", 120)),
            beats_per_bar=int(d.get("beats_per_bar", 4)),
            engine=dict(d.get("engine", {})),
            tracks=tracks,
        )

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=1)

    @classmethod
    def load(cls, path: str) -> "Project":
        with open(path, "r", encoding="utf-8") as f:
            return cls.from_dict(json.load(f))

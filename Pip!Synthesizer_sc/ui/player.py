"""Reprodução de áudio estéreo com QAudioSink (adapta-se ao formato do dispositivo)."""
from __future__ import annotations

from math import gcd

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QElapsedTimer, QIODevice, QObject, QTimer, Signal
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSink, QMediaDevices
from scipy.signal import resample_poly
from threading import Lock

from core.i18n import tr


class _StreamingAudioDevice(QIODevice):
    """Dispositivo de áudio que recebe blocos renderizados enquanto a síntese continua."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._data = bytearray()
        self._done = False
        self._lock = Lock()

    def append(self, raw: bytes):
        if not raw:
            return
        with self._lock:
            self._data.extend(raw)
        self.readyRead.emit()

    def finish(self):
        with self._lock:
            self._done = True

    def isSequential(self):
        return True

    def bytesAvailable(self):
        with self._lock:
            return len(self._data) + super().bytesAvailable()

    def size(self):
        with self._lock:
            return len(self._data)

    def readData(self, max_size):
        with self._lock:
            if not self._data:
                return b""
            count = min(max(1, int(max_size)), len(self._data))
            data = bytes(self._data[:count])
            del self._data[:count]
            return data

    def atEnd(self):
        with self._lock:
            return self._done and not self._data


class Player(QObject):
    positionChanged = Signal(float)  # segundos na linha temporal do projeto
    finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sink = None
        self._buf = None
        self._stream = None
        self._pcm = None
        self._dur = 0.0
        self._offset = 0.0
        self._stream_done = False
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, interval=30)
        self._timer.timeout.connect(self._tick)

    @property
    def playing(self) -> bool:
        return self._timer.isActive()

    def _device_format(self, audio: np.ndarray, sr: int):
        """Converte e devolve (bytes PCM, taxa usada pelo dispositivo)."""
        dev = QMediaDevices.defaultAudioOutput()
        if dev.isNull():
            return None, None, tr("O sistema não tem nenhum dispositivo de saída de áudio ativo.")
        fmt = dev.preferredFormat()
        rate, ch = fmt.sampleRate(), max(1, fmt.channelCount())
        data = audio
        if rate != sr:
            g = gcd(rate, sr)
            data = resample_poly(audio, rate // g, sr // g, axis=0)
        if ch == 1:
            data = data.mean(axis=1, keepdims=True)
        elif ch != 2:
            data = data[:, [0, 1] * (ch // 2) + [0] * (ch % 2)]
        F = QAudioFormat.SampleFormat
        sfmt = fmt.sampleFormat()
        if sfmt == F.Float:
            raw = data.astype(np.float32)
        elif sfmt == F.Int32:
            raw = (np.clip(data, -1, 1) * 2147483647).astype(np.int32)
        elif sfmt == F.UInt8:
            raw = (np.clip(data, -1, 1) * 127 + 128).astype(np.uint8)
        else:
            fmt.setSampleFormat(F.Int16)
            raw = (np.clip(data, -1, 1) * 32767).astype(np.int16)
        return dev, fmt, np.ascontiguousarray(raw).tobytes()

    def play_streaming(self, audio: np.ndarray, sr: int, offset: float = 0.0) -> str | None:
        """Inicia a reprodução com o primeiro lote; novos lotes podem ser anexados depois."""
        self.stop()
        dev, fmt, raw = self._device_format(audio, sr)
        if dev is None:
            return raw
        if fmt is None:
            return tr("O sistema não tem nenhum dispositivo de saída de áudio ativo.")
        self._stream = _StreamingAudioDevice(self)
        self._stream.open(QIODevice.ReadWrite)
        self._stream.append(raw)
        self._sink = QAudioSink(dev, fmt, self)
        self._sink.setVolume(0.9)
        self._sink.start(self._stream)
        self._dur = len(audio) / sr
        self._offset = offset
        self._stream_done = False
        self._clock.start()
        self._timer.start()
        return None

    def append_stream(self, audio: np.ndarray, sr: int):
        if self._stream is None:
            return
        _dev, _fmt, raw = self._device_format(audio, sr)
        if isinstance(raw, bytes):
            self._stream.append(raw)
        self._dur += len(audio) / sr
        if self._sink and self._sink.state() != QAudio.State.ActiveState:
            self._sink.start(self._stream)

    def finish_stream(self):
        self._stream_done = True
        if self._stream:
            self._stream.finish()

    def play(self, audio: np.ndarray, sr: int, offset: float = 0.0) -> str | None:
        """audio: float32 [n, 2]. Devolve uma mensagem de erro (ou None se arrancou)."""
        self.stop()
        dev = QMediaDevices.defaultAudioOutput()
        if dev.isNull():
            return tr("O sistema não tem nenhum dispositivo de saída de áudio ativo.")
        fmt = dev.preferredFormat()
        rate, ch = fmt.sampleRate(), max(1, fmt.channelCount())
        data = audio
        if rate != sr:
            g = gcd(rate, sr)
            data = resample_poly(audio, rate // g, sr // g, axis=0)
        if ch == 1:
            data = data.mean(axis=1, keepdims=True)
        elif ch != 2:
            data = data[:, [0, 1] * (ch // 2) + [0] * (ch % 2)]
        F = QAudioFormat.SampleFormat
        sfmt = fmt.sampleFormat()
        if sfmt == F.Float:
            raw = data.astype(np.float32)
        elif sfmt == F.Int32:
            raw = (np.clip(data, -1, 1) * 2147483647).astype(np.int32)
        elif sfmt == F.UInt8:
            raw = (np.clip(data, -1, 1) * 127 + 128).astype(np.uint8)
        else:
            fmt.setSampleFormat(F.Int16)
            raw = (np.clip(data, -1, 1) * 32767).astype(np.int16)
        self._pcm = QByteArray(np.ascontiguousarray(raw).tobytes())
        self._buf = QBuffer(self._pcm, self)
        self._buf.open(QIODevice.ReadOnly)
        self._sink = QAudioSink(dev, fmt, self)
        self._sink.setVolume(0.9)
        self._sink.start(self._buf)
        self._dur = len(audio) / sr
        self._offset = offset
        self._clock.start()
        self._timer.start()
        return None

    def stop(self):
        was = self._timer.isActive()
        self._timer.stop()
        if self._sink:
            self._sink.stop()
            self._sink = None
        if self._buf:
            self._buf.close()
            self._buf = None
        self._stream = None
        self._stream_done = False
        return was

    def _tick(self):
        t = self._clock.elapsed() / 1000.0
        if self._stream is not None:
            if getattr(self, "_stream_done", False) and t > self._dur + 0.1:
                self.stop()
                self.finished.emit()
                return
            self.positionChanged.emit(self._offset + t)
            return
        if t > self._dur + 0.1:
            self.stop()
            self.finished.emit()
            return
        self.positionChanged.emit(self._offset + t)

"""Ponte para o TSDevKit (vendor/tsdevkit): corre os comandos do CLI dentro do programa.

Não depende de Qt. A aba SVSS chama `run_cli(argv, emit)` numa thread; cada linha que o
TSDevKit escreve em stdout/stderr é entregue a `emit(linha)` em tempo real.

Só pode correr um comando de cada vez (o redirecionamento de stdout é global ao processo).
"""
from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "vendor"
VOICES = VENDOR / "voices"


def ensure_vendor_path() -> None:
    """Põe vendor/ no sys.path para `import tsdevkit` funcionar (código e .exe)."""
    v = str(VENDOR)
    if v not in sys.path:
        sys.path.insert(0, v)


def bundled_voice() -> Optional[str]:
    """Primeiro .htsvoice incluído em vendor/voices (o f831), se existir."""
    if VOICES.is_dir():
        for p in sorted(VOICES.glob("*.htsvoice")):
            return str(p)
    return None


class _LineStream(io.TextIOBase):
    """Stream de texto que parte o que recebe em linhas e entrega cada uma a `emit`."""

    def __init__(self, emit: Callable[[str], None]):
        self._emit = emit
        self._buf = ""

    def writable(self) -> bool:
        return True

    def write(self, s: str) -> int:
        self._buf += s.replace("\r\n", "\n").replace("\r", "\n")
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            self._emit(line)
        return len(s)

    def flush(self) -> None:
        pass

    def finish(self) -> None:
        if self._buf.strip():
            self._emit(self._buf)
        self._buf = ""


def run_cli(argv: list[str], emit: Callable[[str], None]) -> None:
    """Executa `python -m tsdevkit <argv>` em-processo.

    Levanta RuntimeError se o comando falhar (incluindo `sys.exit("msg")` e erros do argparse).
    """
    ensure_vendor_path()
    from tsdevkit import cli  # noqa: WPS433  (import tardio: só quando a aba é usada)

    out = _LineStream(emit)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                cli.main([str(a) for a in argv])
            except SystemExit as e:
                code = e.code
                if code not in (None, 0):
                    msg = code if isinstance(code, str) else f"o comando terminou com código {code}"
                    raise RuntimeError(msg) from None
    finally:
        out.finish()

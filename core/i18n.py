"""Idiomas da interface.

O texto-fonte do programa está em português (pt); `tr("texto em português")` devolve a tradução
para o idioma ativo. Textos sem tradução no catálogo ativo aparecem em português.

Para acrescentar um idioma: crie um dicionário {texto pt: tradução}, registe-o em `CATALOGS`
e adicione-o a `LANGUAGES`. Os marcadores {nome} são preenchidos por `tr(texto, nome=valor)`.
"""
from __future__ import annotations

from core.i18n_en import EN
from core.i18n_es import ES
from core.i18n_fr import FR
from core.i18n_ja import JA
from core.i18n_zh import ZH

LANGUAGES = [
    ("pt", "Português"),
    ("en", "English"),
    ("es", "Español"),
    ("fr", "Français"),
    ("ja", "日本語"),
    ("zh", "中文（简体）"),
]
CATALOGS = {
    "en": EN,
    "es": ES,
    "fr": FR,
    "ja": JA,
    "zh": ZH,
}
DEFAULT = "pt"

_lang = DEFAULT


def set_language(code: str | None) -> str:
    """Ativa um idioma (códigos desconhecidos voltam ao português). Devolve o código ativo."""
    global _lang
    _lang = code if code in {c for c, _ in LANGUAGES} else DEFAULT
    return _lang


def language() -> str:
    return _lang


def tr_in(code: str, text: str, /, **kw) -> str:
    """Traduz para um idioma específico (mesmo que não seja o ativo)."""
    out = CATALOGS.get(code, {}).get(text, text)
    return out.format(**kw) if kw else out


def tr(text: str, /, **kw) -> str:
    return tr_in(_lang, text, **kw)

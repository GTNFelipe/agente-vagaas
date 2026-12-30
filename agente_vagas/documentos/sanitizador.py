"""Sanitizacao Unicode rigorosa para PDFs ReportLab e parsers de ATS."""

from __future__ import annotations

import html
import re
import unicodedata

SUBSTITUICOES_UNICODE: dict[str, str] = {
    "\u2010": "-",
    "\u2011": "-",  # Non-breaking hyphen (causador do quadrado em full-stack)
    "\u2012": "-",
    "\u2013": "-",
    "\u2014": "-",
    "\u2015": "-",
    "\u2212": "-",
    "\ufe58": "-",
    "\ufe63": "-",
    "\uff0d": "-",
    "\u00ad": "",
    "\u00a0": " ",
    "\u2000": " ",
    "\u2001": " ",
    "\u2002": " ",
    "\u2003": " ",
    "\u2004": " ",
    "\u2005": " ",
    "\u2006": " ",
    "\u2007": " ",
    "\u2008": " ",
    "\u2009": " ",
    "\u200a": " ",
    "\u202f": " ",  # Narrow no-break space
    "\u205f": " ",
    "\u3000": " ",
    "\u200b": "",
    "\u200c": "",
    "\u200d": "",
    "\ufeff": "",
    "\u2018": "'",
    "\u2019": "'",
    "\u201a": "'",
    "\u201b": "'",
    "\u2032": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u201e": '"',
    "\u201f": '"',
    "\u2033": '"',
    "\u2026": "...",
    "\u25aa": "•",
    "\u25ab": "•",
    "\u25a0": "•",
    "\u25a1": "•",
    "\u25fe": "•",
    "\u25fd": "•",
    "\u2219": "•",
    "\u2043": "•",
}

TABELA_TRADUCAO = str.maketrans(SUBSTITUICOES_UNICODE)
PADRAO_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
PADRAO_ESPACOS = re.compile(r"[ \t]+")


def sanitizar_texto_para_pdf(texto: str) -> str:
    """Normaliza hifens, espacos tipograficos, aspas curvas e caracteres de controle."""
    if not texto:
        return ""
    normalizado = unicodedata.normalize("NFKC", texto)
    limpo = normalizado.translate(TABELA_TRADUCAO)
    limpo = PADRAO_CONTROLE.sub("", limpo)
    limpo = PADRAO_ESPACOS.sub(" ", limpo)
    return limpo.strip()


def formatar_para_paragrafo_pdf(texto: str) -> str:
    """Sanitiza contra glifos invalidos e escapa XML para uso seguro no ReportLab."""
    return html.escape(sanitizar_texto_para_pdf(texto))


def sanitizar_objeto_json(obj: object) -> object:
    """Aplica sanitizacao Unicode recursivamente em strings, listas e dicionarios."""
    if isinstance(obj, str):
        return sanitizar_texto_para_pdf(obj)
    if isinstance(obj, list):
        return [sanitizar_objeto_json(item) for item in obj]
    if isinstance(obj, dict):
        return {k: sanitizar_objeto_json(v) for k, v in obj.items()}
    return obj

"""Configuracao centralizada de logging estruturado, UTF-8 e arquivo rotativo opcional."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

FORMATO_LOG = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"


def _anexar_handler_rotativo(destino: Path) -> None:
    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        if isinstance(handler, RotatingFileHandler) and Path(handler.baseFilename).resolve() == destino:
            return
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            destino,
            maxBytes=2_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(logging.Formatter(FORMATO_LOG))
        root_logger.addHandler(file_handler)
    except OSError:
        root_logger.warning("Nao foi possivel abrir arquivo de log em '%s'.", destino)


def configurar_logging(nivel: int = logging.INFO, arquivo_log: Path | None = None) -> None:
    """Configura formato padrao de logs, encoding UTF-8 e RotatingFileHandler opcional."""
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            logging.getLogger(__name__).debug("Nao foi possivel reconfigurar stdout para UTF-8.")

    logging.basicConfig(level=nivel, format=FORMATO_LOG)
    if arquivo_log is not None:
        _anexar_handler_rotativo(arquivo_log.resolve())

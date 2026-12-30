"""Configuracao centralizada de logging estruturado e UTF-8 no console."""

from __future__ import annotations

import logging
import sys


def configurar_logging(nivel: int = logging.INFO) -> None:
    """Configura formato padrao de logs e encoding UTF-8 quando suportado."""
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            logging.getLogger(__name__).debug("Nao foi possivel reconfigurar stdout para UTF-8.")

    logging.basicConfig(
        level=nivel,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

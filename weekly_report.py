"""Entrypoint do relatorio semanal de analytics (e-mail + Telegram)."""

from __future__ import annotations

from agente_vagas.bootstrap import montar_aplicacao
from agente_vagas.core.logging_config import configurar_logging


def gerar_relatorio_semanal() -> None:
    """Dispara o relatorio semanal pelos canais configurados."""
    configurar_logging()
    app = montar_aplicacao()
    app.relatorio_semanal.executar()


if __name__ == "__main__":
    gerar_relatorio_semanal()

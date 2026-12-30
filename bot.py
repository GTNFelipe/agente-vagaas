"""Entrypoint do bot interativo do Telegram 24/7."""

from __future__ import annotations

from pathlib import Path

from agente_vagas.bootstrap import montar_aplicacao
from agente_vagas.core.logging_config import configurar_logging


def iniciar_bot() -> None:
    """Monta dependencias e inicia long polling do bot Telegram."""
    configurar_logging(arquivo_log=Path(__file__).resolve().parent / "logs" / "bot.log")
    app = montar_aplicacao()
    if app.bot_polling is None:
        raise ValueError("TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID sao obrigatorios para iniciar o bot.")
    app.bot_polling.iniciar()


if __name__ == "__main__":
    iniciar_bot()

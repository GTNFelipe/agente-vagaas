"""Monitor Keep-Alive 24/7 para manter o bot Telegram online localmente."""

from __future__ import annotations

import logging
import socket
import subprocess
import sys
import time
from pathlib import Path

from agente_vagas.core.config import carregar_configuracoes
from agente_vagas.core.constantes import INTERVALO_KEEPALIVE_SEGUNDOS, PORTA_TRAVA_BOT_PADRAO
from agente_vagas.core.logging_config import configurar_logging
from agente_vagas.notificacoes.telegram_client import ClienteTelegram

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent


def bot_esta_rodando(porta: int = PORTA_TRAVA_BOT_PADRAO) -> bool:
    """Verifica se a porta loopback de instancia unica esta ocupada pelo bot."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", porta))
        except OSError:
            return True
    return False


def _localizar_executavel_python(base_dir: Path) -> str:
    candidatos = (
        base_dir / ".venv" / "Scripts" / "python.exe",
        base_dir / "venv" / "Scripts" / "python.exe",
    )
    for candidato in candidatos:
        if candidato.exists():
            return str(candidato)
    return "python"


def executar_ciclo_keepalive(cliente: ClienteTelegram | None, base_dir: Path = BASE_DIR) -> bool:
    """Executa uma checagem de saude e relanca `bot.py` se necessario."""
    rodando = bot_esta_rodando()
    api_ok = cliente.verificar_saude() if cliente else False
    if rodando:
        if api_ok:
            logger.info("[KEEPALIVE OK] Bot ativo e API Telegram responsiva.")
        else:
            logger.warning("[KEEPALIVE ALERTA] Bot rodando localmente, mas API Telegram oscilando.")
        return api_ok

    logger.warning("[KEEPALIVE ALERTA] Bot offline. Relancando bot.py...")
    executavel = _localizar_executavel_python(base_dir)
    bot_script = base_dir / "bot.py"
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        subprocess.Popen(  # noqa: S603
            [executavel, "-u", str(bot_script)],
            cwd=str(base_dir),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
    except OSError:
        logger.exception("Erro ao relancar processo do bot.")
        return False
    logger.info("Processo do bot relancado com sucesso.")
    return False


def disparar_ping_keepalive() -> None:
    """Monitora continuamente a saude do bot em intervalos regulares."""
    configurar_logging()
    config = carregar_configuracoes()
    cliente = ClienteTelegram(config.telegram_bot_token) if config.telegram_bot_token else None
    logger.info("Keep-Alive 24/7 iniciado (intervalo=%ss).", INTERVALO_KEEPALIVE_SEGUNDOS)
    while True:
        executar_ciclo_keepalive(cliente)
        time.sleep(INTERVALO_KEEPALIVE_SEGUNDOS)


if __name__ == "__main__":
    disparar_ping_keepalive()

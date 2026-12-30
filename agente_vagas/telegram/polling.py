"""Loop resiliente de long polling do Telegram com trava de instancia unica e heartbeat."""

from __future__ import annotations

import ctypes
import logging
import socket
import sys
import threading
import time

import requests

from agente_vagas.core.constantes import (
    INTERVALO_HEARTBEAT_SEGUNDOS,
    INTERVALO_INATIVIDADE_PING_SEGUNDOS,
    PORTA_TRAVA_BOT_PADRAO,
    TIMEOUT_LONG_POLLING_SEGUNDOS,
)
from agente_vagas.notificacoes.telegram_client import ClienteTelegram
from agente_vagas.telegram.comandos import ControladorComandosTelegram

logger = logging.getLogger(__name__)


def prevenir_sono_sistema() -> None:
    """Impede suspensao automatica do Windows enquanto o bot estiver rodando."""
    if sys.platform != "win32":
        return
    try:
        es_continuous = 0x80000000
        es_system_required = 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(es_continuous | es_system_required)
        logger.info("Trava de inatividade do Windows ativada.")
    except (AttributeError, OSError) as exc:
        logger.warning("Aviso ao configurar trava de inatividade: %s", exc)


def adquirir_trava_instancia(porta: int = PORTA_TRAVA_BOT_PADRAO) -> socket.socket | None:
    """Garante execucao de instancia unica via socket loopback."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", porta))
    except OSError:
        sock.close()
        logger.warning("Outra instancia do bot ja esta rodando na porta %s.", porta)
        return None
    return sock


class BotTelegramPolling:
    """Executa long polling continuo com heartbeat thread-safe."""

    def __init__(
        self,
        telegram: ClienteTelegram,
        controlador: ControladorComandosTelegram,
        porta_trava: int = PORTA_TRAVA_BOT_PADRAO,
    ) -> None:
        self._telegram = telegram
        self._controlador = controlador
        self._porta_trava = porta_trava
        self._lock_ping = threading.Lock()
        self._ultimo_ping = time.time()
        self._offset = 0

    def executar_ciclo(self) -> int:
        """Executa uma iteracao de long polling (testavel de forma deterministica)."""
        updates = self._telegram.obter_updates(self._offset, timeout_long_polling=TIMEOUT_LONG_POLLING_SEGUNDOS)
        self._registrar_ping()
        for update in updates:
            update_id = update.get("update_id")
            if isinstance(update_id, int):
                self._offset = update_id + 1
            self._controlador.processar_update(update, assincrono=True)
        return len(updates)

    def iniciar(self) -> None:
        """Inicia polling ininterrupto apos garantir instancia unica."""
        prevenir_sono_sistema()
        trava = adquirir_trava_instancia(self._porta_trava)
        if trava is None:
            return
        self._iniciar_heartbeat()
        logger.info("Bot Telegram 24/7 escutando comandos via long polling...")
        try:
            while True:
                try:
                    self.executar_ciclo()
                except requests.exceptions.Timeout:
                    self._registrar_ping()
                except requests.RequestException as exc:
                    logger.warning("Oscilacao de rede no Telegram: %s. Aguardando 3s...", exc)
                    time.sleep(3)
                except (RuntimeError, ValueError, OSError):
                    logger.exception("Erro inesperado no ciclo de polling; mantendo bot ativo.")
                    time.sleep(5)
        finally:
            trava.close()

    def _registrar_ping(self) -> None:
        with self._lock_ping:
            self._ultimo_ping = time.time()

    def _iniciar_heartbeat(self) -> None:
        def worker() -> None:
            while True:
                time.sleep(INTERVALO_HEARTBEAT_SEGUNDOS)
                with self._lock_ping:
                    inativo_ha = time.time() - self._ultimo_ping
                if inativo_ha > INTERVALO_INATIVIDADE_PING_SEGUNDOS and self._telegram.verificar_saude():
                    self._registrar_ping()

        threading.Thread(target=worker, daemon=True).start()

"""Caso de uso do relatorio semanal (e-mail e Telegram independentes)."""

from __future__ import annotations

import logging
from datetime import timedelta

from agente_vagas.core.datas import agora_utc
from agente_vagas.dominio.modelos import MetricasGerais
from agente_vagas.notificacoes.email_sender import EnviadorEmailService
from agente_vagas.notificacoes.formatadores import (
    formatar_relatorio_semanal_html,
    formatar_relatorio_semanal_telegram,
)
from agente_vagas.notificacoes.telegram_client import ClienteTelegram
from agente_vagas.repositorios.contratos import RepositorioVagas

logger = logging.getLogger(__name__)


class GerarRelatorioSemanalUseCase:
    """Envia relatorio dos ultimos 7 dias por e-mail e Telegram sem acoplar falhas."""

    def __init__(
        self,
        *,
        repositorio: RepositorioVagas,
        enviador_email: EnviadorEmailService | None,
        cliente_telegram: ClienteTelegram | None,
        chat_id_padrao: str | None,
    ) -> None:
        self._repositorio = repositorio
        self._enviador_email = enviador_email
        self._cliente_telegram = cliente_telegram
        self._chat_id_padrao = chat_id_padrao

    def executar(self) -> MetricasGerais:
        """Consulta metricas da ultima semana e dispara canais disponiveis."""
        desde_utc = agora_utc() - timedelta(days=7)
        metricas = self._repositorio.obter_metricas(desde_utc=desde_utc)

        if self._enviador_email and self._enviador_email.esta_configurado:
            assunto = "[Relatorio Semanal] Performance do Agente de Vagas"
            corpo = formatar_relatorio_semanal_html(metricas)
            self._enviador_email.enviar_relatorio_html(assunto, corpo)
        else:
            logger.warning("E-mail semanal pulado: credenciais Gmail nao configuradas.")

        if self._cliente_telegram and self._chat_id_padrao:
            self._cliente_telegram.enviar_mensagem(
                self._chat_id_padrao,
                formatar_relatorio_semanal_telegram(metricas),
            )
        return metricas

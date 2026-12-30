"""Caso de uso da varredura periodica ou manual de vagas."""

from __future__ import annotations

import logging
import time

from agente_vagas.casos_uso.processar_vaga import ProcessarVagaUseCase
from agente_vagas.core.constantes import DELAY_ENTRE_VAGAS_SEGUNDOS
from agente_vagas.dominio.modelos import PerfilCandidato, ResumoVarredura, StatusVaga
from agente_vagas.notificacoes.formatadores import formatar_resumo_varredura
from agente_vagas.notificacoes.telegram_client import ClienteTelegram
from agente_vagas.repositorios.contratos import RepositorioVagas
from agente_vagas.scrapers.extrator_url import ExtratorUrlService
from agente_vagas.scrapers.orquestrador import OrquestradorScraping

logger = logging.getLogger(__name__)


class ExecutarVarreduraUseCase:
    """Orquestra coleta, deduplicacao, validacao ativa, processamento e resumo."""

    def __init__(
        self,
        *,
        orquestrador: OrquestradorScraping,
        repositorio: RepositorioVagas,
        extrator_url: ExtratorUrlService,
        processar_vaga: ProcessarVagaUseCase,
        cliente_telegram: ClienteTelegram | None,
        chat_id_padrao: str | None,
        delay_entre_vagas: float = DELAY_ENTRE_VAGAS_SEGUNDOS,
    ) -> None:
        self._orquestrador = orquestrador
        self._repositorio = repositorio
        self._extrator_url = extrator_url
        self._processar_vaga = processar_vaga
        self._cliente_telegram = cliente_telegram
        self._chat_id_padrao = chat_id_padrao
        self._delay_entre_vagas = max(0.0, delay_entre_vagas)

    def executar(
        self,
        perfil: PerfilCandidato,
        *,
        manual: bool = False,
        chat_id_destino: str | None = None,
    ) -> ResumoVarredura:
        """Executa rodada completa e envia resumo no Telegram."""
        vagas = self._orquestrador.coletar_todas_fontes(perfil)
        resumo = ResumoVarredura(vagas_coletadas=len(vagas), origem_manual=manual)

        for vaga in vagas:
            if self._repositorio.vaga_ja_existe(vaga.link or None, vaga.titulo, vaga.empresa):
                resumo.vagas_duplicadas += 1
                continue

            if vaga.link and not self._extrator_url.vaga_ainda_ativa(vaga.link):
                resumo.vagas_encerradas += 1
                self._repositorio.registrar_vaga(vaga, None, StatusVaga.ENCERRADA)
                continue

            resultado = self._processar_vaga.processar(
                vaga,
                perfil,
                forcar_geracao=False,
                chat_id_destino=chat_id_destino or self._chat_id_padrao,
            )
            if resultado.status == StatusVaga.DESCARTADA:
                resumo.vagas_descartadas_score += 1
            else:
                resumo.vagas_novas_processadas += 1
                if resultado.auto_applied:
                    resumo.vagas_auto_applied += 1

            if self._delay_entre_vagas > 0:
                time.sleep(self._delay_entre_vagas)

        alvo_telegram = chat_id_destino or self._chat_id_padrao
        if self._cliente_telegram and alvo_telegram:
            self._cliente_telegram.enviar_mensagem(alvo_telegram, formatar_resumo_varredura(resumo))
        logger.info("Varredura concluida: %s", resumo.model_dump())
        return resumo

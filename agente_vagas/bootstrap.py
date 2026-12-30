"""Composition Root unico para montar dependencias em entrypoints de producao."""

from __future__ import annotations

from dataclasses import dataclass

from agente_vagas.casos_uso.enviar_historico import EnviarHistoricoUseCase
from agente_vagas.casos_uso.executar_varredura import ExecutarVarreduraUseCase
from agente_vagas.casos_uso.gerar_relatorio_semanal import GerarRelatorioSemanalUseCase
from agente_vagas.casos_uso.processar_vaga import ProcessarVagaUseCase
from agente_vagas.core.config import ConfiguracoesApp, carregar_configuracoes
from agente_vagas.dominio.perfil_loader import carregar_perfil_base
from agente_vagas.ia.adaptador_curriculo import AdaptadorCurriculoService
from agente_vagas.ia.extrator_ocr import ExtratorImagemOCRService
from agente_vagas.ia.provedores import montar_cadeia_provedores
from agente_vagas.notificacoes.email_sender import EnviadorEmailService
from agente_vagas.notificacoes.telegram_client import ClienteTelegram
from agente_vagas.repositorios.supabase_client import obter_cliente_supabase
from agente_vagas.repositorios.supabase_cota import SupabaseRepositorioCotaSerpApi
from agente_vagas.repositorios.supabase_vagas import SupabaseRepositorioVagas
from agente_vagas.scrapers.cota_serpapi import GerenciadorCotaSerpApi
from agente_vagas.scrapers.extrator_url import ExtratorUrlService
from agente_vagas.scrapers.orquestrador import OrquestradorScraping
from agente_vagas.telegram.chat_ia import AssistenteChatIA
from agente_vagas.telegram.comandos import ControladorComandosTelegram
from agente_vagas.telegram.polling import BotTelegramPolling


@dataclass(frozen=True)
class ContextoAplicacao:
    """Dependencias montadas para varredura, relatorios e bot."""

    config: ConfiguracoesApp
    varredura: ExecutarVarreduraUseCase
    relatorio_semanal: GerarRelatorioSemanalUseCase
    bot_polling: BotTelegramPolling | None


def montar_aplicacao(config: ConfiguracoesApp | None = None) -> ContextoAplicacao:
    """Instancia e conecta todas as camadas de producao via injecao de dependencia."""
    cfg = config or carregar_configuracoes()
    cliente_db = obter_cliente_supabase(cfg)
    repo_vagas = SupabaseRepositorioVagas(cliente_db)
    repo_cota = SupabaseRepositorioCotaSerpApi(cliente_db)

    provedores = montar_cadeia_provedores(cfg)
    adaptador = AdaptadorCurriculoService(provedores)
    extrator_ocr = ExtratorImagemOCRService(provedores)
    extrator_url = ExtratorUrlService()
    gerenciador_cota = GerenciadorCotaSerpApi(cfg.chaves_serpapi, repo_cota)
    orquestrador = OrquestradorScraping(cfg.chaves_serpapi, gerenciador_cota, github_token=cfg.github_token)

    enviador_email = EnviadorEmailService(cfg)
    telegram = ClienteTelegram(cfg.telegram_bot_token) if cfg.telegram_bot_token else None

    processar_vaga = ProcessarVagaUseCase(
        adaptador=adaptador,
        repositorio=repo_vagas,
        extrator_url=extrator_url,
        enviador_email=enviador_email,
        cliente_telegram=telegram,
        chat_id_padrao=cfg.telegram_chat_id,
    )
    varredura = ExecutarVarreduraUseCase(
        orquestrador=orquestrador,
        repositorio=repo_vagas,
        extrator_url=extrator_url,
        processar_vaga=processar_vaga,
        cliente_telegram=telegram,
        chat_id_padrao=cfg.telegram_chat_id,
    )
    relatorio_semanal = GerarRelatorioSemanalUseCase(
        repositorio=repo_vagas,
        enviador_email=enviador_email,
        cliente_telegram=telegram,
        chat_id_padrao=cfg.telegram_chat_id,
    )

    bot_polling: BotTelegramPolling | None = None
    if telegram and cfg.telegram_chat_id:
        assistente = AssistenteChatIA(provedores, repo_vagas, gerenciador_cota)
        enviar_historico = EnviarHistoricoUseCase(
            repositorio=repo_vagas,
            adaptador=adaptador,
            telegram=telegram,
        )
        controlador = ControladorComandosTelegram(
            chat_id_autorizado=cfg.telegram_chat_id,
            telegram=telegram,
            carregador_perfil=carregar_perfil_base,
            repositorio=repo_vagas,
            gerenciador_cota=gerenciador_cota,
            extrator_url=extrator_url,
            extrator_ocr=extrator_ocr,
            processar_vaga=processar_vaga,
            executar_varredura=varredura,
            enviar_historico=enviar_historico,
            assistente_chat=assistente,
        )
        bot_polling = BotTelegramPolling(telegram, controlador)

    return ContextoAplicacao(
        config=cfg,
        varredura=varredura,
        relatorio_semanal=relatorio_semanal,
        bot_polling=bot_polling,
    )

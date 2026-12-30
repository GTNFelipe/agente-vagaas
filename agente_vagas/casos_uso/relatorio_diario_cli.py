"""CLI enxuta para disparo diario do Daily Digest no GitHub Actions."""

from __future__ import annotations

from agente_vagas.core.config import carregar_configuracoes
from agente_vagas.core.datas import inicio_dia_brasilia_em_utc
from agente_vagas.core.logging_config import configurar_logging
from agente_vagas.notificacoes.formatadores import formatar_relatorio_diario
from agente_vagas.notificacoes.telegram_client import ClienteTelegram
from agente_vagas.repositorios.supabase_client import obter_cliente_supabase
from agente_vagas.repositorios.supabase_cota import SupabaseRepositorioCotaSerpApi
from agente_vagas.repositorios.supabase_vagas import SupabaseRepositorioVagas
from agente_vagas.scrapers.cota_serpapi import GerenciadorCotaSerpApi


def executar_relatorio_diario() -> None:
    """Consulta metricas do dia em BRT e envia o Daily Digest via Telegram."""
    configurar_logging()
    config = carregar_configuracoes()
    if not config.telegram_bot_token or not config.telegram_chat_id:
        raise ValueError("TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID sao obrigatorios.")

    cliente_db = obter_cliente_supabase(config)
    repo_vagas = SupabaseRepositorioVagas(cliente_db)
    repo_cota = SupabaseRepositorioCotaSerpApi(cliente_db)
    gerenciador_cota = GerenciadorCotaSerpApi(config.chaves_serpapi, repo_cota)

    metricas = repo_vagas.obter_metricas(desde_utc=inicio_dia_brasilia_em_utc())
    cota = gerenciador_cota.consultar_cota()
    telegram = ClienteTelegram(config.telegram_bot_token)
    telegram.enviar_mensagem(
        config.telegram_chat_id,
        formatar_relatorio_diario(metricas, cota, automatico=True),
    )


if __name__ == "__main__":
    executar_relatorio_diario()

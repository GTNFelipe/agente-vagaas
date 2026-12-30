"""Formatadores HTML seguros para mensagens e relatorios do sistema."""

from __future__ import annotations

from agente_vagas.core.constantes import (
    PERIODICIDADE_VARREDURA_DESCRICAO,
    SCORE_MINIMO_QUALIFICACAO,
)
from agente_vagas.core.datas import agora_brasilia
from agente_vagas.core.seguranca import escapar_html, escapar_url_html
from agente_vagas.dominio.modelos import (
    AnaliseIA,
    CotaSerpApi,
    MetricasGerais,
    ResumoVarredura,
    VagaColetada,
)


def formatar_notificacao_vaga(vaga: VagaColetada, analise: AnaliseIA, modo_auto: bool) -> str:
    """Formata alerta rico de vaga qualificada com escape HTML completo."""
    selo = "🤖 [AUTO-APPLY]" if modo_auto else "🎯 [NOVA VAGA QUALIFICADA]"
    return (
        f"<b>{selo} Match: {analise.match_score}%</b>\n\n"
        f"🏢 <b>Empresa:</b> {escapar_html(vaga.empresa)}\n"
        f"💼 <b>Cargo:</b> {escapar_html(vaga.titulo)}\n\n"
        f"💡 <b>Justificativa:</b>\n<i>{escapar_html(analise.justificativa_match)}</i>\n\n"
        f"📝 <b>Resumo Otimizado:</b>\n<i>{escapar_html(analise.resumo_adaptado)}</i>\n\n"
        "───────────────\n"
        f'🎙️ <b>Pitch de 1 Minuto:</b>\n<i>"{escapar_html(analise.dossie_entrevista.pitch_elevador)}"</i>\n\n'
        f"✉️ <b>Carta de Apresentacao:</b>\n<i>{escapar_html(analise.cover_letter)}</i>"
    )


def montar_botao_link_vaga(link: str) -> dict[str, object] | None:
    """Cria teclado inline do Telegram apenas se a URL for http/https valida."""
    url_segura = escapar_url_html(link)
    if not url_segura:
        return None
    return {"inline_keyboard": [[{"text": "🔗 Abrir Anuncio da Vaga", "url": link.strip()}]]}


def formatar_resumo_varredura(resumo: ResumoVarredura) -> str:
    """Formata relatorio final de execucao de varredura."""
    hora = agora_brasilia().strftime("%H:%M")
    origem = "Manual (/buscar)" if resumo.origem_manual else f"Automatica ({PERIODICIDADE_VARREDURA_DESCRICAO})"
    alertas_manuais = max(0, resumo.vagas_novas_processadas - resumo.vagas_auto_applied)

    if resumo.vagas_novas_processadas > 0:
        motivo = (
            f"✅ <b>Sucesso:</b> {resumo.vagas_novas_processadas} vaga(s) qualificada(s) "
            f"com Match &gt;= {SCORE_MINIMO_QUALIFICACAO}%!"
        )
    elif resumo.vagas_coletadas == 0:
        motivo = "ℹ️ <b>Motivo:</b> Nenhuma nova vaga foi retornada pelas fontes nesta rodada."
    else:
        motivo = (
            f"ℹ️ <b>Motivo:</b> Todas as {resumo.vagas_coletadas} vagas coletadas foram filtradas "
            f"e nenhuma atingiu Match &gt;= {SCORE_MINIMO_QUALIFICACAO}%."
        )

    return (
        f"🔍 <b>[RELATORIO DE VARREDURA - {escapar_html(origem)}]</b>\n"
        f"⏰ <b>Horario:</b> {hora} (BRT)\n\n"
        "📊 <b>Resumo da Execucao:</b>\n"
        f"• 📥 <b>Vagas Coletadas:</b> {resumo.vagas_coletadas}\n"
        f"• 🔄 <b>Duplicatas Puladas:</b> {resumo.vagas_duplicadas}\n"
        f"• 🚫 <b>Encerradas/Inativas:</b> {resumo.vagas_encerradas}\n"
        f"• 📉 <b>Descartadas (Match &lt; {SCORE_MINIMO_QUALIFICACAO}%):</b> {resumo.vagas_descartadas_score}\n"
        f"• 🎯 <b>Qualificadas (Match &gt;= {SCORE_MINIMO_QUALIFICACAO}%):</b> {resumo.vagas_novas_processadas}\n"
        f"  ├── 🤖 <i>Auto-Applies:</i> {resumo.vagas_auto_applied}\n"
        f"  └── 📩 <i>Alertas Manuais:</i> {alertas_manuais}\n\n"
        f"{motivo}"
    )


def formatar_bloco_cota_serpapi(cota: CotaSerpApi | None) -> str:
    """Formata secao de cota ao vivo da SerpAPI."""
    if cota is None or cota.chaves_ativas == 0:
        return "• <b>Cota SerpAPI:</b> Indisponivel"
    return (
        f"• <b>Pesquisas Usadas Este Mes:</b> {cota.usadas} / {cota.limite}\n"
        f"• <b>Pesquisas Restantes:</b> {cota.restantes}\n"
        f"• <b>Chaves Ativas:</b> {cota.chaves_ativas}\n"
        f"• <b>Data de Renovacao:</b> {escapar_html(cota.renovacao)}"
    )


def formatar_relatorio_diario(
    metricas: MetricasGerais,
    cota: CotaSerpApi | None,
    *,
    automatico: bool,
) -> str:
    """Formata o Daily Digest em BRT."""
    data_str = agora_brasilia().strftime("%d/%m/%Y as %H:%M")
    cabecalho = (
        "🤖 <b>[RELATORIO DIARIO AUTOMATICO - DIGEST DIARIO]</b>"
        if automatico
        else "⚡ <b>[RELATORIO SOB DEMANDA - /relatorio]</b>"
    )
    return (
        f"{cabecalho}\n"
        f"📅 <b>Emitido em:</b> {data_str} (BRT)\n\n"
        f"🔍 <b>Vagas Analisadas Hoje:</b> {metricas.total_analisadas}\n"
        f"🎯 <b>Vagas Qualificadas Hoje (Match &gt;= {SCORE_MINIMO_QUALIFICACAO}%):</b> {metricas.total_qualificadas}\n"
        f"🤖 <b>Auto-Applies Efetuados:</b> {metricas.total_auto_applies}\n\n"
        "💳 <b>[COTA SERPAPI AO VIVO]</b>\n"
        f"{formatar_bloco_cota_serpapi(cota)}"
    )


def formatar_relatorio_semanal_html(metricas: MetricasGerais) -> str:
    """Formata relatorio semanal em HTML para envio por e-mail."""
    return (
        "<h2>Relatorio Semanal de Candidaturas e Analytics</h2>"
        "<p>Resumo do desempenho do seu agente nos ultimos 7 dias:</p>"
        "<ul>"
        f"<li><b>Total de vagas analisadas:</b> {metricas.total_analisadas}</li>"
        f"<li><b>Candidaturas automaticas:</b> <b>{metricas.total_auto_applies}</b></li>"
        f"<li><b>Vagas para candidatura manual:</b> {metricas.total_alertas_manuais}</li>"
        f"<li><b>Vagas descartadas (Match &lt; {SCORE_MINIMO_QUALIFICACAO}%):</b> {metricas.total_descartadas}</li>"
        f"<li><b>Media de Match Score:</b> {metricas.media_score}%</li>"
        "</ul>"
        f"<hr><p><i>Periodicidade ativa: {escapar_html(PERIODICIDADE_VARREDURA_DESCRICAO)}.</i></p>"
    )


def formatar_relatorio_semanal_telegram(metricas: MetricasGerais) -> str:
    """Formata relatorio semanal para envio no Telegram."""
    return (
        "📈 <b>[RELATORIO SEMANAL DE ANALYTICS]</b>\n\n"
        f"• <b>Total Analisadas:</b> {metricas.total_analisadas}\n"
        f"• <b>Auto-Applies:</b> {metricas.total_auto_applies}\n"
        f"• <b>Alertas Manuais:</b> {metricas.total_alertas_manuais}\n"
        f"• <b>Descartadas (Match &lt; {SCORE_MINIMO_QUALIFICACAO}%):</b> {metricas.total_descartadas}\n"
        f"• <b>Media de Match Score:</b> {metricas.media_score}%\n\n"
        f"🟢 <i>Periodicidade ativa: {escapar_html(PERIODICIDADE_VARREDURA_DESCRICAO)}.</i>"
    )

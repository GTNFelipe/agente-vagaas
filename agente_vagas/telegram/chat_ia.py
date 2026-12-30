"""Assistente conversacional do bot Telegram usando metricas reais e cadeia de IA."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from agente_vagas.core.datas import FUSO_BRASILIA, inicio_dia_brasilia_em_utc
from agente_vagas.documentos.sanitizador import sanitizar_texto_para_pdf
from agente_vagas.dominio.modelos import PerfilCandidato
from agente_vagas.ia.provedores import ErroLimiteTaxaIA, ErroProvedorIA, ProvedorIA
from agente_vagas.notificacoes.formatadores import formatar_relatorio_diario
from agente_vagas.repositorios.contratos import RepositorioVagas
from agente_vagas.scrapers.cota_serpapi import GerenciadorCotaSerpApi
from agente_vagas.scrapers.orquestrador import gerar_queries_do_perfil

logger = logging.getLogger(__name__)


class AssistenteChatIA:
    """Responde perguntas livres no Telegram com contexto atualizado do Supabase."""

    def __init__(
        self,
        provedores: Sequence[ProvedorIA],
        repositorio: RepositorioVagas,
        gerenciador_cota: GerenciadorCotaSerpApi,
    ) -> None:
        self._provedores = list(provedores)
        self._repositorio = repositorio
        self._gerenciador_cota = gerenciador_cota

    def responder(self, texto_usuario: str, perfil: PerfilCandidato) -> str:
        """Gera resposta HTML segura para o Telegram com failover entre provedores."""
        if not self._provedores:
            return "⚠️ Nenhuma chave de IA (GEMINI_API_KEY ou GROQ_API_KEY) configurada para chat."

        prompt_sistema = self._montar_prompt_sistema(perfil)
        for provedor in self._provedores:
            try:
                resposta = provedor.gerar_texto(
                    prompt_sistema,
                    texto_usuario,
                    temperatura=0.7,
                    max_tokens=600,
                )
                return sanitizar_texto_para_pdf(resposta)
            except (ErroLimiteTaxaIA, ErroProvedorIA) as exc:
                logger.warning("Chat IA falhou em '%s' (%s): %s", provedor.modelo, provedor.nome, exc)

        return "❌ Ops! Minha IA esta temporariamente indisponivel. Tente novamente em instantes."

    def _montar_prompt_sistema(self, perfil: PerfilCandidato) -> str:
        metricas_hoje = self._repositorio.obter_metricas(desde_utc=inicio_dia_brasilia_em_utc())
        metricas_totais = self._repositorio.obter_metricas(desde_utc=None)
        qualificadas = self._repositorio.listar_vagas_qualificadas(limite=5)
        recentes = self._repositorio.listar_vagas_recentes(desde_utc=inicio_dia_brasilia_em_utc(), limite=10)
        cota = self._gerenciador_cota.consultar_cota()
        resumo_hoje = formatar_relatorio_diario(metricas_hoje, cota, automatico=True)

        linhas_hoje = (
            "\n".join(
                f"- {v.titulo} | {v.empresa} | Match: {v.match_score}% | Status: {v.status.value}"
                for v in recentes
            )
            or "Nenhuma vaga analisada hoje."
        )
        linhas_aprovadas = (
            "\n".join(
                f"- {v.titulo} | {v.empresa} | Status: {v.status.value} "
                f"({v.criado_em.astimezone(FUSO_BRASILIA).date() if v.criado_em else 'N/A'})"
                for v in qualificadas
            )
            or "Nenhuma vaga qualificada no historico."
        )
        queries = ", ".join(gerar_queries_do_perfil(perfil))
        cargos_str = ", ".join(perfil.cargos_alvo) or "Desenvolvedor"
        modalidades_str = ", ".join(perfil.modalidades_aceitas) or "100% Remoto"
        regimes_str = ", ".join(perfil.regimes_aceitos) or "PJ"

        return (
            "Voce e o Agente de Vagas, assistente pessoal do candidato.\n"
            "REGRA DE FORMATACAO: O Telegram usa HTML, nao Markdown. NUNCA use ** ou _ para formatacao.\n"
            "Use <b>texto</b>, <i>texto</i> e <code>texto</code>.\n\n"
            f"Perfil: {perfil.nome} | Cargo atual: {perfil.cargo_atual} | "
            f"Cargos alvo: {cargos_str} | Modalidades: {modalidades_str} | Regimes: {regimes_str}.\n"
            f"Queries reais de busca derivadas do perfil: {queries}.\n\n"
            f"Resumo de hoje:\n{resumo_hoje}\n\n"
            f"Vagas analisadas hoje:\n{linhas_hoje}\n\n"
            f"Ultimas vagas qualificadas:\n{linhas_aprovadas}\n\n"
            f"Estatisticas totais: Analisadas={metricas_totais.total_analisadas}, "
            f"Qualificadas={metricas_totais.total_qualificadas}, "
            f"Auto-Applies={metricas_totais.total_auto_applies}, "
            f"Descartadas={metricas_totais.total_descartadas}, "
            f"Media Score={metricas_totais.media_score}%."
        )

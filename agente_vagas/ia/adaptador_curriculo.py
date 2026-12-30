"""Servico de adaptacao de curriculo via IA com failover e zero mock em producao."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Sequence

from pydantic import ValidationError

from agente_vagas.core.constantes import (
    ESPERA_BASE_RETRY_IA_SEGUNDOS,
    MAX_DETALHES_POR_EXPERIENCIA,
    MAX_EXPERIENCIAS_SELECIONADAS,
    MAX_TENTATIVAS_IA,
)
from agente_vagas.documentos.sanitizador import sanitizar_objeto_json
from agente_vagas.dominio.modelos import AnaliseIA, ExperienciaProfissional, PerfilCandidato
from agente_vagas.dominio.validacao_habilidades import (
    habilidades_fallback_perfil,
    validar_habilidades_factuais,
)
from agente_vagas.ia.prompt_curriculo import construir_prompt_adaptacao
from agente_vagas.ia.provedores import ErroLimiteTaxaIA, ErroProvedorIA, ProvedorIA

logger = logging.getLogger(__name__)


def _limpar_bloco_markdown_json(bruto: str) -> str:
    texto = bruto.strip()
    if texto.startswith("```"):
        partes = texto.split("```")
        if len(partes) >= 2:
            texto = partes[1].removeprefix("json").strip()
    return texto


def _garantir_experiencias_assertivas(
    analise: AnaliseIA,
    perfil: PerfilCandidato,
) -> list[ExperienciaProfissional]:
    selecionadas = analise.experiencias_selecionadas
    if not selecionadas:
        return [
            ExperienciaProfissional(
                empresa=exp.empresa,
                cargo=exp.cargo,
                periodo=exp.periodo,
                detalhes=exp.detalhes[:4],
                tecnologias=exp.tecnologias,
            )
            for exp in perfil.experiencias[:3]
        ]
    return [
        exp.model_copy(update={"detalhes": exp.detalhes[:MAX_DETALHES_POR_EXPERIENCIA]})
        for exp in selecionadas[:MAX_EXPERIENCIAS_SELECIONADAS]
    ]


class AdaptadorCurriculoService:
    """Orquestra adaptacao de curriculo com cadeia de provedores e validacao factual."""

    def __init__(
        self,
        provedores: Sequence[ProvedorIA],
        max_tentativas: int = MAX_TENTATIVAS_IA,
        espera_base_segundos: float = ESPERA_BASE_RETRY_IA_SEGUNDOS,
    ) -> None:
        self._provedores = list(provedores)
        self._max_tentativas = max(1, max_tentativas)
        self._espera_base = max(0.0, espera_base_segundos)

    def adaptar(self, descricao_vaga: str, perfil: PerfilCandidato) -> AnaliseIA:
        """Analisa a vaga e retorna AnaliseIA sanitizada e validada (sem fallback mock)."""
        if not descricao_vaga.strip():
            raise ValueError("[FAIL FAST] A descricao da vaga nao pode estar vazia.")
        if not self._provedores:
            raise ErroProvedorIA(
                "[FAIL FAST] Nenhum provedor de IA configurado (GEMINI_API_KEY ou GROQ_API_KEY)."
            )

        prompt = construir_prompt_adaptacao(descricao_vaga, perfil)
        ultimo_erro: Exception | None = None
        espera = self._espera_base

        for tentativa in range(1, self._max_tentativas + 1):
            for provedor in self._provedores:
                try:
                    raw = provedor.gerar_json(prompt, temperatura=0.1)
                    return self._processar_resposta(raw, perfil)
                except ErroLimiteTaxaIA as exc:
                    ultimo_erro = exc
                    logger.warning("Rate limit em '%s' (%s). Tentando proximo...", provedor.modelo, provedor.nome)
                except (ErroProvedorIA, json.JSONDecodeError, ValidationError, ValueError, TypeError) as exc:
                    ultimo_erro = exc
                    logger.warning("Falha em '%s' (%s): %s. Tentando proximo...", provedor.modelo, provedor.nome, exc)

            if tentativa < self._max_tentativas and espera > 0:
                logger.warning("Tentativa %s/%s falhou. Aguardando %.0fs...", tentativa, self._max_tentativas, espera)
                time.sleep(espera)
                espera += 10.0

        raise ErroProvedorIA(f"Todos os provedores de IA falharam: {ultimo_erro}") from ultimo_erro

    def _processar_resposta(self, raw_json: str, perfil: PerfilCandidato) -> AnaliseIA:
        limpo = _limpar_bloco_markdown_json(raw_json)
        dados_obj: object = json.loads(limpo)
        if not isinstance(dados_obj, dict):
            raise TypeError("Resposta JSON da IA nao e um objeto.")

        sanitizado = sanitizar_objeto_json(dados_obj)
        analise = AnaliseIA.model_validate(sanitizado)

        habilidades_validas = validar_habilidades_factuais(analise.habilidades_destacadas, perfil)
        if not habilidades_validas:
            habilidades_validas = habilidades_fallback_perfil(perfil, limite=6)
        experiencias_assertivas = _garantir_experiencias_assertivas(analise, perfil)

        return analise.model_copy(
            update={
                "habilidades_destacadas": habilidades_validas,
                "experiencias_selecionadas": experiencias_assertivas,
            }
        )

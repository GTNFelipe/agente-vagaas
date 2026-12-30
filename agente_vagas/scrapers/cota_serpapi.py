"""Gerenciamento consolidado da cota SerpAPI persistido no Supabase."""

from __future__ import annotations

import logging

import requests

from agente_vagas.core.constantes import SERPAPI_LIMITE_PADRAO
from agente_vagas.core.datas import dias_ate_data_iso, hoje_brasilia
from agente_vagas.core.http_client import criar_sessao_http
from agente_vagas.dominio.modelos import CotaSerpApi
from agente_vagas.repositorios.contratos import RepositorioCotaSerpApi

logger = logging.getLogger(__name__)

URL_CONTA_SERPAPI = "https://serpapi.com/account"


class GerenciadorCotaSerpApi:
    """Consolida saldo de multiplas chaves SerpAPI sem expor prefixos em logs."""

    def __init__(
        self,
        chaves: list[str],
        repo_cota: RepositorioCotaSerpApi,
        sessao: requests.Session | None = None,
    ) -> None:
        self._chaves = [c.strip() for c in chaves if c.strip()]
        self._repo_cota = repo_cota
        self._sessao = sessao or criar_sessao_http(retries=1, backoff_factor=0.3)

    def consultar_cota(self) -> CotaSerpApi:
        """Consulta e soma o saldo de todas as chaves configuradas."""
        if not self._chaves:
            return CotaSerpApi(dias_restantes=0, chaves_ativas=0)

        total_usadas = 0
        total_restantes = 0
        total_limite = 0
        dias_restantes = 30
        renovacao = "N/A"
        chaves_validas = 0

        for indice, chave in enumerate(self._chaves, start=1):
            dados = self._consultar_chave(indice, chave)
            if dados is None:
                continue
            chaves_validas += 1
            total_usadas += _ler_int(dados, "this_month_usage", 0)
            total_restantes += _ler_int(dados, "total_searches_left", 0)
            total_limite += _ler_int(dados, "searches_per_month", SERPAPI_LIMITE_PADRAO)
            if renovacao == "N/A":
                data_renov = dados.get("plan_renewal_date")
                if isinstance(data_renov, str) and data_renov.strip():
                    renovacao = data_renov.strip()
                    dias_restantes = dias_ate_data_iso(renovacao)

        if chaves_validas == 0:
            return CotaSerpApi(dias_restantes=0, chaves_ativas=0)

        limite_diario = max(1, total_restantes // dias_restantes) if total_restantes > 0 else 0
        return CotaSerpApi(
            usadas=total_usadas,
            restantes=total_restantes,
            limite=total_limite,
            limite_diario=limite_diario,
            dias_restantes=dias_restantes,
            renovacao=renovacao,
            chaves_ativas=chaves_validas,
        )

    def pode_executar_busca_hoje(self) -> tuple[bool, int, int]:
        """Retorna (permitido, buscas_hoje, limite_diario) usando data BRT no Supabase."""
        cota = self.consultar_cota()
        if cota.chaves_ativas == 0 or cota.limite_diario <= 0:
            return False, 0, 0
        buscas_hoje = self._repo_cota.obter_buscas_no_dia(hoje_brasilia())
        return buscas_hoje < cota.limite_diario, buscas_hoje, cota.limite_diario

    def registrar_busca_executada(self) -> int:
        """Incrementa atomicamente o contador diario da SerpAPI no Supabase."""
        return self._repo_cota.registrar_busca_no_dia(hoje_brasilia())

    def _consultar_chave(self, indice: int, chave: str) -> dict[str, object] | None:
        try:
            resposta = self._sessao.get(URL_CONTA_SERPAPI, params={"api_key": chave}, timeout=10)
            if resposta.status_code != 200:
                logger.warning("SerpAPI chave #%s retornou HTTP %s.", indice, resposta.status_code)
                return None
            dados: object = resposta.json()
            return dados if isinstance(dados, dict) else None
        except requests.RequestException as exc:
            logger.warning("Erro ao consultar cota da SerpAPI chave #%s: %s", indice, exc)
            return None


def _ler_int(dados: dict[str, object], chave: str, padrao: int) -> int:
    valor = dados.get(chave)
    if isinstance(valor, bool):
        return padrao
    if isinstance(valor, int):
        return valor
    return padrao

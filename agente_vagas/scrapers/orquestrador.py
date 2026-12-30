"""Orquestrador multicanal de scraping com queries derivadas do perfil base."""

from __future__ import annotations

import logging
import re

from agente_vagas.core.constantes import REPOSITORIOS_GITHUB_ALVO
from agente_vagas.core.datas import hoje_brasilia
from agente_vagas.core.seguranca import normalizar_texto, normalizar_url
from agente_vagas.dominio.modelos import PerfilCandidato, VagaColetada
from agente_vagas.scrapers.cota_serpapi import GerenciadorCotaSerpApi
from agente_vagas.scrapers.filtros import vaga_menciona_ia, vaga_passa_filtros
from agente_vagas.scrapers.fontes import (
    buscar_github_issues,
    buscar_google_jobs,
    buscar_linkedin_publico,
    buscar_programathor,
    buscar_rss_feed,
)
from agente_vagas.scrapers.fontes_apis_gratuitas import coletar_apis_gratuitas

logger = logging.getLogger(__name__)

SUFIXO_BUSCA_GOOGLE = "PJ Remoto"
QUERY_EXTRA_IA_LINKEDIN = "Desenvolvedor Junior IA PJ"

QUERIES_FALLBACK: tuple[str, ...] = (
    "Desenvolvedor Full Stack Junior",
    "Desenvolvedor Backend Junior",
    "Engenheiro de Software Junior",
    "Desenvolvedor Python Junior",
    "AI Engineer Junior",
)


def gerar_queries_do_perfil(perfil: PerfilCandidato) -> list[str]:
    """Deriva termos de busca limpos e deduplicados a partir de `cargos_alvo`."""
    vistas: set[str] = set()
    queries: list[str] = []
    for cargo in perfil.cargos_alvo:
        sem_parenteses = re.sub(r"\([^)]*\)", "", cargo)
        limpo = re.sub(r"[/|]+", " ", sem_parenteses)
        limpo = re.sub(r"\s+", " ", limpo).strip()
        chave = limpo.lower()
        if limpo and chave not in vistas:
            vistas.add(chave)
            queries.append(limpo)
    return queries or list(QUERIES_FALLBACK)


def _deduplicar_vagas(vagas: list[VagaColetada]) -> list[VagaColetada]:
    """Remove duplicatas em memoria entre fontes por link normalizado ou (titulo, empresa)."""
    links_vistos: set[str] = set()
    pares_vistos: set[tuple[str, str]] = set()
    unicas: list[VagaColetada] = []
    for vaga in vagas:
        link_norm = normalizar_url(vaga.link)
        par = (normalizar_texto(vaga.titulo), normalizar_texto(vaga.empresa))
        if link_norm and link_norm in links_vistos:
            continue
        if par[0] and par[1] and par in pares_vistos:
            continue
        if link_norm:
            links_vistos.add(link_norm)
        if par[0] and par[1]:
            pares_vistos.add(par)
        unicas.append(vaga)
    return unicas


class OrquestradorScraping:
    """Coordena fontes pagas (com cota) e gratuitas aplicando filtros de negocio."""

    def __init__(
        self,
        chaves_serpapi: list[str],
        gerenciador_cota: GerenciadorCotaSerpApi,
        github_token: str | None = None,
    ) -> None:
        self._chaves_serpapi = chaves_serpapi
        self._gerenciador_cota = gerenciador_cota
        self._github_token = github_token

    def coletar_todas_fontes(self, perfil: PerfilCandidato) -> list[VagaColetada]:
        """Executa coleta em todas as fontes e retorna apenas vagas elegiveis."""
        queries = gerar_queries_do_perfil(perfil)
        coletadas: list[VagaColetada] = []

        permitido, buscas_hoje, limite_diario = self._gerenciador_cota.pode_executar_busca_hoje()
        if permitido:
            dia_ano = hoje_brasilia().timetuple().tm_yday
            query_google = f"{queries[dia_ano % len(queries)]} {SUFIXO_BUSCA_GOOGLE}"
            logger.info("SerpAPI autorizada (%d/%d hoje). Query: '%s'.", buscas_hoje + 1, limite_diario, query_google)
            vagas_google = buscar_google_jobs(query_google, self._chaves_serpapi)
            if vagas_google:
                coletadas.extend(vagas_google)
                self._gerenciador_cota.registrar_busca_executada()
        else:
            logger.info("SerpAPI pulada (uso hoje: %d/%d).", buscas_hoje, limite_diario)

        for query in queries:
            coletadas.extend(buscar_linkedin_publico(keywords=query))
        coletadas.extend(buscar_linkedin_publico(keywords=QUERY_EXTRA_IA_LINKEDIN))

        coletadas.extend(buscar_programathor())
        coletadas.extend(buscar_github_issues(REPOSITORIOS_GITHUB_ALVO, github_token=self._github_token))
        coletadas.extend(buscar_rss_feed())
        coletadas.extend(coletar_apis_gratuitas())

        unicas = _deduplicar_vagas(coletadas)
        filtradas = [vaga for vaga in unicas if vaga_passa_filtros(vaga)]
        filtradas.sort(key=vaga_menciona_ia, reverse=True)
        logger.info(
            "Scraping finalizado: %d coletada(s), %d unica(s), %d elegivel(is).",
            len(coletadas),
            len(unicas),
            len(filtradas),
        )
        return filtradas

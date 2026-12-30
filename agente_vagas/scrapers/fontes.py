"""Adaptadores de coleta multicanal (Google Jobs, LinkedIn, Programathor, GitHub, RSS)."""

from __future__ import annotations

import logging
import re
import time
from urllib.parse import quote, urljoin, urlsplit

import requests
from bs4 import BeautifulSoup
from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException
from serpapi import GoogleSearch

from agente_vagas.core.constantes import REPOSITORIOS_GITHUB_ALVO, TIMEOUT_HTTP_PADRAO, URLS_RSS_PADRAO
from agente_vagas.core.http_client import criar_sessao_http, obter_url_segura
from agente_vagas.core.seguranca import ErroUrlInsegura
from agente_vagas.dominio.modelos import VagaColetada
from agente_vagas.scrapers.fontes_apis_gratuitas import limpar_html

logger = logging.getLogger(__name__)

LINKEDIN_GEOID_BRASIL = "106057199"
LINKEDIN_FILTRO_REMOTO = "2"
HOSTS_RSS_REMOTO: frozenset[str] = frozenset({"weworkremotely.com", "remotar.com.br"})

PORTAIS_PREFERENCIAIS: tuple[str, ...] = (
    "gupy.io", "linkedin.com", "glassdoor", "smartrecruiters",
    "greenhouse.io", "lever.co", "workable", "solides.jobs", "programathor",
)


def escolher_melhor_link_gratuito(apply_options: list[dict[str, object]], default_link: str) -> str:
    """Prioriza links diretos de plataformas gratuitas."""
    if not apply_options:
        return default_link
    for opt in apply_options:
        link_opt = str(opt.get("link", "")).lower()
        titulo_opt = str(opt.get("title", "")).lower()
        if any(pref in link_opt or pref in titulo_opt for pref in PORTAIS_PREFERENCIAIS):
            return str(opt.get("link", default_link))
    return str(apply_options[0].get("link", default_link))


def buscar_google_jobs(query: str, chaves: list[str], localizacao: str = "Brazil") -> list[VagaColetada]:
    """Busca vagas no Google Jobs via SerpAPI com failover entre chaves sem vazar segredos."""
    if not chaves:
        return []
    for indice, chave in enumerate(chaves, start=1):
        params = {
            "engine": "google_jobs",
            "q": query,
            "location": localizacao,
            "hl": "pt",
            "gl": "br",
            "api_key": chave,
        }
        try:
            resultados: object = GoogleSearch(params).get_dict()
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            logger.warning("SerpAPI chave #%s falhou: %s", indice, exc)
            continue

        if not isinstance(resultados, dict) or "error" in resultados:
            logger.warning("SerpAPI chave #%s retornou erro; tentando proxima.", indice)
            continue

        jobs = resultados.get("jobs_results")
        if not isinstance(jobs, list):
            return []
        vagas: list[VagaColetada] = []
        for job in jobs:
            if not isinstance(job, dict):
                continue
            raw_opts = job.get("apply_options")
            opts = [o for o in raw_opts if isinstance(o, dict)] if isinstance(raw_opts, list) else []
            link = escolher_melhor_link_gratuito(opts, str(job.get("share_link", "")))
            vagas.append(
                VagaColetada(
                    titulo=str(job.get("title") or "Vaga Tech"),
                    empresa=str(job.get("company_name") or "Empresa nao informada"),
                    link=link,
                    descricao=str(job.get("description") or ""),
                    fonte="Google Jobs",
                )
            )
        logger.info("SerpAPI chave #%s retornou %d vaga(s).", indice, len(vagas))
        return vagas
    return []


def buscar_rss_feed(
    urls: tuple[str, ...] = URLS_RSS_PADRAO,
    sessao: requests.Session | None = None,
) -> list[VagaColetada]:
    """Coleta vagas via XML nativo da biblioteca padrao (sem depender de lxml)."""
    http = sessao or criar_sessao_http(retries=1)
    vagas: list[VagaColetada] = []
    for url in urls:
        try:
            resp = obter_url_segura(http, url, timeout=TIMEOUT_HTTP_PADRAO)
            if resp.status_code != 200:
                logger.warning("RSS '%s' retornou HTTP %s.", url, resp.status_code)
                continue
            partes_url = urlsplit(url.lower())
            host_rss = (partes_url.hostname or "").removeprefix("www.")
            eh_wwr = host_rss == "weworkremotely.com"
            eh_feed_remoto = host_rss in HOSTS_RSS_REMOTO or "/remote" in partes_url.path
            raiz = ET.fromstring(resp.content)
            for item in raiz.findall(".//item")[:15]:
                titulo_bruto = (item.findtext("title") or "Vaga Tech").strip()
                empresa = "Portal Remoto / RSS"
                titulo = titulo_bruto
                if eh_wwr and ": " in titulo_bruto:
                    possivel_empresa, possivel_titulo = titulo_bruto.split(": ", 1)
                    if possivel_empresa.strip() and possivel_titulo.strip():
                        empresa = possivel_empresa.strip()
                        titulo = possivel_titulo.strip()
                link = (item.findtext("link") or "").strip()
                descricao = limpar_html(item.findtext("description"))
                vagas.append(
                    VagaColetada(
                        titulo=titulo,
                        empresa=empresa,
                        link=link,
                        descricao=descricao,
                        fonte="RSS Feed",
                        localizacao="100% Remoto" if eh_feed_remoto else "",
                    )
                )
        except (ErroUrlInsegura, requests.RequestException, ET.ParseError, DefusedXmlException) as exc:
            logger.warning("Erro ao ler RSS '%s': %s", url, exc)
    return vagas


def _eh_card_programathor(classe: str | None) -> bool:
    return bool(classe and "cell-list" in classe)


def buscar_programathor(sessao: requests.Session | None = None, paginas: int = 2) -> list[VagaColetada]:
    """Coleta vagas remotas publicas do portal Programathor preservando badges (PJ/CLT/stack)."""
    http = sessao or criar_sessao_http(retries=1)
    vagas: list[VagaColetada] = []
    links_vistos: set[str] = set()
    for pagina in range(1, max(1, paginas) + 1):
        url = f"https://programathor.com.br/jobs-city/remoto?page={pagina}"
        try:
            resp = http.get(url, timeout=TIMEOUT_HTTP_PADRAO)
        except requests.RequestException as exc:
            logger.warning("Erro ao buscar Programathor pagina %s: %s", pagina, exc)
            break
        if resp.status_code != 200:
            logger.warning("Programathor pagina %s retornou HTTP %s.", pagina, resp.status_code)
            break
        soup = BeautifulSoup(resp.content, "html.parser")
        containers = soup.find_all("div", class_=_eh_card_programathor)
        for container in containers:
            link_tag = container.find("a", href=True)
            if not link_tag:
                continue
            link = urljoin("https://programathor.com.br", str(link_tag["href"]))
            if link in links_vistos:
                continue
            links_vistos.add(link)
            titulo_tag = container.find("h3")
            spans = container.find_all("span")
            titulo = titulo_tag.get_text(strip=True) if titulo_tag else "Vaga Dev"
            empresa = spans[0].get_text(strip=True) if spans else "Programathor Tech"
            badges = container.get_text(separator=" | ", strip=True)
            vagas.append(
                VagaColetada(
                    titulo=titulo,
                    empresa=empresa,
                    link=link,
                    descricao=f"{titulo} na empresa {empresa}. Detalhes: {badges}",
                    fonte="Programathor",
                    localizacao="100% Remoto (Brasil)",
                )
            )
    return vagas


def buscar_github_issues(
    repositorios: tuple[str, ...] = REPOSITORIOS_GITHUB_ALVO,
    github_token: str | None = None,
    sessao: requests.Session | None = None,
) -> list[VagaColetada]:
    """Coleta vagas nos repositorios alvo do GitHub suportando GITHUB_TOKEN."""
    http = sessao or criar_sessao_http(retries=1)
    headers: dict[str, str] = {
        "User-Agent": "AgenteVagasBot",
        "Accept": "application/vnd.github.v3+json",
    }
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"

    vagas: list[VagaColetada] = []
    for repo in repositorios:
        try:
            url = f"https://api.github.com/repos/{repo}/issues"
            resp = http.get(
                url,
                params={"state": "open", "per_page": "15"},
                headers=headers,
                timeout=TIMEOUT_HTTP_PADRAO,
            )
            if resp.status_code != 200:
                logger.warning("GitHub API (%s) retornou HTTP %s.", repo, resp.status_code)
                continue
            issues: object = resp.json()
            if not isinstance(issues, list):
                continue
            for issue in issues:
                if not isinstance(issue, dict) or "pull_request" in issue:
                    continue
                titulo = str(issue.get("title") or "Vaga Dev")
                vagas.append(
                    VagaColetada(
                        titulo=titulo,
                        empresa=f"Comunidade GitHub ({repo.split('/')[0]})",
                        link=str(issue.get("html_url") or ""),
                        descricao=str(issue.get("body") or titulo),
                        fonte=f"GitHub Forum ({repo})",
                    )
                )
        except (requests.RequestException, ValueError) as exc:
            logger.warning("Erro ao buscar repositorio GitHub '%s': %s", repo, exc)
    return vagas


class ErroRateLimitLinkedIn(RuntimeError):
    """Lancada quando a API publica Guest do LinkedIn retorna HTTP 429."""


def buscar_linkedin_publico(
    keywords: str,
    localizacao: str = "Brazil",
    *,
    geo_id: str | None = None,
    apenas_remoto: bool = True,
    delay_detalhe: float = 1.0,
    sessao: requests.Session | None = None,
) -> list[VagaColetada]:
    """Coleta vagas na API publica Guest do LinkedIn filtrando Brasil, remoto e com descricao real."""
    http = sessao or criar_sessao_http(retries=1)
    geo_efetivo = geo_id
    if geo_efetivo is None and localizacao.strip().lower() in {"brazil", "brasil"}:
        geo_efetivo = LINKEDIN_GEOID_BRASIL
    param_geo = f"&geoId={quote(geo_efetivo)}" if geo_efetivo else ""
    filtro_remoto = f"&f_WT={LINKEDIN_FILTRO_REMOTO}" if apenas_remoto else ""
    url_busca = (
        "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
        f"?keywords={quote(keywords)}&location={quote(localizacao)}{param_geo}{filtro_remoto}&start=0"
    )
    try:
        resp = http.get(url_busca, timeout=TIMEOUT_HTTP_PADRAO)
    except requests.RequestException as exc:
        logger.warning("Falha ao buscar LinkedIn para '%s': %s", keywords, exc)
        return []
    if resp.status_code == 429:
        raise ErroRateLimitLinkedIn(f"LinkedIn retornou HTTP 429 na busca por '{keywords}'.")
    if resp.status_code != 200:
        logger.warning("LinkedIn Guest retornou HTTP %s para '%s'.", resp.status_code, keywords)
        return []
    soup = BeautifulSoup(resp.text, "html.parser")
    vagas: list[VagaColetada] = []
    for indice, card in enumerate(soup.find_all("li")[:5]):
        vaga = _parsear_card_linkedin(card, http, delay_detalhe=delay_detalhe if indice > 0 else 0.0)
        if vaga is not None:
            vagas.append(vaga)
    return vagas


def _parsear_card_linkedin(
    card: object,
    sessao: requests.Session,
    *,
    delay_detalhe: float = 0.0,
) -> VagaColetada | None:
    if not hasattr(card, "find"):
        return None
    titulo_el = card.find("h3", class_="base-search-card__title")
    empresa_el = card.find("h4", class_="base-search-card__subtitle")
    loc_el = card.find("span", class_="job-search-card__location")
    link_el = card.find("a", class_="base-card__full-link")
    if not (titulo_el and empresa_el and link_el):
        return None

    titulo = str(titulo_el.get_text(strip=True))
    empresa = str(empresa_el.get_text(strip=True))
    localizacao = str(loc_el.get_text(strip=True)) if loc_el else "Brasil"
    link = str(link_el.get("href", "")).split("?")[0]
    match = re.search(r"(?:-|/)(\d+)/?$", link)
    if not match:
        return None

    if delay_detalhe > 0:
        time.sleep(delay_detalhe)
    detalhe = _buscar_descricao_linkedin(sessao, match.group(1))
    if not detalhe:
        return None

    return VagaColetada(
        titulo=titulo,
        empresa=empresa,
        localizacao=localizacao,
        link=link,
        descricao=detalhe,
        fonte="LinkedIn Public",
    )


def _buscar_descricao_linkedin(sessao: requests.Session, job_id: str) -> str | None:
    try:
        resp = sessao.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}", timeout=8)
        if resp.status_code == 429:
            raise ErroRateLimitLinkedIn(f"LinkedIn retornou HTTP 429 ao buscar detalhe da vaga {job_id}.")
        if resp.status_code != 200:
            return None
        soup = BeautifulSoup(resp.text, "html.parser")
        desc_el = soup.find("div", class_="show-more-less-html__markup")
        return desc_el.get_text(separator="\n", strip=True) if desc_el else None
    except requests.RequestException:
        return None

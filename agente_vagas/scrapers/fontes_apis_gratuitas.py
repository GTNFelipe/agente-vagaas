"""Adaptadores de APIs publicas 100% gratuitas (Brasil e remoto internacional)."""

from __future__ import annotations

import logging
import re

import requests
from bs4 import BeautifulSoup

from agente_vagas.core.constantes import TIMEOUT_HTTP_PADRAO
from agente_vagas.core.http_client import criar_sessao_http
from agente_vagas.dominio.modelos import VagaColetada

logger = logging.getLogger(__name__)

URL_REMOTAR_API = "https://api.remotar.com.br/jobs?limit=40"
URL_REMOTIVE_API = "https://remotive.com/api/remote-jobs?category=software-dev&limit=30"
URL_JOBICY_API = "https://jobicy.com/api/v2/remote-jobs?count=30&tag=developer"
URL_HIMALAYAS_API = "https://himalayas.app/jobs/api?limit=30"
URL_REMOTEOK_API = "https://remoteok.com/api"
URL_ARBEITNOW_API = "https://www.arbeitnow.com/api/job-board-api"
URL_WORKING_NOMADS_API = "https://www.workingnomads.com/api/exposed_jobs/"

PADRAO_ACEITA_BRASIL = re.compile(
    r"\b(worldwide|anywhere|global|latam|latin\s+america|south\s+america|brazil|brasil|americas)\b",
    re.IGNORECASE,
)
PADRAO_RESTRITO_FORA = re.compile(
    r"\b(u\.?s\.?a?\.?|united\s+states|europe|eu\s+only|uk|united\s+kingdom|canada|"
    r"germany|berlin|munich|france|spain|netherlands|australia|india|emea|apac|north\s+america)\b",
    re.IGNORECASE,
)
PADRAO_CATEGORIA_DEV = re.compile(
    r"\b(dev|software|engineer|program|backend|frontend|full\s*stack|web|ai\b|ml\b|automation)",
    re.IGNORECASE,
)


def _limpar_html(bruto: object, limite: int = 3500) -> str:
    if not isinstance(bruto, str) or not bruto.strip():
        return ""
    texto = BeautifulSoup(bruto, "html.parser").get_text(separator="\n", strip=True)
    return texto[:limite]


def _localizacao_aceita_brasil(localizacao: str) -> bool:
    limpa = localizacao.strip()
    if not limpa or PADRAO_ACEITA_BRASIL.search(limpa):
        return True
    return not PADRAO_RESTRITO_FORA.search(limpa)


def _obter_json(sessao: requests.Session, url: str, fonte: str) -> object | None:
    try:
        resp = sessao.get(url, timeout=TIMEOUT_HTTP_PADRAO)
        if resp.status_code != 200:
            logger.warning("%s retornou HTTP %s.", fonte, resp.status_code)
            return None
        payload: object = resp.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Erro ao consultar %s: %s", fonte, exc)
        return None
    else:
        return payload


def _extrair_lista_str(valor: object) -> str:
    if isinstance(valor, list):
        return ", ".join(str(item).strip() for item in valor if str(item).strip())
    return str(valor).strip() if valor else ""


def _lista_dicts(container: object, chave: str) -> list[dict[str, object]]:
    if not isinstance(container, dict):
        return []
    bruto = container.get(chave)
    if not isinstance(bruto, list):
        return []
    return [item for item in bruto if isinstance(item, dict)]


def buscar_remotar_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas brasileiras 100% remotas via API publica do Remotar."""
    dados = _obter_json(sessao or criar_sessao_http(retries=1), URL_REMOTAR_API, "Remotar API")
    vagas: list[VagaColetada] = []
    for item in _lista_dicts(dados, "data"):
        job_id = str(item.get("id") or "").strip()
        link = str(item.get("externalLink") or (f"https://remotar.com.br/job/{job_id}" if job_id else "")).strip()
        tipo = _limpar_html(item.get("type"), limite=120)
        descricao = _limpar_html(item.get("description"))
        requisitos = _limpar_html(item.get("jobRequirements"), limite=1200)
        detalhes = "\n".join(b for b in (f"Regime: {tipo}" if tipo else "", descricao, requisitos) if b)
        vagas.append(
            VagaColetada(
                titulo=str(item.get("title") or "Vaga Tech").strip(),
                empresa=str(item.get("companyDisplayName") or "Empresa no Remotar").strip(),
                link=link,
                descricao=detalhes,
                fonte="Remotar API",
                localizacao="100% Remoto (Brasil)",
            )
        )
    return vagas


def buscar_remotive_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas remotas internacionais de desenvolvimento via Remotive."""
    dados = _obter_json(sessao or criar_sessao_http(retries=1), URL_REMOTIVE_API, "Remotive API")
    vagas: list[VagaColetada] = []
    for item in _lista_dicts(dados, "jobs"):
        loc = str(item.get("candidate_required_location") or "Worldwide").strip()
        if not _localizacao_aceita_brasil(loc):
            continue
        tags = _extrair_lista_str(item.get("tags"))
        tipo = str(item.get("job_type") or "").strip()
        desc = _limpar_html(item.get("description"))
        partes = [b for b in (f"Tipo: {tipo}" if tipo else "", f"Tags: {tags}" if tags else "", desc) if b]
        vagas.append(
            VagaColetada(
                titulo=str(item.get("title") or "Software Developer").strip(),
                empresa=str(item.get("company_name") or "Remotive Company").strip(),
                link=str(item.get("url") or "").strip(),
                descricao="\n".join(partes),
                fonte="Remotive API",
                localizacao=f"Remote ({loc})",
            )
        )
    return vagas


def buscar_jobicy_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas remotas de desenvolvimento via Jobicy API v2."""
    dados = _obter_json(sessao or criar_sessao_http(retries=1), URL_JOBICY_API, "Jobicy API")
    vagas: list[VagaColetada] = []
    for item in _lista_dicts(dados, "jobs"):
        loc = str(item.get("jobGeo") or "Worldwide").strip()
        if not _localizacao_aceita_brasil(loc):
            continue
        nivel = str(item.get("jobLevel") or "").strip()
        tipo = _extrair_lista_str(item.get("jobType"))
        desc = _limpar_html(item.get("jobDescription") or item.get("jobExcerpt"))
        partes = [b for b in (f"Tipo: {tipo}" if tipo else "", f"Nivel: {nivel}" if nivel else "", desc) if b]
        vagas.append(
            VagaColetada(
                titulo=str(item.get("jobTitle") or "Developer").strip(),
                empresa=str(item.get("companyName") or "Jobicy Company").strip(),
                link=str(item.get("url") or "").strip(),
                descricao="\n".join(partes),
                fonte="Jobicy API",
                localizacao=f"Remote ({loc})",
            )
        )
    return vagas


def buscar_himalayas_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas remotas via Himalayas public API."""
    dados = _obter_json(sessao or criar_sessao_http(retries=1), URL_HIMALAYAS_API, "Himalayas API")
    vagas: list[VagaColetada] = []
    for item in _lista_dicts(dados, "jobs"):
        loc = _extrair_lista_str(item.get("locationRestrictions")) or "Worldwide"
        if not _localizacao_aceita_brasil(loc):
            continue
        tipo = str(item.get("employmentType") or "").strip()
        nivel = _extrair_lista_str(item.get("seniority"))
        desc = _limpar_html(item.get("description") or item.get("excerpt"))
        partes = [b for b in (f"Tipo: {tipo}" if tipo else "", f"Senioridade: {nivel}" if nivel else "", desc) if b]
        vagas.append(
            VagaColetada(
                titulo=str(item.get("title") or "Tech Role").strip(),
                empresa=str(item.get("companyName") or "Himalayas Company").strip(),
                link=str(item.get("applicationLink") or item.get("guid") or "").strip(),
                descricao="\n".join(partes),
                fonte="Himalayas API",
                localizacao=f"Remote ({loc})",
            )
        )
    return vagas


def buscar_remoteok_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas remotas globais via RemoteOK JSON API."""
    dados = _obter_json(sessao or criar_sessao_http(retries=1), URL_REMOTEOK_API, "RemoteOK API")
    if not isinstance(dados, list):
        return []
    vagas: list[VagaColetada] = []
    for item in dados[1:31]:
        if not isinstance(item, dict):
            continue
        loc = str(item.get("location") or "Worldwide").strip()
        if not _localizacao_aceita_brasil(loc):
            continue
        tags = _extrair_lista_str(item.get("tags"))
        desc = _limpar_html(item.get("description"))
        partes = [b for b in (f"Tags: {tags}" if tags else "", desc) if b]
        vagas.append(
            VagaColetada(
                titulo=str(item.get("position") or "Developer").strip(),
                empresa=str(item.get("company") or "RemoteOK Company").strip(),
                link=str(item.get("apply_url") or item.get("url") or "").strip(),
                descricao="\n".join(partes),
                fonte="RemoteOK API",
                localizacao=f"Remote ({loc})",
            )
        )
    return vagas


def buscar_arbeitnow_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas remotas via Arbeitnow public API."""
    dados = _obter_json(sessao or criar_sessao_http(retries=1), URL_ARBEITNOW_API, "Arbeitnow API")
    vagas: list[VagaColetada] = []
    for item in _lista_dicts(dados, "data")[:40]:
        if item.get("remote") is not True:
            continue
        loc = str(item.get("location") or "Remote").strip()
        if not _localizacao_aceita_brasil(loc):
            continue
        tags = _extrair_lista_str(item.get("tags"))
        tipos = _extrair_lista_str(item.get("job_types"))
        desc = _limpar_html(item.get("description"))
        partes = [b for b in (f"Tipo: {tipos}" if tipos else "", f"Tags: {tags}" if tags else "", desc) if b]
        vagas.append(
            VagaColetada(
                titulo=str(item.get("title") or "Developer").strip(),
                empresa=str(item.get("company_name") or "Arbeitnow Company").strip(),
                link=str(item.get("url") or "").strip(),
                descricao="\n".join(partes),
                fonte="Arbeitnow API",
                localizacao=f"Remote ({loc})",
            )
        )
    return vagas


def buscar_working_nomads_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas remotas de desenvolvimento via Working Nomads exposed API."""
    dados = _obter_json(sessao or criar_sessao_http(retries=1), URL_WORKING_NOMADS_API, "Working Nomads API")
    if not isinstance(dados, list):
        return []
    vagas: list[VagaColetada] = []
    for item in dados[:40]:
        if not isinstance(item, dict):
            continue
        categoria = str(item.get("category_name") or "")
        if categoria and not PADRAO_CATEGORIA_DEV.search(categoria):
            continue
        loc = str(item.get("location") or "Anywhere").strip()
        if not _localizacao_aceita_brasil(loc):
            continue
        tags = _extrair_lista_str(item.get("tags"))
        desc = _limpar_html(item.get("description"))
        partes = [b for b in (f"Tags: {tags}" if tags else "", desc) if b]
        vagas.append(
            VagaColetada(
                titulo=str(item.get("title") or "Developer").strip(),
                empresa=str(item.get("company_name") or "Working Nomads Company").strip(),
                link=str(item.get("url") or "").strip(),
                descricao="\n".join(partes),
                fonte="Working Nomads API",
                localizacao=f"Remote ({loc})",
            )
        )
    return vagas


def coletar_apis_gratuitas(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Executa todos os adaptadores de APIs publicas gratuitas compartilhando sessao HTTP."""
    http = sessao or criar_sessao_http(retries=1)
    vagas: list[VagaColetada] = []
    for coletor in (
        buscar_remotar_api,
        buscar_remotive_api,
        buscar_jobicy_api,
        buscar_himalayas_api,
        buscar_remoteok_api,
        buscar_arbeitnow_api,
        buscar_working_nomads_api,
    ):
        vagas.extend(coletor(sessao=http))
    return vagas

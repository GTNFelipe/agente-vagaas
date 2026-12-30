"""Adaptadores de APIs publicas 100% gratuitas (Brasil e remoto internacional)."""

from __future__ import annotations

import logging
import re
from contextlib import AbstractContextManager, nullcontext

import requests
from bs4 import BeautifulSoup

from agente_vagas.core.constantes import TIMEOUT_HTTP_PADRAO
from agente_vagas.core.http_client import criar_sessao_http, obter_url_segura
from agente_vagas.core.seguranca import ErroUrlInsegura
from agente_vagas.dominio.modelos import VagaColetada

logger = logging.getLogger(__name__)

URL_REMOTAR_API = "https://api.remotar.com.br/jobs?limit=50&offset="
URL_TRAMPOS_API = "https://trampos.co/api/v2/opportunities?category=ti"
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
    r"\b(u\.?s\.?a?\.?|united\s+states|europe|eu|uk|united\s+kingdom|canada|"
    r"germany|berlin|munich|france|spain|netherlands|australia|india|emea|apac|north\s+america)\b",
    re.IGNORECASE,
)
PADRAO_CATEGORIA_DEV = re.compile(
    r"\b(dev|software|engineer|program|backend|frontend|full\s*stack|web|ai\b|ml\b|automation)",
    re.IGNORECASE,
)


def limpar_html(bruto: object, limite: int = 3500) -> str:
    """Remove marcacao HTML e trunca o texto resultante com seguranca."""
    if not isinstance(bruto, str) or not bruto.strip():
        return ""
    return BeautifulSoup(bruto, "html.parser").get_text(separator="\n", strip=True)[:limite]


def _localizacao_aceita_brasil(localizacao: str) -> bool:
    limpa = localizacao.strip()
    if not limpa or PADRAO_ACEITA_BRASIL.search(limpa):
        return True
    return not PADRAO_RESTRITO_FORA.search(limpa)


def _sessao_segura(sessao: requests.Session | None) -> AbstractContextManager[requests.Session]:
    if sessao is not None:
        return nullcontext(sessao)
    return criar_sessao_http(retries=1)


def _obter_json(sessao: requests.Session | None, url: str, fonte: str) -> object | None:
    try:
        with _sessao_segura(sessao) as http:
            resp = obter_url_segura(http, url, timeout=TIMEOUT_HTTP_PADRAO)
        if resp.status_code != 200:
            logger.warning("%s retornou HTTP %s.", fonte, resp.status_code)
            return None
        payload: object = resp.json()
    except (ErroUrlInsegura, requests.RequestException, ValueError) as exc:
        logger.warning("Erro ao consultar %s: %s", fonte, exc)
        return None
    else:
        return payload


def _extrair_lista_str(valor: object) -> str:
    if isinstance(valor, list):
        return ", ".join(str(item).strip() for item in valor if str(item).strip())
    return str(valor).strip() if valor else ""


def _primeiro_texto(item: dict[str, object], *chaves: str, padrao: str = "") -> str:
    for chave in chaves:
        bruto = item.get(chave)
        limpo = _extrair_lista_str(bruto)
        if limpo:
            return limpo
    return padrao


def _montar_descricao(*blocos: tuple[str, str]) -> str:
    return "\n".join(f"{rotulo}: {valor}" if rotulo else valor for rotulo, valor in blocos if valor)


def _lista_dicts(container: object, chave: str) -> list[dict[str, object]]:
    if not isinstance(container, dict):
        return []
    bruto = container.get(chave)
    if not isinstance(bruto, list):
        return []
    return [item for item in bruto if isinstance(item, dict)]


def buscar_remotar_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta ate 100 vagas brasileiras 100% remotas via API publica do Remotar."""
    vagas: list[VagaColetada] = []
    links_vistos: set[str] = set()
    with _sessao_segura(sessao) as http:
        for offset in (0, 50):
            dados = _obter_json(http, f"{URL_REMOTAR_API}{offset}", f"Remotar API (offset={offset})")
            for item in _lista_dicts(dados, "data"):
                job_id = _primeiro_texto(item, "id")
                link = _primeiro_texto(item, "externalLink") or (
                    f"https://remotar.com.br/job/{job_id}" if job_id else ""
                )
                if not link or link in links_vistos:
                    continue
                links_vistos.add(link)
                tipo = limpar_html(_extrair_lista_str(item.get("type")), limite=120)
                desc = _montar_descricao(
                    ("Regime", tipo),
                    ("", limpar_html(item.get("description"))),
                    ("", limpar_html(item.get("jobRequirements"), limite=1200)),
                )
                vagas.append(
                    VagaColetada(
                        titulo=_primeiro_texto(item, "title", padrao="Vaga Tech"),
                        empresa=_primeiro_texto(item, "companyDisplayName", padrao="Empresa no Remotar"),
                        link=link,
                        descricao=desc,
                        fonte="Remotar API",
                        localizacao="100% Remoto (Brasil)",
                    )
                )
    return vagas


def buscar_trampos_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas brasileiras de TI via API publica Trampos.co v2."""
    dados = _obter_json(sessao, URL_TRAMPOS_API, "Trampos API")
    vagas: list[VagaColetada] = []
    for item in _lista_dicts(dados, "opportunities"):
        if item.get("hybrid") is True:
            continue
        tipo_slug = _primeiro_texto(item, "type_slug").lower()
        if tipo_slug in {"estagio", "banco-talentos"}:
            continue
        link = _primeiro_texto(item, "apply_url")
        if not link:
            opp_id = _primeiro_texto(item, "id")
            link = f"https://trampos.co/oportunidades/{opp_id}" if opp_id else ""
        if not link:
            continue
        company = item.get("company")
        empresa = (
            _primeiro_texto(company, "name", padrao="Empresa no Trampos")
            if isinstance(company, dict)
            else _primeiro_texto(item, "custom_company_name", padrao="Empresa no Trampos")
        )
        cidade = _primeiro_texto(item, "city")
        estado = _primeiro_texto(item, "state")
        localizacao = f"{cidade}, {estado}".strip(", ") or "Brasil"
        badges = _extrair_lista_str(item.get("badges"))
        desc = _montar_descricao(
            ("Tipo", _primeiro_texto(item, "type_name")),
            ("Badges", badges),
            ("Localizacao", localizacao),
        )
        vagas.append(
            VagaColetada(
                titulo=_primeiro_texto(item, "name", padrao="Vaga TI"),
                empresa=empresa,
                link=link,
                descricao=desc,
                fonte="Trampos API",
                localizacao=localizacao,
            )
        )
    return vagas


def buscar_remotive_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas remotas internacionais de desenvolvimento via Remotive."""
    dados = _obter_json(sessao, URL_REMOTIVE_API, "Remotive API")
    vagas: list[VagaColetada] = []
    for item in _lista_dicts(dados, "jobs"):
        link = _primeiro_texto(item, "url")
        loc = _primeiro_texto(item, "candidate_required_location", padrao="Worldwide")
        if not link or not _localizacao_aceita_brasil(loc):
            continue
        desc = _montar_descricao(
            ("Tipo", _primeiro_texto(item, "job_type")),
            ("Tags", _extrair_lista_str(item.get("tags"))),
            ("", limpar_html(item.get("description"))),
        )
        vagas.append(
            VagaColetada(
                titulo=_primeiro_texto(item, "title", padrao="Software Developer"),
                empresa=_primeiro_texto(item, "company_name", padrao="Remotive Company"),
                link=link,
                descricao=desc,
                fonte="Remotive API",
                localizacao=f"Remote ({loc})",
            )
        )
    return vagas


def buscar_jobicy_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas remotas de desenvolvimento via Jobicy API v2."""
    dados = _obter_json(sessao, URL_JOBICY_API, "Jobicy API")
    vagas: list[VagaColetada] = []
    for item in _lista_dicts(dados, "jobs"):
        link = _primeiro_texto(item, "url")
        loc = _primeiro_texto(item, "jobGeo", padrao="Worldwide")
        if not link or not _localizacao_aceita_brasil(loc):
            continue
        desc = _montar_descricao(
            ("Tipo", _extrair_lista_str(item.get("jobType"))),
            ("Nivel", _primeiro_texto(item, "jobLevel")),
            ("", limpar_html(item.get("jobDescription") or item.get("jobExcerpt"))),
        )
        vagas.append(
            VagaColetada(
                titulo=_primeiro_texto(item, "jobTitle", padrao="Developer"),
                empresa=_primeiro_texto(item, "companyName", padrao="Jobicy Company"),
                link=link,
                descricao=desc,
                fonte="Jobicy API",
                localizacao=f"Remote ({loc})",
            )
        )
    return vagas


def buscar_himalayas_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas remotas via Himalayas public API."""
    dados = _obter_json(sessao, URL_HIMALAYAS_API, "Himalayas API")
    vagas: list[VagaColetada] = []
    for item in _lista_dicts(dados, "jobs"):
        link = _primeiro_texto(item, "applicationLink", "guid")
        loc = _extrair_lista_str(item.get("locationRestrictions")) or "Worldwide"
        if not link or not _localizacao_aceita_brasil(loc):
            continue
        desc = _montar_descricao(
            ("Tipo", _primeiro_texto(item, "employmentType")),
            ("Senioridade", _extrair_lista_str(item.get("seniority"))),
            ("", limpar_html(item.get("description") or item.get("excerpt"))),
        )
        vagas.append(
            VagaColetada(
                titulo=_primeiro_texto(item, "title", padrao="Tech Role"),
                empresa=_primeiro_texto(item, "companyName", padrao="Himalayas Company"),
                link=link,
                descricao=desc,
                fonte="Himalayas API",
                localizacao=f"Remote ({loc})",
            )
        )
    return vagas


def buscar_remoteok_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas remotas globais via RemoteOK JSON API."""
    dados = _obter_json(sessao, URL_REMOTEOK_API, "RemoteOK API")
    if not isinstance(dados, list):
        return []
    vagas: list[VagaColetada] = []
    for item in dados[:31]:
        if not isinstance(item, dict) or ("legal" in item and "position" not in item):
            continue
        link = _primeiro_texto(item, "apply_url", "url")
        loc = _primeiro_texto(item, "location", padrao="Worldwide")
        if not link or not _localizacao_aceita_brasil(loc):
            continue
        desc = _montar_descricao(
            ("Tags", _extrair_lista_str(item.get("tags"))),
            ("", limpar_html(item.get("description"))),
        )
        vagas.append(
            VagaColetada(
                titulo=_primeiro_texto(item, "position", padrao="Developer"),
                empresa=_primeiro_texto(item, "company", padrao="RemoteOK Company"),
                link=link,
                descricao=desc,
                fonte="RemoteOK API",
                localizacao=f"Remote ({loc})",
            )
        )
    return vagas


def buscar_arbeitnow_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas remotas via Arbeitnow public API."""
    dados = _obter_json(sessao, URL_ARBEITNOW_API, "Arbeitnow API")
    vagas: list[VagaColetada] = []
    for item in _lista_dicts(dados, "data")[:40]:
        link = _primeiro_texto(item, "url")
        loc = _primeiro_texto(item, "location", padrao="Remote")
        if item.get("remote") is not True or not link or not _localizacao_aceita_brasil(loc):
            continue
        desc = _montar_descricao(
            ("Tipo", _extrair_lista_str(item.get("job_types"))),
            ("Tags", _extrair_lista_str(item.get("tags"))),
            ("", limpar_html(item.get("description"))),
        )
        vagas.append(
            VagaColetada(
                titulo=_primeiro_texto(item, "title", padrao="Developer"),
                empresa=_primeiro_texto(item, "company_name", padrao="Arbeitnow Company"),
                link=link,
                descricao=desc,
                fonte="Arbeitnow API",
                localizacao=f"Remote ({loc})",
            )
        )
    return vagas


def buscar_working_nomads_api(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Coleta vagas remotas de desenvolvimento via Working Nomads exposed API."""
    dados = _obter_json(sessao, URL_WORKING_NOMADS_API, "Working Nomads API")
    if not isinstance(dados, list):
        return []
    vagas: list[VagaColetada] = []
    for item in dados[:40]:
        if not isinstance(item, dict):
            continue
        categoria = _primeiro_texto(item, "category_name")
        link = _primeiro_texto(item, "url")
        loc = _primeiro_texto(item, "location", padrao="Anywhere")
        if not link or (categoria and not PADRAO_CATEGORIA_DEV.search(categoria)):
            continue
        if not _localizacao_aceita_brasil(loc):
            continue
        desc = _montar_descricao(
            ("Tags", _extrair_lista_str(item.get("tags"))),
            ("", limpar_html(item.get("description"))),
        )
        vagas.append(
            VagaColetada(
                titulo=_primeiro_texto(item, "title", padrao="Developer"),
                empresa=_primeiro_texto(item, "company_name", padrao="Working Nomads Company"),
                link=link,
                descricao=desc,
                fonte="Working Nomads API",
                localizacao=f"Remote ({loc})",
            )
        )
    return vagas


def coletar_apis_gratuitas_br(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Executa adaptadores de APIs publicas gratuitas brasileiras em portugues."""
    vagas: list[VagaColetada] = []
    with _sessao_segura(sessao) as http:
        for coletor in (buscar_remotar_api, buscar_trampos_api):
            vagas.extend(coletor(sessao=http))
    return vagas


def coletar_apis_gratuitas(sessao: requests.Session | None = None) -> list[VagaColetada]:
    """Executa todos os adaptadores de APIs publicas gratuitas compartilhando sessao HTTP."""
    vagas: list[VagaColetada] = []
    with _sessao_segura(sessao) as http:
        for coletor in (
            buscar_remotar_api,
            buscar_trampos_api,
            buscar_remotive_api,
            buscar_jobicy_api,
            buscar_himalayas_api,
            buscar_remoteok_api,
            buscar_arbeitnow_api,
            buscar_working_nomads_api,
        ):
            vagas.extend(coletor(sessao=http))
    return vagas

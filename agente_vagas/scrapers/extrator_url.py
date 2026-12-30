"""Extrator seguro de vagas via URL (LinkedIn, Gupy, JSON-LD, HTML) com anti-SSRF."""

from __future__ import annotations

import json
import logging
import re
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup, Tag

from agente_vagas.core.constantes import TIMEOUT_HTTP_PADRAO, TIMEOUT_HTTP_VALIDACAO_VAGA
from agente_vagas.core.http_client import criar_sessao_http, obter_url_segura
from agente_vagas.core.seguranca import PADRAO_EMAIL, ErroUrlInsegura
from agente_vagas.documentos.sanitizador import sanitizar_texto_para_pdf

logger = logging.getLogger(__name__)

EMAILS_IGNORADOS: tuple[str, ...] = (
    "noreply", "no-reply", "donotreply", "do-not-reply",
    "support@", "suporte@", "privacy@", "privacidade@", "info@google",
    "dpo@", "lgpd@", "juridico@", "financeiro@", "comercial@", "vendas@", "sac@", "contato@",
    "example", "glassdoor", "gupy.io", "linkedin", "sentry.io", "github.com",
    "w3.org", "schema.org", "domain.com", "email.com",
)

PALAVRAS_CONTEXTO_EMAIL_RH: tuple[str, ...] = (
    "rh", "carreira", "vaga", "candidat", "recrut", "talent", "selecao", "seleção",
    "jobs", "hr", "curriculo", "currículo", "cv", "envie", "oportunidade",
)

EXPRESSOES_ENCERRAMENTO: tuple[str, ...] = (
    "vaga encerrada", "vaga finalizada", "vaga inativa", "vaga expirada",
    "vaga preenchida", "vaga desativada", "vaga suspensa",
    "não aceita mais candidaturas", "nao aceita mais candidaturas",
    "não está mais aceitando", "nao esta mais aceitando",
    "esta vaga expirou", "vaga não disponível", "vaga nao disponivel",
    "job closed", "no longer accepting applications", "job is no longer available",
    "página não encontrada", "pagina nao encontrada", "404 not found",
)

EXPRESSOES_PAYWALL_PAGINA: tuple[str, ...] = (
    "seja vip", "torne-se vip", "assine para se candidatar",
    "exclusivo para assinantes", "membro premium", "plano vip", "candidatura paga",
)


def _limpar_bloco_html(conteudo_html: str) -> str:
    if not conteudo_html:
        return ""
    return BeautifulSoup(conteudo_html, "html.parser").get_text(separator="\n", strip=True)


def _extrair_job_id_linkedin(url_final: str, url_original: str) -> str | None:
    padroes = (
        r"/jobs/view/(?:[a-zA-Z0-9\-]+-)?(\d{8,12})",
        r"currentJobId=(\d{8,12})",
        r"(\d{8,12})",
    )
    for candidato in (url_final, url_original):
        for padrao in padroes:
            match = re.search(padrao, candidato)
            if match:
                return match.group(1)
    return None


def _extrair_json_ld(soup: BeautifulSoup) -> str | None:
    for script in soup.find_all("script", type="application/ld+json"):
        if not isinstance(script, Tag) or not script.string:
            continue
        try:
            dados: object = json.loads(script.string)
        except json.JSONDecodeError:
            continue
        itens = dados if isinstance(dados, list) else [dados]
        for item in itens:
            if not isinstance(item, dict) or str(item.get("@type", "")).lower() != "jobposting":
                continue
            titulo = str(item.get("title", "")).strip()
            org = item.get("hiringOrganization", {})
            empresa = str(org.get("name", "")) if isinstance(org, dict) else str(org)
            descricao = _limpar_bloco_html(str(item.get("description", "")))
            blocos = [b for b in (f"Vaga: {titulo}" if titulo else "", f"Empresa: {empresa}" if empresa else "") if b]
            if descricao:
                blocos.append(f"\nDescricao da Vaga:\n{descricao}")
            resultado = "\n".join(blocos)
            if len(resultado) > 120:
                return sanitizar_texto_para_pdf(resultado)
    return None


def _extrair_html_generico(soup: BeautifulSoup) -> str | None:
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "svg", "iframe", "aside"]):
        tag.decompose()
    seletor_css = re.compile(r"(job[-_]?description|vaga[-_]?detalhe|posting[-_]?content|job[-_]?detail)", re.I)
    container = (
        soup.find("main")
        or soup.find("article")
        or soup.find(class_=seletor_css)
        or soup.find(id=re.compile(r"(job[-_]?description|vaga|content)", re.I))
        or soup.body
    )
    if container is None:
        return None
    texto = container.get_text(separator="\n", strip=True)
    return sanitizar_texto_para_pdf(texto) if len(texto) > 80 else None


class ExtratorUrlService:
    """Extrai descricao, verifica disponibilidade e busca e-mail de RH com anti-SSRF."""

    def __init__(self, sessao: requests.Session | None = None) -> None:
        self._sessao = sessao or criar_sessao_http(retries=1, backoff_factor=0.3)

    def extrair_texto_url(self, url: str) -> str:
        """Extrai conteudo textual de URL publica de vaga."""
        url_alvo = url.strip().rstrip(".,;)>]")
        if not url_alvo:
            return ""
        if not url_alvo.startswith(("http://", "https://")):
            url_alvo = f"https://{url_alvo}"

        url_lower = url_alvo.lower()
        try:
            if "linkedin.com" in url_lower or "lnkd.in" in url_lower:
                texto_li = self._extrair_linkedin(url_alvo)
                if texto_li:
                    return texto_li
            if "gupy.io" in url_lower:
                texto_gupy = self._extrair_gupy(url_alvo)
                if texto_gupy:
                    return texto_gupy
            return self._extrair_generico(url_alvo)
        except ErroUrlInsegura as exc:
            logger.warning("URL bloqueada pela politica anti-SSRF (%s): %s", url_alvo, exc)
            return ""
        except requests.RequestException as exc:
            logger.warning("Falha de rede ao extrair URL (%s): %s", url_alvo, exc)
            return ""

    def _extrair_linkedin(self, url: str) -> str | None:
        resp_init = obter_url_segura(self._sessao, url, timeout=TIMEOUT_HTTP_PADRAO)
        job_id = _extrair_job_id_linkedin(resp_init.url, url)
        if not job_id:
            return None
        guest_url = f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"
        resp_guest = obter_url_segura(self._sessao, guest_url, timeout=TIMEOUT_HTTP_PADRAO)
        if resp_guest.status_code != 200 or len(resp_guest.text) <= 300:
            return None
        soup = BeautifulSoup(resp_guest.text, "html.parser")
        titulo_el = soup.find("h2", class_="top-card-layout__title") or soup.find("h1")
        empresa_el = soup.find("a", class_="topcard__org-name-link") or soup.find("span", class_="topcard__flavor")
        loc_el = soup.find("span", class_="topcard__flavor--bullet")
        desc_el = soup.find("div", class_="show-more-less-html__markup") or soup.find(
            "section", class_="show-more-less-html"
        )
        itens_criterio = soup.find_all("li", class_="description__job-criteria-item")
        criterios = [c.get_text(separator=" ", strip=True) for c in itens_criterio]

        blocos = [
            f"Vaga: {titulo_el.get_text(strip=True) if titulo_el else 'Vaga no LinkedIn'}",
            f"Empresa: {empresa_el.get_text(strip=True) if empresa_el else 'Empresa no LinkedIn'}",
        ]
        if loc_el:
            blocos.append(f"Localizacao: {loc_el.get_text(strip=True)}")
        if criterios:
            blocos.append("\nCriterios da Vaga:\n" + "\n".join(criterios))
        if desc_el:
            blocos.append("\nDescricao da Vaga:\n" + desc_el.get_text(separator="\n", strip=True))
        return sanitizar_texto_para_pdf("\n".join(blocos))

    def _extrair_gupy(self, url: str) -> str | None:
        resp = obter_url_segura(self._sessao, url, timeout=TIMEOUT_HTTP_PADRAO)
        if resp.status_code != 200:
            return None
        soup = BeautifulSoup(resp.text, "html.parser")
        script = soup.find("script", id="__NEXT_DATA__")
        if not isinstance(script, Tag) or not script.string:
            return None
        try:
            data: object = json.loads(script.string)
        except json.JSONDecodeError:
            return None
        if not isinstance(data, dict):
            return None
        props = data.get("props")
        page_props = props.get("pageProps") if isinstance(props, dict) else None
        job = page_props.get("job") if isinstance(page_props, dict) else None
        if not isinstance(job, dict):
            return None

        empresa = str(job.get("careerPageName", "")).strip()
        if not empresa:
            match = re.search(r"https?://([^.]+)\.gupy\.io", url)
            empresa = match.group(1).capitalize() if match else ""

        loc = f"{job.get('city', '')}/{job.get('state', '')}".strip("/")
        modalidade_local = f"{job.get('workplaceType', '')} {loc}".strip()
        blocos = [f"Vaga: {job.get('name', '')}", f"Empresa: {empresa}"]
        if modalidade_local:
            blocos.append(f"Modalidade/Local: {modalidade_local}")
        for rotulo, chave in (
            ("Descricao da Vaga", "description"),
            ("Responsabilidades e Atribuicoes", "responsibilities"),
            ("Requisitos e Qualificacoes", "prerequisites"),
            ("Informacoes Adicionais", "additionalInformation"),
        ):
            texto = _limpar_bloco_html(str(job.get(chave, "")))
            if texto:
                blocos.append(f"\n{rotulo}:\n{texto}")
        return sanitizar_texto_para_pdf("\n".join(blocos))

    def _extrair_generico(self, url: str) -> str:
        resp = obter_url_segura(self._sessao, url, timeout=TIMEOUT_HTTP_PADRAO)
        if resp.status_code != 200:
            return ""
        soup = BeautifulSoup(resp.content, "html.parser")
        return _extrair_json_ld(soup) or _extrair_html_generico(soup) or ""

    def vaga_ainda_ativa(self, url: str, timeout: float = TIMEOUT_HTTP_VALIDACAO_VAGA) -> bool:
        """Verifica em tempo real se a vaga continua aberta e gratuita."""
        if not url or not url.startswith(("http://", "https://")):
            return False
        try:
            resp = obter_url_segura(self._sessao, url, timeout=timeout)
        except ErroUrlInsegura as exc:
            logger.warning("Validacao abortada por anti-SSRF (%s): %s", url, exc)
            return False
        except requests.RequestException as exc:
            logger.warning("Nao foi possivel checar status da vaga (%s): %s", url, exc)
            return True

        if resp.status_code in {404, 410}:
            return False
        if resp.status_code in {401, 403, 408, 429} or resp.status_code >= 500:
            logger.info(
                "Validacao HTTP %s (rate-limit/anti-bot/instabilidade) para '%s'; mantendo como ativa.",
                resp.status_code,
                url,
            )
            return True
        if resp.status_code >= 400:
            return False
        url_final_lower = resp.url.lower()
        caminho_final = urlsplit(url_final_lower).path
        if any(rota in caminho_final for rota in ("/authwall", "/login", "/uas/login", "/checkpoint/")):
            logger.info("Redirect para login/authwall em '%s'; mantendo vaga como ativa.", url)
            return True
        partes_url = [p for p in url_final_lower.replace("https://", "").replace("http://", "").split("/") if p]
        if len(partes_url) <= 1:
            return False

        texto_pagina = BeautifulSoup(resp.content, "html.parser").get_text().lower()
        if any(expr in texto_pagina for expr in EXPRESSOES_ENCERRAMENTO):
            return False
        return not any(pw in texto_pagina for pw in EXPRESSOES_PAYWALL_PAGINA)

    def extrair_email_profundo(self, url: str, timeout: float = TIMEOUT_HTTP_VALIDACAO_VAGA) -> str | None:
        """Acessa a pagina da vaga e extrai o primeiro e-mail valido em contexto de RH/recrutamento."""
        if not url or not url.startswith(("http://", "https://")):
            return None
        try:
            resp = obter_url_segura(self._sessao, url, timeout=timeout)
        except (ErroUrlInsegura, requests.RequestException) as exc:
            logger.warning("Deep scraping falhou para '%s': %s", url, exc)
            return None

        if resp.status_code >= 400:
            return None
        soup = BeautifulSoup(resp.content, "html.parser")
        for link_mailto in soup.find_all("a", href=True):
            href = str(link_mailto.get("href", ""))
            if not href.lower().startswith("mailto:"):
                continue
            candidato = href[7:].split("?", 1)[0].strip()
            match = PADRAO_EMAIL.search(candidato)
            if match:
                email = str(match.group(0))
                if not any(ign in email.lower() for ign in EMAILS_IGNORADOS):
                    return email

        texto_pagina = soup.get_text(separator=" ", strip=True)
        for match in PADRAO_EMAIL.finditer(texto_pagina):
            email = str(match.group(0))
            if any(ign in email.lower() for ign in EMAILS_IGNORADOS):
                continue
            inicio = max(0, match.start() - 120)
            fim = min(len(texto_pagina), match.end() + 120)
            janela = texto_pagina[inicio:fim].lower()
            local_email = email.lower().split("@", 1)[0]
            if any(palavra in local_email or palavra in janela for palavra in PALAVRAS_CONTEXTO_EMAIL_RH):
                return email
        return None

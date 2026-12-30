"""Fabrica de sessoes HTTP resilientes e helper GET com validacao anti-SSRF por redirect."""

from __future__ import annotations

from urllib.parse import urljoin

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from agente_vagas.core.constantes import MAX_REDIRECTS_SEGUROS, TIMEOUT_HTTP_PADRAO
from agente_vagas.core.seguranca import ErroUrlInsegura, validar_url_publica

HEADERS_NAVEGADOR_PADRAO: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
}

CODIGOS_REDIRECT: frozenset[int] = frozenset({301, 302, 303, 307, 308})


def criar_sessao_http(
    retries: int = 2,
    backoff_factor: float = 0.5,
    headers_extras: dict[str, str] | None = None,
) -> requests.Session:
    """Cria sessao HTTP com retry/backoff para falhas transitorias."""
    sessao = requests.Session()
    estrategia_retry = Retry(
        total=retries,
        read=retries,
        connect=retries,
        backoff_factor=backoff_factor,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET", "HEAD"),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=estrategia_retry)
    sessao.mount("https://", adapter)
    sessao.mount("http://", adapter)
    sessao.headers.update(HEADERS_NAVEGADOR_PADRAO)
    if headers_extras:
        sessao.headers.update(headers_extras)
    return sessao


def obter_url_segura(
    sessao: requests.Session,
    url: str,
    timeout: float = TIMEOUT_HTTP_PADRAO,
    max_redirects: int = MAX_REDIRECTS_SEGUROS,
) -> requests.Response:
    """Executa GET validando anti-SSRF antes da requisicao e em cada hop de redirect."""
    url_atual = validar_url_publica(url)
    for _ in range(max_redirects + 1):
        resposta = sessao.get(url_atual, timeout=timeout, allow_redirects=False)
        if resposta.status_code not in CODIGOS_REDIRECT:
            return resposta
        destino = resposta.headers.get("Location")
        if not destino:
            return resposta
        url_atual = validar_url_publica(urljoin(url_atual, destino))
    raise ErroUrlInsegura(f"Numero maximo de redirecionamentos excedido ({max_redirects}).")

"""Fabrica de sessoes HTTP resilientes e helper GET com validacao anti-SSRF por redirect."""

from __future__ import annotations

import socket
import sys
from urllib.parse import urljoin

import requests
import urllib3.connection
from requests.adapters import HTTPAdapter
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError
from urllib3.util import connection as urllib3_connection
from urllib3.util.retry import Retry

from agente_vagas.core.constantes import MAX_REDIRECTS_SEGUROS, TIMEOUT_HTTP_PADRAO
from agente_vagas.core.seguranca import ErroUrlInsegura, validar_resolucao_dns, validar_url_publica

HEADERS_NAVEGADOR_PADRAO: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
}

CODIGOS_REDIRECT: frozenset[int] = frozenset({301, 302, 303, 307, 308})


def _conectar_ip_validado(conn: urllib3.connection.HTTPConnection) -> socket.socket:
    """Resolve DNS, valida todos os IPs como publicos e conecta direto ao IP fixado."""
    ips_validados = validar_resolucao_dns(conn._dns_host, conn.port)
    ip_destino = ips_validados[0]
    try:
        sock = urllib3_connection.create_connection(
            (ip_destino, conn.port),
            conn.timeout,
            source_address=conn.source_address,
            socket_options=conn.socket_options,
        )
    except TimeoutError as exc:
        raise ConnectTimeoutError(
            conn,
            f"Connection to {conn.host} timed out. (connect timeout={conn.timeout})",
        ) from exc
    except OSError as exc:
        raise NewConnectionError(conn, f"Failed to establish a new connection: {exc}") from exc

    sys.audit("http.client.connect", conn, conn.host, conn.port)
    return sock


class _ConexaoHttpSegura(urllib3.connection.HTTPConnection):
    """Conexao HTTP que elimina janela TOCTOU/DNS rebinding conectando ao IP validado."""

    def _new_conn(self) -> socket.socket:
        return _conectar_ip_validado(self)


class _ConexaoHttpsSegura(urllib3.connection.HTTPSConnection):
    """Conexao HTTPS que preserva SNI/Host e conecta diretamente ao IP validado."""

    def _new_conn(self) -> socket.socket:
        return _conectar_ip_validado(self)


class _PoolHttpSeguro(HTTPConnectionPool):
    """Pool HTTP usando exclusivamente conexoes anti-SSRF."""

    ConnectionCls = _ConexaoHttpSegura


class _PoolHttpsSeguro(HTTPSConnectionPool):
    """Pool HTTPS usando exclusivamente conexoes anti-SSRF."""

    ConnectionCls = _ConexaoHttpsSegura


class _AdaptadorHttpSeguro(HTTPAdapter):
    """Adaptador requests que fixa validacao DNS no momento da conexao."""

    def init_poolmanager(
        self,
        connections: int,
        maxsize: int,
        block: bool = False,
        **pool_kwargs: object,
    ) -> None:
        super().init_poolmanager(connections, maxsize, block=block, **pool_kwargs)
        self.poolmanager.pool_classes_by_scheme = {
            "http": _PoolHttpSeguro,
            "https": _PoolHttpsSeguro,
        }


def criar_sessao_http(
    retries: int = 2,
    backoff_factor: float = 0.5,
    headers_extras: dict[str, str] | None = None,
) -> requests.Session:
    """Cria sessao HTTP com retry/backoff e validacao anti-SSRF no nivel de socket."""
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
    adapter = _AdaptadorHttpSeguro(max_retries=estrategia_retry)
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
        resposta.close()
        url_atual = validar_url_publica(urljoin(url_atual, destino))
    raise ErroUrlInsegura(f"Numero maximo de redirecionamentos excedido ({max_redirects}).")

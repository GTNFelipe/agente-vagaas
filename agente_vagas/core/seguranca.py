"""Controles de seguranca: anti-SSRF, escape HTML, sanitizacao e normalizacao."""

from __future__ import annotations

import html
import ipaddress
import re
import socket
from urllib.parse import urlsplit, urlunsplit

PADRAO_EMAIL = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
SUFIXOS_HOST_BLOQUEADOS: tuple[str, ...] = (".local", ".internal", ".localhost")
HOSTS_BLOQUEADOS: frozenset[str] = frozenset({"localhost", "metadata.google.internal"})


class ErroUrlInsegura(ValueError):
    """Lancada quando uma URL viola a politica anti-SSRF."""


def _eh_ip_publico(endereco_ip: str) -> bool:
    ip = ipaddress.ip_address(endereco_ip)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _validar_esquema_e_host(url_limpa: str) -> tuple[str, int]:
    partes = urlsplit(url_limpa)
    esquema = partes.scheme.lower()
    if esquema not in {"http", "https"}:
        raise ErroUrlInsegura(f"Esquema de URL nao permitido: {partes.scheme!r}.")

    hostname = (partes.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise ErroUrlInsegura("URL sem hostname valido.")
    if hostname in HOSTS_BLOQUEADOS or hostname.endswith(SUFIXOS_HOST_BLOQUEADOS):
        raise ErroUrlInsegura(f"Host bloqueado pela politica de seguranca: {hostname}.")

    porta_padrao = 443 if esquema == "https" else 80
    return hostname, partes.port or porta_padrao


def validar_resolucao_dns(hostname: str, porta: int) -> list[str]:
    """Resolve hostname e garante que todos os enderecos retornados sao publicos."""
    host_limpo = hostname.strip().lower().rstrip(".")
    if not host_limpo:
        raise ErroUrlInsegura("Host vazio para resolucao DNS.")
    if host_limpo in HOSTS_BLOQUEADOS or host_limpo.endswith(SUFIXOS_HOST_BLOQUEADOS):
        raise ErroUrlInsegura(f"Host bloqueado pela politica de seguranca: {host_limpo}.")

    try:
        ipaddress.ip_address(host_limpo)
    except ValueError:
        pass
    else:
        if not _eh_ip_publico(host_limpo):
            raise ErroUrlInsegura(f"Endereco IP nao publico bloqueado: {host_limpo}.")
        return [host_limpo]

    try:
        resultados = socket.getaddrinfo(host_limpo, porta, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ErroUrlInsegura(f"Nao foi possivel resolver o host '{host_limpo}'.") from exc

    if not resultados:
        raise ErroUrlInsegura(f"Host '{host_limpo}' nao retornou enderecos IP.")

    ips_validados: list[str] = []
    vistos: set[str] = set()
    for info in resultados:
        ip_str = str(info[4][0])
        if not _eh_ip_publico(ip_str):
            raise ErroUrlInsegura(f"Host '{host_limpo}' resolve para IP nao publico ({ip_str}).")
        if ip_str not in vistos:
            vistos.add(ip_str)
            ips_validados.append(ip_str)
    return ips_validados


def validar_url_publica(url: str) -> str:
    """Valida esquema http/https e garante que o host resolve apenas para IPs publicos."""
    url_limpa = url.strip()
    hostname, porta = _validar_esquema_e_host(url_limpa)
    validar_resolucao_dns(hostname, porta)
    return url_limpa


def escapar_html(texto: str) -> str:
    """Escapa texto para uso seguro dentro de mensagens HTML."""
    return html.escape(texto, quote=False)


def escapar_url_html(url: str) -> str:
    """Escapa URL para atributo href em HTML garantindo esquema seguro."""
    url_limpa = url.strip()
    esquema = urlsplit(url_limpa).scheme.lower()
    if esquema not in {"http", "https"}:
        return ""
    return html.escape(url_limpa, quote=True)


def sanitizar_nome_arquivo(texto: str, limite: int = 30, padrao: str = "Item") -> str:
    """Gera trecho seguro para nomes de arquivo no Windows e Linux."""
    limpo = re.sub(r"[^\w\-_]", "_", texto).strip("_")[:limite]
    return limpo or padrao


def extrair_primeiro_email(texto: str | None) -> str | None:
    """Retorna o primeiro e-mail encontrado no texto, se houver."""
    if not texto:
        return None
    match = PADRAO_EMAIL.search(texto)
    return match.group(0) if match else None


def normalizar_texto(texto: str) -> str:
    """Normaliza string para comparacao exata (minusculas e espacos simples)."""
    if not texto:
        return ""
    return re.sub(r"\s+", " ", texto.lower().strip())


def normalizar_url(url: str | None) -> str:
    """Normaliza URL removendo query string, fragmento e barra final."""
    if not url:
        return ""
    partes = urlsplit(url.strip())
    if not partes.scheme or not partes.netloc:
        return url.strip().lower().rstrip("/")
    caminho = partes.path.rstrip("/")
    return urlunsplit((partes.scheme.lower(), partes.netloc.lower(), caminho, "", ""))


def escapar_padrao_ilike(texto: str) -> str:
    """Escapa caracteres curinga do operador ILIKE/LIKE no PostgreSQL."""
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

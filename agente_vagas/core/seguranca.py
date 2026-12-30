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
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validar_url_publica(url: str) -> str:
    """Valida esquema http/https e garante que o host resolve apenas para IPs publicos."""
    url_limpa = url.strip()
    partes = urlsplit(url_limpa)
    if partes.scheme.lower() not in {"http", "https"}:
        raise ErroUrlInsegura(f"Esquema de URL nao permitido: {partes.scheme!r}.")

    hostname = (partes.hostname or "").strip().lower()
    if not hostname:
        raise ErroUrlInsegura("URL sem hostname valido.")

    if hostname in HOSTS_BLOQUEADOS or hostname.endswith(SUFIXOS_HOST_BLOQUEADOS):
        raise ErroUrlInsegura(f"Host bloqueado pela politica de seguranca: {hostname}.")

    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        if not _eh_ip_publico(hostname):
            raise ErroUrlInsegura(f"Endereco IP nao publico bloqueado: {hostname}.")
        return url_limpa

    porta_padrao = 443 if partes.scheme.lower() == "https" else 80
    try:
        resultados = socket.getaddrinfo(hostname, partes.port or porta_padrao, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ErroUrlInsegura(f"Nao foi possivel resolver o host '{hostname}'.") from exc

    if not resultados:
        raise ErroUrlInsegura(f"Host '{hostname}' nao retornou enderecos IP.")

    for info in resultados:
        ip_str = str(info[4][0])
        if not _eh_ip_publico(ip_str):
            raise ErroUrlInsegura(f"Host '{hostname}' resolve para IP nao publico ({ip_str}).")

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

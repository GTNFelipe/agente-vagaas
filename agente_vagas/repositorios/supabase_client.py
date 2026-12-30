"""Cliente singleton thread-safe para o Supabase."""

from __future__ import annotations

import threading
from typing import Protocol, cast

from supabase import create_client

from agente_vagas.core.config import ConfiguracoesApp


class ErroConfiguracaoBanco(RuntimeError):
    """Lancada quando credenciais obrigatorias do Supabase estao ausentes ou invalidas."""


class _RespostaSupabase(Protocol):
    data: object


class _QueryBuilder(Protocol):
    def select(self, columns: str = "*") -> _QueryBuilder: ...
    def eq(self, column: str, value: object) -> _QueryBuilder: ...
    def gte(self, column: str, value: object) -> _QueryBuilder: ...
    def in_(self, column: str, values: list[str]) -> _QueryBuilder: ...
    def order(self, column: str, *, desc: bool = False) -> _QueryBuilder: ...
    def limit(self, size: int) -> _QueryBuilder: ...
    def range(self, start: int, end: int) -> _QueryBuilder: ...
    def execute(self) -> _RespostaSupabase: ...


class ClienteSupabaseProtocol(Protocol):
    """Interface minima tipada do cliente Supabase utilizada pelos repositorios."""

    def table(self, table_name: str) -> _QueryBuilder: ...
    def rpc(self, fn: str, params: dict[str, object]) -> _QueryBuilder: ...


_LOCK_SUPABASE = threading.Lock()
_INSTANCIA_SUPABASE: ClienteSupabaseProtocol | None = None


def obter_cliente_supabase(config: ConfiguracoesApp) -> ClienteSupabaseProtocol:
    """Retorna cliente singleton do Supabase falhando rapido se credenciais faltarem."""
    global _INSTANCIA_SUPABASE
    atual = _INSTANCIA_SUPABASE
    if atual is not None:
        return atual

    with _LOCK_SUPABASE:
        atual = _INSTANCIA_SUPABASE
        if atual is not None:
            return atual
        if not config.supabase_url or not config.supabase_key:
            raise ErroConfiguracaoBanco(
                "[FAIL FAST] SUPABASE_URL e SUPABASE_KEY sao obrigatorias em producao."
            )
        cliente = cast(ClienteSupabaseProtocol, create_client(config.supabase_url, config.supabase_key))
        _INSTANCIA_SUPABASE = cliente
        return cliente


def resetar_cliente_supabase() -> None:
    """Limpa instancia singleton (uso exclusivo em testes)."""
    global _INSTANCIA_SUPABASE
    with _LOCK_SUPABASE:
        _INSTANCIA_SUPABASE = None

"""Implementacao Supabase de persistencia da cota diaria da SerpAPI."""

from __future__ import annotations

from datetime import date

from agente_vagas.repositorios.supabase_client import ClienteSupabaseProtocol


class SupabaseRepositorioCotaSerpApi:
    """Controla buscas diarias da SerpAPI na tabela cota_serpapi_diaria."""

    def __init__(self, cliente: ClienteSupabaseProtocol) -> None:
        self._cliente = cliente

    def obter_buscas_no_dia(self, data_ref: date) -> int:
        """Consulta o contador de buscas registradas para a data informada."""
        resposta = (
            self._cliente.table("cota_serpapi_diaria")
            .select("buscas_executadas")
            .eq("data_referencia", data_ref.isoformat())
            .limit(1)
            .execute()
        )
        if isinstance(resposta.data, list) and resposta.data and isinstance(resposta.data[0], dict):
            valor = resposta.data[0].get("buscas_executadas", 0)
            if isinstance(valor, int):
                return valor
        return 0

    def registrar_busca_no_dia(self, data_ref: date) -> int:
        """Incrementa atomicamente o contador de buscas via RPC SQL."""
        resposta = self._cliente.rpc(
            "incrementar_cota_serpapi",
            {"p_data": data_ref.isoformat()},
        ).execute()
        if isinstance(resposta.data, int):
            return resposta.data
        raise RuntimeError("RPC 'incrementar_cota_serpapi' nao retornou o contador atualizado.")

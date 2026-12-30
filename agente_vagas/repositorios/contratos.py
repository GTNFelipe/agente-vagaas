"""Contratos (Protocols) dos repositorios de dominio."""

from __future__ import annotations

from datetime import date, datetime
from typing import Protocol

from agente_vagas.dominio.modelos import (
    AnaliseIA,
    MetricasGerais,
    StatusVaga,
    VagaColetada,
    VagaRegistrada,
)


class RepositorioVagas(Protocol):
    """Interface de acesso e persistencia de vagas, curriculos e dossies."""

    def vaga_ja_existe(self, link: str | None, titulo: str, empresa: str) -> bool:
        """Retorna True se ja existir vaga com mesmo link ou mesmo par (titulo, empresa)."""
        ...

    def vaga_ja_candidatada(self, link: str | None, titulo: str, empresa: str) -> bool:
        """Retorna True se ja existir vaga com status 'candidatado_auto' para evitar reenvio SMTP."""
        ...

    def registrar_vaga(
        self,
        vaga: VagaColetada,
        analise: AnaliseIA | None,
        status: StatusVaga,
        nome_arquivo_pdf: str | None = None,
    ) -> str:
        """Persiste atomicamente a vaga (e opcionalmente curriculo/dossie) retornando seu UUID."""
        ...

    def obter_metricas(self, desde_utc: datetime | None = None) -> MetricasGerais:
        """Retorna metricas agregadas calculadas no banco de dados."""
        ...

    def listar_vagas_qualificadas(self, limite: int = 5, offset: int = 0) -> list[VagaRegistrada]:
        """Lista vagas qualificadas com paginacao real ordenada das mais recentes."""
        ...

    def listar_vagas_recentes(self, desde_utc: datetime, limite: int = 20) -> list[VagaRegistrada]:
        """Lista vagas analisadas a partir de um instante UTC."""
        ...

    def obter_analise_curriculo(self, vaga_id: str) -> AnaliseIA | None:
        """Retorna a analise JSON mais recente salva para a vaga informada."""
        ...


class RepositorioCotaSerpApi(Protocol):
    """Interface de persistencia da cota diaria da SerpAPI."""

    def obter_buscas_no_dia(self, data_ref: date) -> int:
        """Retorna quantas buscas foram registradas na data de referencia."""
        ...

    def registrar_busca_no_dia(self, data_ref: date) -> int:
        """Incrementa atomicamente o contador do dia e retorna o novo total."""
        ...

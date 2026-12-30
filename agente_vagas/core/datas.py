"""Helpers timezone-aware padronizados em Brasilia e UTC."""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

FUSO_BRASILIA = ZoneInfo("America/Sao_Paulo")


def agora_brasilia() -> datetime:
    """Retorna o instante atual no fuso America/Sao_Paulo."""
    return datetime.now(tz=FUSO_BRASILIA)


def agora_utc() -> datetime:
    """Retorna o instante atual em UTC."""
    return datetime.now(tz=UTC)


def hoje_brasilia() -> date:
    """Retorna a data civil atual no fuso America/Sao_Paulo."""
    return agora_brasilia().date()


def inicio_dia_brasilia_em_utc() -> datetime:
    """Retorna 00:00:00 do dia atual em Brasilia convertido para UTC."""
    inicio_brt = agora_brasilia().replace(hour=0, minute=0, second=0, microsecond=0)
    return inicio_brt.astimezone(UTC)


def dias_ate_data_iso(data_iso: str) -> int:
    """Calcula quantos dias faltam ate uma data YYYY-MM-DD (minimo 1)."""
    data_limpa = data_iso.strip()[:10]
    data_alvo = date.fromisoformat(data_limpa)
    diferenca = (data_alvo - hoje_brasilia()).days
    return max(1, diferenca)

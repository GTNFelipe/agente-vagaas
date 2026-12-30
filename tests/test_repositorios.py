"""Testes unitarios da camada de repositorios Supabase (deduplicacao, RPC e cota)."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest

from agente_vagas.core.datas import agora_utc
from agente_vagas.dominio.modelos import AnaliseIA, StatusVaga, VagaColetada
from agente_vagas.repositorios.supabase_client import (
    ErroConfiguracaoBanco,
    obter_cliente_supabase,
    resetar_cliente_supabase,
)
from agente_vagas.repositorios.supabase_cota import SupabaseRepositorioCotaSerpApi
from agente_vagas.repositorios.supabase_vagas import SupabaseRepositorioVagas
from tests.conftest import ConfiguracoesTeste


def _criar_builder_mock(data: object) -> MagicMock:
    builder = MagicMock()
    for metodo in ("select", "eq", "gte", "in_", "order", "limit", "range"):
        getattr(builder, metodo).return_value = builder
    builder.execute.return_value = MagicMock(data=data)
    return builder


def test_obter_cliente_supabase_fail_fast() -> None:
    resetar_cliente_supabase()
    cfg = ConfiguracoesTeste(supabase_url=None, supabase_key=None)
    with pytest.raises(ErroConfiguracaoBanco):
        obter_cliente_supabase(cfg)


def test_deduplicacao_por_link_e_por_par_titulo_empresa() -> None:
    cliente = MagicMock()
    builder_vazio = _criar_builder_mock([])
    builder_encontrado = _criar_builder_mock([{"id": "uuid-1"}])

    # Link diferente e par (titulo, empresa) diferente -> nao existe
    cliente.table.return_value = builder_vazio
    repo = SupabaseRepositorioVagas(cliente)
    assert repo.vaga_ja_existe("https://a.com/1", "Dev Backend Junior", "Empresa B") is False

    # Link existente -> existe
    cliente.table.side_effect = [builder_encontrado]
    assert repo.vaga_ja_existe("https://a.com/1?utm=x", "Dev Backend Junior", "Empresa B") is True

    # Link inexistente, mas par (titulo, empresa) existe -> existe
    cliente.table.side_effect = [builder_vazio, builder_encontrado]
    assert repo.vaga_ja_existe("https://outra.com/2", "Dev Backend Junior", "Empresa A") is True

    # vaga_ja_candidatada filtra por status candidatado_auto
    cliente.table.side_effect = [builder_encontrado]
    assert repo.vaga_ja_candidatada("https://a.com/1", "Dev Backend Junior", "Empresa B") is True
    builder_encontrado.eq.assert_any_call("status", StatusVaga.CANDIDATADO_AUTO.value)


def test_registrar_vaga_usa_rpc_atomica(vaga_fixture: VagaColetada, analise_fixture: AnaliseIA) -> None:
    cliente = MagicMock()
    cliente.rpc.return_value = _criar_builder_mock("uuid-123")
    repo = SupabaseRepositorioVagas(cliente)

    vaga_id = repo.registrar_vaga(vaga_fixture, analise_fixture, StatusVaga.ALERTA_MANUAL, nome_arquivo_pdf="cv.pdf")
    assert vaga_id == "uuid-123"
    cliente.rpc.assert_called_once()
    nome_rpc, params = cliente.rpc.call_args.args
    assert nome_rpc == "registrar_vaga_completa"
    assert params["p_status"] == "alerta_manual"
    assert params["p_nome_arquivo_pdf"] == "cv.pdf"


def test_obter_metricas_e_listagens() -> None:
    cliente = MagicMock()
    cliente.rpc.return_value = _criar_builder_mock(
        [
            {
                "total_analisadas": 1500,
                "total_qualificadas": 120,
                "total_auto_applies": 30,
                "total_alertas_manuais": 80,
                "total_descartadas": 1300,
                "total_encerradas": 80,
                "media_score": 74.5,
            }
        ]
    )
    repo = SupabaseRepositorioVagas(cliente)
    metricas = repo.obter_metricas(desde_utc=agora_utc())
    assert metricas.total_analisadas == 1500
    assert metricas.media_score == 74.5

    cliente.table.return_value = _criar_builder_mock(
        [
            {
                "id": "u1",
                "titulo": "Dev",
                "empresa": "ACME",
                "link": None,
                "descricao": None,
                "fonte": "LinkedIn",
                "match_score": 88,
                "justificativa": None,
                "resumo_adaptado": None,
                "status": "alerta_manual",
                "criado_em": agora_utc().isoformat(),
            }
        ]
    )
    qualificadas = repo.listar_vagas_qualificadas(limite=5, offset=0)
    assert len(qualificadas) == 1
    assert qualificadas[0].link == ""

    recentes = repo.listar_vagas_recentes(desde_utc=agora_utc(), limite=10)
    assert len(recentes) == 1


def test_obter_analise_curriculo(analise_fixture: AnaliseIA) -> None:
    cliente = MagicMock()
    cliente.table.return_value = _criar_builder_mock([{"conteudo_json": analise_fixture.model_dump(mode="json")}])
    repo = SupabaseRepositorioVagas(cliente)
    analise = repo.obter_analise_curriculo("u1")
    assert analise is not None
    assert analise.match_score == 92


def test_repositorio_cota_serpapi() -> None:
    cliente = MagicMock()
    cliente.table.return_value = _criar_builder_mock([{"buscas_executadas": 3}])
    cliente.rpc.return_value = _criar_builder_mock(4)
    repo = SupabaseRepositorioCotaSerpApi(cliente)

    hoje = date(2026, 12, 30)
    assert repo.obter_buscas_no_dia(hoje) == 3
    assert repo.registrar_busca_no_dia(hoje) == 4

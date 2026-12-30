"""Testes de filtros, cota SerpAPI consolidada, extrator seguro de URL e scrapers."""

from __future__ import annotations

import json
import socket
from unittest.mock import MagicMock

import pytest

from agente_vagas.dominio.modelos import PerfilCandidato, VagaColetada
from agente_vagas.scrapers.cota_serpapi import GerenciadorCotaSerpApi
from agente_vagas.scrapers.extrator_url import ExtratorUrlService
from agente_vagas.scrapers.filtros import (
    eh_candidatura_gratuita,
    eh_cargo_e_nivel_permitido,
    eh_vaga_publico_geral,
    eh_vaga_remota_ou_rj,
    vaga_passa_filtros,
)
from agente_vagas.scrapers.fontes import buscar_github_issues, buscar_rss_feed
from agente_vagas.scrapers.orquestrador import OrquestradorScraping, gerar_queries_do_perfil
from tests.conftest import InMemoryRepositorioCotaSerpApi


def test_filtros_de_negocio_e_correcao_pcd() -> None:
    vaga_ok = VagaColetada(
        titulo="Desenvolvedor Full Stack Junior",
        empresa="Empresa Legal",
        link="https://gupy.io/vaga/1",
        descricao="100% remoto. Valorizamos diversidade e inclusao de pessoas com deficiencia.",
    )
    assert eh_candidatura_gratuita(vaga_ok) is True
    assert eh_cargo_e_nivel_permitido(vaga_ok) is True
    assert eh_vaga_remota_ou_rj(vaga_ok) is True
    # Cláusula genérica de diversidade NÃO deve descartar a vaga
    assert eh_vaga_publico_geral(vaga_ok) is True
    assert vaga_passa_filtros(vaga_ok) is True

    vaga_exclusiva_pcd = vaga_ok.model_copy(
        update={"descricao": "Vaga exclusiva para pessoas com deficiencia. Remoto."}
    )
    assert eh_vaga_publico_geral(vaga_exclusiva_pcd) is False

    vaga_bebee = vaga_ok.model_copy(update={"link": "https://bebee.com/job/1"})
    assert eh_candidatura_gratuita(vaga_bebee) is False

    vaga_sp = vaga_ok.model_copy(update={"descricao": "Hibrido em Sao Paulo, SP."})
    assert eh_vaga_remota_ou_rj(vaga_sp) is False

    vaga_senior = vaga_ok.model_copy(update={"titulo": "Desenvolvedor Full Stack Senior"})
    assert eh_cargo_e_nivel_permitido(vaga_senior) is False


def test_cota_serpapi_consolida_multiplas_chaves() -> None:
    sessao = MagicMock()
    resp_k1 = MagicMock(
        status_code=200,
        json=lambda: {
            "this_month_usage": 20,
            "total_searches_left": 80,
            "searches_per_month": 100,
            "plan_renewal_date": "2027-01-15",
        },
    )
    resp_k2 = MagicMock(
        status_code=200,
        json=lambda: {
            "this_month_usage": 10,
            "total_searches_left": 90,
            "searches_per_month": 100,
        },
    )
    sessao.get.side_effect = [resp_k1, resp_k2, resp_k1, resp_k2]
    repo = InMemoryRepositorioCotaSerpApi()
    gerenciador = GerenciadorCotaSerpApi(["k1", "k2"], repo, sessao=sessao)
    cota = gerenciador.consultar_cota()
    assert cota.chaves_ativas == 2
    assert cota.usadas == 30
    assert cota.restantes == 170
    assert cota.limite == 200

    permitido, hoje, limite = gerenciador.pode_executar_busca_hoje()
    assert permitido is True
    assert hoje == 0
    assert limite >= 1
    assert gerenciador.registrar_busca_executada() == 1


def test_extrator_url_json_ld_gupy_e_ssrf(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    sessao = MagicMock()
    extrator = ExtratorUrlService(sessao=sessao)

    # SSRF bloqueado
    assert extrator.extrair_texto_url("http://127.0.0.1/secret") == ""
    assert extrator.vaga_ainda_ativa("http://169.254.169.254/") is False
    assert extrator.extrair_email_profundo("http://10.0.0.1/") is None

    # JSON-LD JobPosting
    ld = {
        "@type": "JobPosting",
        "title": "Dev Python Junior",
        "hiringOrganization": {"name": "TechCorp"},
        "description": (
            "<p>Buscamos dev Python com experiencia em PostgreSQL, APIs REST e testes automatizados.</p>" * 3
        ),
    }
    html_ld = f'<html><body><script type="application/ld+json">{json.dumps(ld)}</script></body></html>'
    sessao.get.return_value = MagicMock(
        status_code=200,
        headers={},
        url="https://techcorp.com/vagas/1",
        content=html_ld.encode("utf-8"),
        text=html_ld,
    )
    texto = extrator.extrair_texto_url("https://techcorp.com/vagas/1")
    assert "Dev Python Junior" in texto
    assert "TechCorp" in texto

    # Gupy __NEXT_DATA__
    next_data = {
        "props": {
            "pageProps": {
                "job": {
                    "name": "Dev Backend",
                    "careerPageName": "GupyCo",
                    "workplaceType": "remote",
                    "description": "<p>Descricao completa</p>",
                }
            }
        }
    }
    html_gupy = f'<html><body><script id="__NEXT_DATA__">{json.dumps(next_data)}</script></body></html>'
    sessao.get.return_value = MagicMock(
        status_code=200,
        headers={},
        url="https://gupyco.gupy.io/job/1",
        content=html_gupy.encode("utf-8"),
        text=html_gupy,
    )
    texto_gupy = extrator.extrair_texto_url("https://gupyco.gupy.io/job/1")
    assert "GupyCo" in texto_gupy
    assert extrator.extrair_email_profundo("https://techcorp.com/vagas/1") is None


def test_buscar_rss_stdlib_e_github_com_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    xml_rss = (
        b"<rss><channel><item>"
        b"<title>Dev Backend Junior</title>"
        b"<link>https://remotar.com.br/job/1</link>"
        b"<description>Vaga remota Python</description>"
        b"</item></channel></rss>"
    )
    sessao = MagicMock()
    sessao.get.return_value = MagicMock(status_code=200, content=xml_rss)
    vagas_rss = buscar_rss_feed(("https://remotar.com.br/feed/",), sessao=sessao)
    assert len(vagas_rss) == 1
    assert vagas_rss[0].titulo == "Dev Backend Junior"
    assert buscar_rss_feed(("http://127.0.0.1/feed.xml",), sessao=sessao) == []

    xml_malicioso = b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><rss><item>&xxe;</item></rss>'
    sessao.get.return_value = MagicMock(status_code=200, content=xml_malicioso)
    assert buscar_rss_feed(("https://remotar.com.br/feed/",), sessao=sessao) == []

    sessao.get.return_value = MagicMock(
        status_code=200,
        json=lambda: [
            {
                "title": "[Remoto] Dev Python Junior",
                "html_url": "https://github.com/org/repo/issues/1",
                "body": "Remoto",
            },
            {"title": "PR ignorada", "pull_request": {}},
        ],
    )
    vagas_gh = buscar_github_issues(("backend-br/vagas",), github_token="ghp_test", sessao=sessao)
    assert len(vagas_gh) == 1
    headers = sessao.get.call_args.kwargs["headers"]
    assert headers["Authorization"] == "Bearer ghp_test"


def test_gerar_queries_do_perfil_e_orquestrador(
    monkeypatch: pytest.MonkeyPatch,
    perfil_fixture: PerfilCandidato,
) -> None:
    queries = gerar_queries_do_perfil(perfil_fixture)
    assert "Desenvolvedor Full Stack Junior" in queries
    assert "Desenvolvedor Backend Junior" in queries

    monkeypatch.setattr("agente_vagas.scrapers.orquestrador.buscar_linkedin_publico", lambda **_kw: [])
    monkeypatch.setattr("agente_vagas.scrapers.orquestrador.buscar_programathor", lambda: [])
    monkeypatch.setattr("agente_vagas.scrapers.orquestrador.buscar_github_issues", lambda *_a, **_kw: [])
    monkeypatch.setattr("agente_vagas.scrapers.orquestrador.buscar_rss_feed", lambda: [])

    repo_cota = InMemoryRepositorioCotaSerpApi()
    cota = GerenciadorCotaSerpApi([], repo_cota)
    orq = OrquestradorScraping([], cota)
    assert orq.coletar_todas_fontes(perfil_fixture) == []


def test_extrair_email_profundo_respeita_contexto_rh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    sessao = MagicMock()
    extrator = ExtratorUrlService(sessao=sessao)

    html_mailto = (
        '<html><body><p>Duvidas: dpo@empresa.com.br</p>'
        '<a href="mailto:carreiras@empresa.com.br?subject=Vaga">Candidatar</a></body></html>'
    )
    sessao.get.return_value = MagicMock(
        status_code=200, headers={}, url="https://empresa.com.br/vaga/1", content=html_mailto.encode("utf-8")
    )
    assert extrator.extrair_email_profundo("https://empresa.com.br/vaga/1") == "carreiras@empresa.com.br"

    html_rodape = (
        "<html><body><p>Fale com comercial@empresa.com.br ou dpo@empresa.com.br. "
        + ("texto generico sem relacao " * 20)
        + "outro@empresa.com.br</p></body></html>"
    )
    sessao.get.return_value = MagicMock(
        status_code=200, headers={}, url="https://empresa.com.br/vaga/2", content=html_rodape.encode("utf-8")
    )
    assert extrator.extrair_email_profundo("https://empresa.com.br/vaga/2") is None

    html_contexto = (
        "<html><body><p>Para participar da selecao envie seu curriculo para vagas@tech.com.br.</p></body></html>"
    )
    sessao.get.return_value = MagicMock(
        status_code=200, headers={}, url="https://tech.com.br/vaga/3", content=html_contexto.encode("utf-8")
    )
    assert extrator.extrair_email_profundo("https://tech.com.br/vaga/3") == "vagas@tech.com.br"

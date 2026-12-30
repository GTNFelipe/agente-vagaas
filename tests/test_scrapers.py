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
    eh_regime_pj_compativel,
    eh_vaga_100_remota,
    eh_vaga_em_portugues,
    eh_vaga_publico_geral,
    vaga_menciona_ia,
    vaga_passa_filtros,
)
from agente_vagas.scrapers.fontes import (
    ErroRateLimitLinkedIn,
    buscar_github_issues,
    buscar_linkedin_publico,
    buscar_programathor,
    buscar_rss_feed,
)
from agente_vagas.scrapers.orquestrador import OrquestradorScraping, _deduplicar_vagas, gerar_queries_do_perfil
from tests.conftest import InMemoryRepositorioCotaSerpApi, dns_publico_fake


def _vaga_base() -> VagaColetada:
    return VagaColetada(
        titulo="Desenvolvedor Full Stack Junior",
        empresa="Empresa Legal",
        link="https://gupy.io/vaga/1",
        descricao=(
            "Contrato PJ, 100% remoto. Stack React, TypeScript e Node.js com IA Generativa. "
            "Valorizamos diversidade e inclusao de pessoas com deficiencia."
        ),
    )


def test_filtro_regime_pj() -> None:
    vaga = _vaga_base()
    assert eh_regime_pj_compativel(vaga) is True
    assert eh_regime_pj_compativel(vaga.model_copy(update={"descricao": "Remoto, CLT ou PJ. React."})) is True
    assert eh_regime_pj_compativel(vaga.model_copy(update={"descricao": "100% remoto. TypeScript."})) is False
    assert eh_regime_pj_compativel(vaga.model_copy(update={"descricao": "Regime CLT, 100% remoto."})) is False
    assert eh_regime_pj_compativel(vaga.model_copy(update={"descricao": "Carteira assinada, remoto."})) is False
    assert eh_regime_pj_compativel(vaga.model_copy(update={"descricao": "CLT. Nao aceitamos PJ."})) is False
    assert eh_regime_pj_compativel(vaga.model_copy(update={"descricao": "Nao contratamos como PJ."})) is False
    assert (
        eh_regime_pj_compativel(
            vaga.model_copy(update={"descricao": "CLT em plataforma B2B com nota fiscal e CNPJ."})
        )
        is False
    )


def test_filtro_100_remoto() -> None:
    vaga = _vaga_base()
    assert eh_vaga_100_remota(vaga) is True
    assert eh_vaga_100_remota(vaga.model_copy(update={"descricao": "PJ, hibrido no Rio de Janeiro, RJ."})) is False
    assert eh_vaga_100_remota(vaga.model_copy(update={"descricao": "PJ, presencial no Centro - RJ."})) is False
    assert eh_vaga_100_remota(vaga.model_copy(update={"descricao": "PJ, remoto com 2 dias presenciais."})) is False
    assert eh_vaga_100_remota(vaga.model_copy(update={"descricao": "Remote with in-office days."})) is False
    assert eh_vaga_100_remota(vaga.model_copy(update={"descricao": "Hibrido em Sao Paulo, SP."})) is False
    assert (
        eh_vaga_100_remota(
            vaga.model_copy(update={"descricao": "PJ, 100% remoto, sem dias presenciais, encontro presencial anual."})
        )
        is True
    )


def test_filtro_cargo_nivel_e_priorizacao_ia() -> None:
    vaga = _vaga_base()
    assert vaga_passa_filtros(vaga) is True
    assert vaga_menciona_ia(vaga) is True

    # Titulos reais do mercado sao aceitos mesmo sem mencionar IA
    vaga_eng_sw = vaga.model_copy(
        update={
            "titulo": "Engenheiro de Software Junior",
            "descricao": "Contrato PJ, 100% remoto. React, TypeScript e Node.js.",
        }
    )
    assert eh_cargo_e_nivel_permitido(vaga_eng_sw) is True
    assert vaga_passa_filtros(vaga_eng_sw) is True
    assert vaga_menciona_ia(vaga_eng_sw) is False

    assert eh_cargo_e_nivel_permitido(vaga.model_copy(update={"titulo": "Desenvolvedor Backend Jr/Pleno"})) is True
    assert eh_cargo_e_nivel_permitido(vaga.model_copy(update={"titulo": "Desenvolvedor PL/SQL Junior"})) is True
    assert eh_cargo_e_nivel_permitido(vaga.model_copy(update={"titulo": "Desenvolvedor Full Stack Pleno"})) is False
    assert eh_cargo_e_nivel_permitido(vaga.model_copy(update={"titulo": "Intermediate Backend Engineer"})) is False
    assert eh_cargo_e_nivel_permitido(vaga.model_copy(update={"titulo": "Staff Software Engineer"})) is False
    assert eh_cargo_e_nivel_permitido(vaga.model_copy(update={"titulo": "Desenvolvedor Full Stack Senior"})) is False
    assert (
        eh_cargo_e_nivel_permitido(vaga.model_copy(update={"titulo": "Banco de Talentos - Desenvolvedor IA PJ"}))
        is False
    )
    assert eh_cargo_e_nivel_permitido(vaga.model_copy(update={"titulo": "Assistente de Marketing IA Junior"})) is False
    assert eh_cargo_e_nivel_permitido(vaga.model_copy(update={"titulo": "Desenvolvedor C# .NET Junior"})) is False
    assert eh_cargo_e_nivel_permitido(vaga.model_copy(update={"titulo": "Desenvolvedor ASP.NET Junior"})) is False

    # Falsos positivos de IA nao contam para priorizacao
    vaga_falso_ia = vaga.model_copy(
        update={"descricao": "Trabalhe ai! Cursor de paginacao SQL, automacao de QA e prompt de comando."}
    )
    assert vaga_menciona_ia(vaga_falso_ia) is False


def test_filtro_pcd_e_paywall() -> None:
    vaga = _vaga_base()
    assert eh_candidatura_gratuita(vaga) is True
    assert eh_vaga_publico_geral(vaga) is True
    assert (
        eh_vaga_publico_geral(vaga.model_copy(update={"descricao": "Vaga exclusiva para pessoas com deficiencia."}))
        is False
    )
    assert eh_candidatura_gratuita(vaga.model_copy(update={"link": "https://bebee.com/job/1"})) is False


def test_filtro_idioma_portugues() -> None:
    vaga_pt = _vaga_base()
    assert eh_vaga_em_portugues(vaga_pt) is True
    vaga_en = vaga_pt.model_copy(
        update={
            "titulo": "Full-Stack Developer",
            "descricao": "We're looking for a pragmatic developer. Responsibilities include APIs. Join our team!",
        }
    )
    assert eh_vaga_em_portugues(vaga_en) is False
    assert vaga_passa_filtros(vaga_en) is False
    vaga_ingles_fluente = vaga_pt.model_copy(
        update={"descricao": "Vaga remota PJ. Requisitos: ingles fluente para reunioes diarias."}
    )
    assert eh_vaga_em_portugues(vaga_ingles_fluente) is False
    assert eh_vaga_em_portugues(vaga_pt.model_copy(update={"descricao": "Ingles: avancado."})) is False
    assert eh_vaga_em_portugues(vaga_pt.model_copy(update={"descricao": "Fluent in English required."})) is False
    # Titulo em ingles comum no Brasil com metadados curtos da Trampos nao deve ser descartado
    vaga_br_titulo_en = VagaColetada(
        titulo="Backend Engineer Junior",
        empresa="BR Tech",
        link="https://trampos.co/1",
        descricao="Tipo: Emprego\nBadges: Home Office, PJ\nLocalizacao: Sao Paulo, SP",
    )
    assert eh_vaga_em_portugues(vaga_br_titulo_en) is True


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
    monkeypatch.setattr(socket, "getaddrinfo", dns_publico_fake)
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
    monkeypatch.setattr(socket, "getaddrinfo", dns_publico_fake)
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

    xml_wwr = (
        b"<rss><channel><item>"
        b"<title>Acme Corp: Junior Full Stack Developer</title>"
        b"<link>https://weworkremotely.com/remote-jobs/1</link>"
        b"<description>&lt;p&gt;Remote React&lt;/p&gt;</description>"
        b"</item></channel></rss>"
    )
    sessao.get.return_value = MagicMock(status_code=200, headers={}, content=xml_wwr)
    vagas_wwr = buscar_rss_feed(("https://weworkremotely.com/categories/remote-programming-jobs.rss",), sessao=sessao)
    assert vagas_wwr[0].empresa == "Acme Corp"
    assert vagas_wwr[0].titulo == "Junior Full Stack Developer"
    assert vagas_wwr[0].localizacao == "100% Remoto"

    sessao.get.return_value = MagicMock(status_code=503, headers={})
    assert buscar_programathor(sessao=sessao) == []
    assert buscar_linkedin_publico("python", sessao=sessao) == []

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
    fallback_queries = gerar_queries_do_perfil(perfil_fixture.model_copy(update={"cargos_alvo": []}))
    assert "Desenvolvedor Frontend Junior" in fallback_queries

    # Deduplicacao por (titulo, empresa) mantem a copia com descricao mais longa e registra alias do link
    curta = VagaColetada(titulo="Dev Python", empresa="Acme", link="https://a/1", descricao="curta")
    longa = VagaColetada(
        titulo="Dev Python",
        empresa="Acme",
        link="https://b/2",
        descricao="descricao bem mais completa PJ IA",
    )
    terceira_alias = VagaColetada(
        titulo="Dev Python Junior",
        empresa="Acme Corp",
        link="https://b/2",
        descricao="curta 3",
    )
    quarta_alias = VagaColetada(
        titulo="Dev Python Junior",
        empresa="Acme Corp",
        link="https://c/3",
        descricao="curta 4",
    )
    unicas = _deduplicar_vagas([curta, longa, terceira_alias, quarta_alias])
    assert len(unicas) == 1
    assert unicas[0].descricao == longa.descricao

    linkedin_mock = MagicMock(return_value=[])
    monkeypatch.setattr("agente_vagas.scrapers.orquestrador.buscar_linkedin_publico", linkedin_mock)
    monkeypatch.setattr("agente_vagas.scrapers.orquestrador.buscar_programathor", lambda: [])
    monkeypatch.setattr("agente_vagas.scrapers.orquestrador.buscar_github_issues", MagicMock(return_value=[]))
    monkeypatch.setattr("agente_vagas.scrapers.orquestrador.coletar_apis_gratuitas_br", lambda: [])

    repo_cota = InMemoryRepositorioCotaSerpApi()
    cota = GerenciadorCotaSerpApi([], repo_cota)
    orq = OrquestradorScraping([], cota)
    assert orq.coletar_todas_fontes(perfil_fixture) == []
    chamadas_linkedin = [call.kwargs["keywords"] for call in linkedin_mock.call_args_list]
    assert chamadas_linkedin[-1] == "Desenvolvedor Junior IA PJ"
    assert chamadas_linkedin[:-1] == [f"{q} PJ" for q in queries[:4]]

    # Cobre branch autorizado da SerpAPI e priorizacao de vagas com IA
    vaga_sem_ia = VagaColetada(
        titulo="Engenheiro de Software Junior",
        empresa="Trad Tech",
        link="https://gupy.io/trad/1",
        descricao="PJ, 100% remoto, React e TypeScript.",
        fonte="Google Jobs",
    )
    vaga_google = VagaColetada(
        titulo="Desenvolvedor Full Stack Junior",
        empresa="AI Corp",
        link="https://gupy.io/ai/1",
        descricao="PJ, 100% remoto, uso de IA Generativa e React.",
        fonte="Google Jobs",
    )
    vaga_duplicada = vaga_google.model_copy(update={"link": "https://gupy.io/ai/1?utm_source=linkedin"})
    google_mock = MagicMock(return_value=[vaga_sem_ia, vaga_google, vaga_duplicada])
    cota_mock = MagicMock()
    cota_mock.pode_executar_busca_hoje.return_value = (True, 0, 2)
    monkeypatch.setattr("agente_vagas.scrapers.orquestrador.buscar_google_jobs", google_mock)
    orq_google = OrquestradorScraping(["k1"], cota_mock)
    resultado = orq_google.coletar_todas_fontes(perfil_fixture)
    assert len(resultado) == 2
    assert resultado[0].empresa == "AI Corp"
    assert resultado[1].empresa == "Trad Tech"
    assert google_mock.call_args.args[0].endswith("PJ Remoto")
    cota_mock.registrar_busca_executada.assert_called_once()

    # Ao receber HTTP 429 do LinkedIn, deve interromper imediatamente as queries restantes
    linkedin_429 = MagicMock(side_effect=ErroRateLimitLinkedIn("429"))
    monkeypatch.setattr("agente_vagas.scrapers.orquestrador.buscar_linkedin_publico", linkedin_429)
    orq_google.coletar_todas_fontes(perfil_fixture)
    assert linkedin_429.call_count == 1


def test_extrair_email_profundo_respeita_contexto_rh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", dns_publico_fake)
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

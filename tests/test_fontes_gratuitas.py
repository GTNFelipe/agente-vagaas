"""Testes unitarios dos 7 adaptadores de APIs publicas gratuitas."""

from __future__ import annotations

import socket
from unittest.mock import MagicMock

import pytest
import requests

from agente_vagas.scrapers.fontes_apis_gratuitas import (
    _localizacao_aceita_brasil,
    buscar_arbeitnow_api,
    buscar_himalayas_api,
    buscar_jobicy_api,
    buscar_remotar_api,
    buscar_remoteok_api,
    buscar_remotive_api,
    buscar_trampos_api,
    buscar_working_nomads_api,
    coletar_apis_gratuitas,
    coletar_apis_gratuitas_br,
)
from tests.conftest import dns_publico_fake


def _sessao_json(payload: object) -> MagicMock:
    sessao = MagicMock()
    sessao.get.return_value = MagicMock(status_code=200, headers={}, json=lambda: payload)
    return sessao


@pytest.mark.parametrize(
    ("localizacao", "esperado"),
    [
        ("", True),
        ("Worldwide", True),
        ("LATAM", True),
        ("Brazil", True),
        ("Americas / EU", True),
        ("EU", False),
        ("Remote - EU", False),
        ("USA Only", False),
        ("US/Canada", False),
        ("United Kingdom", False),
        ("Berlin, Germany", False),
    ],
)
def test_localizacao_aceita_brasil(localizacao: str, esperado: bool) -> None:
    assert _localizacao_aceita_brasil(localizacao) is esperado


def test_buscar_remotar_api_e_fallback_link_espacos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", dns_publico_fake)
    sessao = _sessao_json(
        {
            "data": [
                {
                    "id": 99,
                    "title": "Desenvolvedor Backend Junior",
                    "companyDisplayName": "BrCorp",
                    "externalLink": "   ",
                    "type": ["PJ"],
                    "description": "<p>Python e IA</p>",
                    "jobRequirements": "<p>TypeScript</p>",
                }
            ]
        }
    )
    remotar = buscar_remotar_api(sessao=sessao)
    assert len(remotar) == 1
    assert remotar[0].link == "https://remotar.com.br/job/99"
    assert remotar[0].localizacao == "100% Remoto (Brasil)"
    assert "Regime: PJ" in remotar[0].descricao
    assert sessao.get.call_count == 2


def test_buscar_trampos_api_e_coleta_br(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", dns_publico_fake)
    sessao = _sessao_json(
        {
            "opportunities": [
                {
                    "id": 123,
                    "name": "Desenvolvedor Full Stack Junior",
                    "type_name": "Emprego",
                    "type_slug": "emprego",
                    "apply_url": "https://trampos.co/oportunidades/123",
                    "hybrid": False,
                    "city": "Rio de Janeiro",
                    "state": "RJ",
                    "badges": ["Remoto", "PJ"],
                    "company": {"name": "BR Tech"},
                },
                {
                    "id": 124,
                    "name": "Dev Hibrido",
                    "type_slug": "emprego",
                    "hybrid": True,
                    "company": {"name": "Hibrido Co"},
                },
                {
                    "id": 125,
                    "name": "Banco de Talentos Dev",
                    "type_slug": "banco-talentos",
                    "hybrid": False,
                    "company": {"name": "Pool Co"},
                },
            ]
        }
    )
    vagas = buscar_trampos_api(sessao=sessao)
    assert len(vagas) == 1
    assert vagas[0].empresa == "BR Tech"
    assert "PJ" in vagas[0].descricao

    sessao_br = _sessao_json({"data": [], "opportunities": []})
    assert coletar_apis_gratuitas_br(sessao=sessao_br) == []


def test_buscar_remotive_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", dns_publico_fake)
    sessao = _sessao_json(
        {
            "jobs": [
                {
                    "title": "Full Stack Dev",
                    "company_name": "GlobalCo",
                    "url": "https://remotive.com/job/1",
                    "candidate_required_location": "Worldwide",
                    "job_type": "contract",
                    "tags": ["react", "ai"],
                    "description": "<p>Remote role</p>",
                },
                {
                    "title": "US Dev",
                    "company_name": "USCo",
                    "url": "https://remotive.com/job/2",
                    "candidate_required_location": "USA Only",
                },
            ]
        }
    )
    vagas = buscar_remotive_api(sessao=sessao)
    assert len(vagas) == 1 and vagas[0].empresa == "GlobalCo"


def test_buscar_jobicy_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", dns_publico_fake)
    sessao = _sessao_json(
        {
            "jobs": [
                {
                    "jobTitle": "Junior Python Dev",
                    "companyName": "JobicyCo",
                    "url": "https://jobicy.com/jobs/1",
                    "jobGeo": "LATAM",
                    "jobType": ["Contract"],
                    "jobLevel": "Entry",
                    "jobDescription": "<p>Python API</p>",
                }
            ]
        }
    )
    assert len(buscar_jobicy_api(sessao=sessao)) == 1


def test_buscar_himalayas_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", dns_publico_fake)
    sessao = _sessao_json(
        {
            "jobs": [
                {
                    "title": "AI Engineer",
                    "companyName": "HimCo",
                    "applicationLink": "https://himalayas.app/jobs/1",
                    "locationRestrictions": ["Brazil"],
                    "employmentType": "Contractor",
                    "seniority": ["Junior"],
                    "excerpt": "Build AI agents",
                }
            ]
        }
    )
    assert len(buscar_himalayas_api(sessao=sessao)) == 1


def test_buscar_remoteok_api_sem_header_legal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", dns_publico_fake)
    sessao = _sessao_json(
        [
            {"legal": "header"},
            {
                "position": "Junior Dev",
                "company": "RokCo",
                "apply_url": "https://remoteok.com/l/1",
                "location": "Worldwide",
                "tags": ["python"],
                "description": "<p>Remote</p>",
            },
        ]
    )
    assert len(buscar_remoteok_api(sessao=sessao)) == 1

    sessao_sem_legal = _sessao_json(
        [
            {
                "position": "Junior Dev 2",
                "company": "RokCo2",
                "apply_url": "https://remoteok.com/l/2",
                "location": "Worldwide",
            }
        ]
    )
    assert len(buscar_remoteok_api(sessao=sessao_sem_legal)) == 1


def test_buscar_arbeitnow_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", dns_publico_fake)
    sessao = _sessao_json(
        {
            "data": [
                {
                    "title": "Backend Junior",
                    "company_name": "ArbCo",
                    "url": "https://arbeitnow.com/1",
                    "remote": True,
                    "location": "Worldwide",
                    "tags": ["node"],
                    "job_types": ["contract"],
                    "description": "<p>Remote</p>",
                },
                {"title": "Onsite Dev", "remote": False, "url": "https://a/2", "location": "Berlin, Germany"},
            ]
        }
    )
    assert len(buscar_arbeitnow_api(sessao=sessao)) == 1


def test_buscar_working_nomads_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", dns_publico_fake)
    sessao = _sessao_json(
        [
            {
                "title": "Software Engineer",
                "company_name": "WnCo",
                "url": "https://workingnomads.com/1",
                "category_name": "Development",
                "location": "Anywhere",
                "tags": "python, ai",
                "description": "<p>Remote</p>",
            },
            {"title": "Sales Rep", "category_name": "Sales", "url": "https://w/2", "location": "Anywhere"},
        ]
    )
    assert len(buscar_working_nomads_api(sessao=sessao)) == 1


def test_coletar_apis_gratuitas_tolera_erros_e_http_nao_200(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", dns_publico_fake)
    sessao = MagicMock()
    sessao.get.side_effect = [
        MagicMock(status_code=500, headers={}),
        MagicMock(status_code=500, headers={}),
        requests.RequestException("timeout"),
        requests.RequestException("timeout"),
        MagicMock(status_code=200, headers={}, json=lambda: "invalido"),
        MagicMock(status_code=200, headers={}, json=lambda: {}),
        MagicMock(status_code=200, headers={}, json=lambda: "invalido"),
        MagicMock(status_code=200, headers={}, json=lambda: {}),
        MagicMock(status_code=200, headers={}, json=lambda: []),
    ]
    assert coletar_apis_gratuitas(sessao=sessao) == []

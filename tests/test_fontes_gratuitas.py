"""Testes unitarios dos 7 adaptadores de APIs publicas gratuitas."""

from __future__ import annotations

from unittest.mock import MagicMock

import requests

from agente_vagas.scrapers.fontes_apis_gratuitas import (
    _localizacao_aceita_brasil,
    buscar_arbeitnow_api,
    buscar_himalayas_api,
    buscar_jobicy_api,
    buscar_remotar_api,
    buscar_remoteok_api,
    buscar_remotive_api,
    buscar_working_nomads_api,
    coletar_apis_gratuitas,
)


def test_localizacao_aceita_brasil() -> None:
    assert _localizacao_aceita_brasil("") is True
    assert _localizacao_aceita_brasil("Worldwide") is True
    assert _localizacao_aceita_brasil("LATAM") is True
    assert _localizacao_aceita_brasil("Brazil") is True
    assert _localizacao_aceita_brasil("Americas / Europe") is True
    assert _localizacao_aceita_brasil("USA Only") is False
    assert _localizacao_aceita_brasil("United Kingdom") is False
    assert _localizacao_aceita_brasil("Berlin, Germany") is False


def test_adaptadores_apis_gratuitas_parseiam_e_filtram_localizacao() -> None:
    sessao = MagicMock()

    sessao.get.return_value = MagicMock(
        status_code=200,
        json=lambda: {
            "data": [
                {
                    "id": 99,
                    "title": "Desenvolvedor Backend Junior",
                    "companyDisplayName": "BrCorp",
                    "externalLink": "https://brcorp.io/vaga/99",
                    "type": "PJ",
                    "description": "<p>Python e IA</p>",
                    "jobRequirements": "<p>TypeScript</p>",
                }
            ]
        },
    )
    remotar = buscar_remotar_api(sessao=sessao)
    assert len(remotar) == 1 and remotar[0].localizacao == "100% Remoto (Brasil)"
    assert "Regime: PJ" in remotar[0].descricao

    sessao.get.return_value = MagicMock(
        status_code=200,
        json=lambda: {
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
        },
    )
    remotive = buscar_remotive_api(sessao=sessao)
    assert len(remotive) == 1 and remotive[0].empresa == "GlobalCo"

    sessao.get.return_value = MagicMock(
        status_code=200,
        json=lambda: {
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
        },
    )
    assert len(buscar_jobicy_api(sessao=sessao)) == 1

    sessao.get.return_value = MagicMock(
        status_code=200,
        json=lambda: {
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
        },
    )
    assert len(buscar_himalayas_api(sessao=sessao)) == 1

    sessao.get.return_value = MagicMock(
        status_code=200,
        json=lambda: [
            {"legal": "header"},
            {
                "position": "Junior Dev",
                "company": "RokCo",
                "apply_url": "https://remoteok.com/l/1",
                "location": "Worldwide",
                "tags": ["python"],
                "description": "<p>Remote</p>",
            },
        ],
    )
    assert len(buscar_remoteok_api(sessao=sessao)) == 1

    sessao.get.return_value = MagicMock(
        status_code=200,
        json=lambda: {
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
                {"title": "Onsite Dev", "remote": False, "location": "Berlin, Germany"},
            ]
        },
    )
    assert len(buscar_arbeitnow_api(sessao=sessao)) == 1

    sessao.get.return_value = MagicMock(
        status_code=200,
        json=lambda: [
            {
                "title": "Software Engineer",
                "company_name": "WnCo",
                "url": "https://workingnomads.com/1",
                "category_name": "Development",
                "location": "Anywhere",
                "tags": "python, ai",
                "description": "<p>Remote</p>",
            },
            {"title": "Sales Rep", "category_name": "Sales", "location": "Anywhere"},
        ],
    )
    assert len(buscar_working_nomads_api(sessao=sessao)) == 1


def test_coletar_apis_gratuitas_tolera_erros_e_http_nao_200() -> None:
    sessao = MagicMock()
    sessao.get.side_effect = [
        MagicMock(status_code=500),
        requests.RequestException("timeout"),
        MagicMock(status_code=200, json=lambda: "invalido"),
        MagicMock(status_code=200, json=lambda: {}),
        MagicMock(status_code=200, json=lambda: "invalido"),
        MagicMock(status_code=200, json=lambda: {}),
        MagicMock(status_code=200, json=lambda: []),
    ]
    assert coletar_apis_gratuitas(sessao=sessao) == []

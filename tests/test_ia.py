"""Testes unitarios da camada de IA (Gemini REST, Groq, Adaptador e OCR Vision)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PIL import Image

from agente_vagas.dominio.modelos import PerfilCandidato
from agente_vagas.dominio.validacao_habilidades import validar_habilidades_factuais
from agente_vagas.ia.adaptador_curriculo import AdaptadorCurriculoService
from agente_vagas.ia.extrator_ocr import ExtratorImagemOCRService
from agente_vagas.ia.prompt_curriculo import construir_prompt_adaptacao
from agente_vagas.ia.provedores import (
    ErroLimiteTaxaIA,
    ErroProvedorIA,
    ProvedorGeminiHTTP,
    montar_cadeia_provedores,
)
from tests.conftest import ConfiguracoesTeste, ProvedorIAFake


def test_gemini_http_usa_header_e_trata_429() -> None:
    sessao = MagicMock()
    sessao.post.return_value = MagicMock(
        status_code=200,
        json=lambda: {"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]},
    )
    provedor = ProvedorGeminiHTTP(api_key="segredo-gemini", modelo="gemini-3.5-flash", sessao=sessao)
    assert provedor.gerar_json("Retorne JSON") == '{"ok": true}'

    url_chamada = sessao.post.call_args.args[0]
    headers = sessao.post.call_args.kwargs["headers"]
    assert "segredo-gemini" not in url_chamada
    assert headers["x-goog-api-key"] == "segredo-gemini"

    sessao.post.return_value = MagicMock(status_code=429)
    with pytest.raises(ErroLimiteTaxaIA):
        provedor.gerar_texto("sys", "user")

    sessao.post.return_value = MagicMock(status_code=500)
    with pytest.raises(ErroProvedorIA):
        provedor.extrair_texto_imagem("abc", "image/jpeg", "transcreva")


def test_montar_cadeia_provedores_prioriza_gemini() -> None:
    cfg = ConfiguracoesTeste(gemini_api_key="g1", groq_api_key="q1")
    cadeia = montar_cadeia_provedores(cfg)
    assert cadeia[0].nome == "Google Gemini"
    assert cadeia[0].suporta_visao is True
    assert any(p.nome == "Groq" for p in cadeia)


def test_validar_habilidades_bloqueia_alucinacoes(perfil_fixture: PerfilCandidato) -> None:
    validadas = validar_habilidades_factuais(
        ["React", "AWS Lambda", "Kubernetes", "Cypress", "TypeScript", "react"],
        perfil_fixture,
    )
    assert validadas == ["React", "TypeScript"]


def test_construir_prompt_limita_descricao_e_prioriza_pj_remoto_ia(perfil_fixture: PerfilCandidato) -> None:
    prompt = construir_prompt_adaptacao("X" * 5000, perfil_fixture)
    assert "resumida para adequacao" in prompt
    assert '"regimes_aceitos"' in prompt
    assert '"modalidades_aceitas"' in prompt
    assert "match_score <= 25" in prompt
    assert "match_score <= 30" in prompt
    assert "EXCLUSIVAMENTE vagas **PJ" in prompt
    assert "prioridade maxima (85-100)" in prompt
    assert "Engenheiro de Software Junior" in prompt


def test_adaptador_fail_fast_sem_provedores(perfil_fixture: PerfilCandidato) -> None:
    servico = AdaptadorCurriculoService(provedores=[])
    with pytest.raises(ErroProvedorIA):
        servico.adaptar("Vaga Python Junior", perfil_fixture)


def test_adaptador_sanitiza_unicode_e_faz_failover(perfil_fixture: PerfilCandidato) -> None:
    payload = {
        "match_score": 90,
        "justificativa_match": "Excelente full\u2011stack",
        "resumo_adaptado": "Experiencia full\u2011stack com React\u202f19.",
        "habilidades_destacadas": ["React", "Kubernetes", "TypeScript"],
        "experiencias_selecionadas": [
            {
                "empresa": "Go Tech",
                "cargo": "Dev",
                "periodo": "2026",
                "detalhes": [f"item {i}" for i in range(8)],
            }
        ],
        "cover_letter": "Carta full\u2011stack.",
    }
    provedor_falho = ProvedorIAFake(erro=ErroLimiteTaxaIA("429"))
    provedor_ok = ProvedorIAFake(resposta_json=f"```json\n{json.dumps(payload)}\n```")
    servico = AdaptadorCurriculoService(
        provedores=[provedor_falho, provedor_ok],
        max_tentativas=1,
        espera_base_segundos=0,
    )

    analise = servico.adaptar("Vaga Full Stack React", perfil_fixture)
    assert analise.match_score == 90
    assert "\u2011" not in analise.resumo_adaptado
    assert "\u202f" not in analise.resumo_adaptado
    assert "full-stack" in analise.resumo_adaptado
    assert "Kubernetes" not in analise.habilidades_destacadas
    assert len(analise.experiencias_selecionadas[0].detalhes) == 5


def test_adaptador_nao_devolve_alucinacoes_se_todas_bloqueadas(perfil_fixture: PerfilCandidato) -> None:
    payload = {
        "match_score": 85,
        "resumo_adaptado": "Resumo",
        "habilidades_destacadas": ["Kubernetes", "AWS Lambda", "Cypress"],
    }
    servico = AdaptadorCurriculoService(
        provedores=[ProvedorIAFake(resposta_json=json.dumps(payload))],
        max_tentativas=1,
        espera_base_segundos=0,
    )
    analise = servico.adaptar("Vaga DevOps", perfil_fixture)
    assert "Kubernetes" not in analise.habilidades_destacadas
    assert "AWS Lambda" not in analise.habilidades_destacadas
    assert "TypeScript" in analise.habilidades_destacadas


def test_adaptador_failover_em_json_nao_objeto(perfil_fixture: PerfilCandidato) -> None:
    valido = json.dumps({"match_score": 82, "resumo_adaptado": "Ok", "habilidades_destacadas": ["Python"]})
    servico = AdaptadorCurriculoService(
        provedores=[ProvedorIAFake(resposta_json="[]"), ProvedorIAFake(resposta_json=valido)],
        max_tentativas=1,
        espera_base_segundos=0,
    )
    assert servico.adaptar("Vaga Python", perfil_fixture).match_score == 82


def test_extrator_ocr_usa_apenas_provedores_com_visao(tmp_path: Path) -> None:
    imagem = tmp_path / "vaga.png"
    Image.new("RGBA", (64, 64), color=(255, 0, 0, 128)).save(imagem)

    sem_visao = ProvedorIAFake(nome="Texto", suporta_visao=False)
    com_visao = ProvedorIAFake(nome="Gemini", suporta_visao=True, resposta_ocr="Dev full\u2011stack Python")
    ocr = ExtratorImagemOCRService([sem_visao, com_visao])

    texto = ocr.extrair_texto(imagem)
    assert texto == "Dev full-stack Python"

    ocr_sem_visao = ExtratorImagemOCRService([sem_visao])
    with pytest.raises(ErroProvedorIA):
        ocr_sem_visao.extrair_texto(imagem)

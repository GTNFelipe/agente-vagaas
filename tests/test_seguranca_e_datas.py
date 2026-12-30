"""Testes de seguranca (anti-SSRF, escape HTML, normalizacao), config e datas."""

from __future__ import annotations

import json
import socket
from datetime import UTC, date
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from agente_vagas.core.datas import (
    FUSO_BRASILIA,
    agora_brasilia,
    agora_utc,
    dias_ate_data_iso,
    hoje_brasilia,
    inicio_dia_brasilia_em_utc,
)
from agente_vagas.core.http_client import _ConexaoHttpSegura, criar_sessao_http, obter_url_segura
from agente_vagas.core.seguranca import (
    ErroUrlInsegura,
    escapar_html,
    escapar_padrao_ilike,
    escapar_url_html,
    extrair_primeiro_email,
    normalizar_texto,
    normalizar_url,
    sanitizar_nome_arquivo,
    validar_url_publica,
)
from agente_vagas.dominio.modelos import AnaliseIA
from agente_vagas.dominio.perfil_loader import carregar_perfil_base
from tests.conftest import ConfiguracoesTeste


@pytest.mark.parametrize(
    "url_insegura",
    [
        "file:///etc/passwd",
        "ftp://example.com/file",
        "http://localhost/admin",
        "http://localhost./admin",
        "http://127.0.0.1:8080/health",
        "http://[::ffff:127.0.0.1]/secret",
        "http://[::ffff:169.254.169.254]/latest/meta-data/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/secret",
        "http://192.168.1.10/",
        "http://servico.internal/api",
        "http://",
    ],
)
def test_validar_url_publica_bloqueia_ssrf(url_insegura: str) -> None:
    with pytest.raises(ErroUrlInsegura):
        validar_url_publica(url_insegura)


def test_validar_url_publica_permite_ip_publico(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    assert validar_url_publica("https://example.com/vaga") == "https://example.com/vaga"


def test_validar_url_publica_bloqueia_dns_para_ip_privado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))],
    )
    with pytest.raises(ErroUrlInsegura):
        validar_url_publica("https://evil.example.com/")


def test_obter_url_segura_bloqueia_redirect_para_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    sessao = criar_sessao_http(retries=0)
    resp_redirect = MagicMock(status_code=302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})
    monkeypatch.setattr(sessao, "get", lambda *_a, **_kw: resp_redirect)

    with pytest.raises(ErroUrlInsegura):
        obter_url_segura(sessao, "https://example.com/start")
    resp_redirect.close.assert_called_once()


def test_conexao_http_segura_fixa_ip_validado_e_bloqueia_privado(monkeypatch: pytest.MonkeyPatch) -> None:
    chamadas_ip: list[tuple[str, int]] = []

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))],
    )

    def _fake_create_connection(address: tuple[str, int], *_args: object, **_kwargs: object) -> MagicMock:
        chamadas_ip.append(address)
        return MagicMock(spec=socket.socket)

    monkeypatch.setattr("agente_vagas.core.http_client.urllib3_connection.create_connection", _fake_create_connection)
    conn = _ConexaoHttpSegura("example.com", 80)
    conn._new_conn()
    assert chamadas_ip == [("93.184.216.34", 80)]

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))],
    )
    with pytest.raises(ErroUrlInsegura):
        conn._new_conn()


def test_obter_url_segura_retorna_200(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    sessao = criar_sessao_http(retries=0)
    resp_ok = MagicMock(status_code=200, headers={}, url="https://example.com/ok")
    monkeypatch.setattr(sessao, "get", lambda *_a, **_kw: resp_ok)

    assert obter_url_segura(sessao, "https://example.com/ok").status_code == 200


def test_escapes_e_normalizacoes() -> None:
    assert escapar_html("<b>x & y</b>") == "&lt;b&gt;x &amp; y&lt;/b&gt;"
    assert escapar_url_html("javascript:alert(1)") == ""
    assert escapar_url_html('https://a.com/x?a=1&b="2"') == "https://a.com/x?a=1&amp;b=&quot;2&quot;"
    assert sanitizar_nome_arquivo("Empresa / S.A.!!!", limite=15) == "Empresa___S_A"
    assert sanitizar_nome_arquivo("!!!", padrao="Padrao") == "Padrao"
    assert extrair_primeiro_email("Envie para rh@empresa.com.br hoje") == "rh@empresa.com.br"
    assert extrair_primeiro_email(None) is None
    assert normalizar_texto("  Dev   Backend  ") == "dev backend"
    assert normalizar_url("https://Site.com/Vaga/?utm=1#top") == "https://site.com/Vaga"
    assert escapar_padrao_ilike(r"a%b_c\d") == r"a\%b\_c\\d"


def test_datas_timezone_aware() -> None:
    assert agora_brasilia().tzinfo == FUSO_BRASILIA
    assert agora_utc().tzinfo == UTC
    assert isinstance(hoje_brasilia(), date)
    inicio = inicio_dia_brasilia_em_utc()
    assert inicio.tzinfo == UTC
    assert dias_ate_data_iso("2000-01-01") == 1


def test_config_sanitiza_urls_e_chaves() -> None:
    cfg = ConfiguracoesTeste(
        supabase_url='  "meu-projeto.supabase.co/"  ',
        serpapi_keys="chave1, chave2; chave1",
        google_api_key="gem-key",
        gmail_user="user@gmail.com",
    )
    assert cfg.supabase_url == "https://meu-projeto.supabase.co"
    assert cfg.chaves_serpapi == ["chave1", "chave2"]
    assert cfg.chave_gemini_efetiva == "gem-key"
    assert cfg.email_notificacao_efetivo == "user@gmail.com"

    with pytest.raises(ValidationError):
        ConfiguracoesTeste(supabase_url="http://inseguro.supabase.co")

    with pytest.raises(ValidationError):
        ConfiguracoesTeste(supabase_url="https://")


def test_analise_ia_normaliza_genero_recrutador() -> None:
    assert AnaliseIA.model_validate({"match_score": 80, "genero_recrutador": "f"}).genero_recrutador == "F"
    assert AnaliseIA.model_validate({"match_score": 80, "genero_recrutador": " M "}).genero_recrutador == "M"
    assert AnaliseIA.model_validate({"match_score": 80, "genero_recrutador": "desconhecido"}).genero_recrutador == "N/A"


def test_carregar_perfil_base_env_e_arquivo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    dados = {"nome": "Teste", "cargos_alvo": ["Dev Python Junior"]}
    monkeypatch.setenv("MASTER_PROFILE_JSON", json.dumps(dados))
    assert carregar_perfil_base().nome == "Teste"

    monkeypatch.setenv("MASTER_PROFILE_JSON", "[]")
    with pytest.raises(TypeError):
        carregar_perfil_base()

    monkeypatch.delenv("MASTER_PROFILE_JSON", raising=False)
    arquivo = tmp_path / "perfil.json"
    arquivo.write_text(json.dumps(dados), encoding="utf-8")
    assert carregar_perfil_base(arquivo).nome == "Teste"

    with pytest.raises(FileNotFoundError):
        carregar_perfil_base(tmp_path / "inexistente.json")

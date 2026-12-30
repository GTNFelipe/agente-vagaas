"""Testes de sanitizacao, geracao de PDF/Dossie/Carta, e-mail anti-XSS e Telegram."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from agente_vagas.documentos.gerador_carta import gerar_carta_apresentacao
from agente_vagas.documentos.gerador_dossie import gerar_dossie_markdown
from agente_vagas.documentos.gerador_pdf import gerar_pdf_curriculo
from agente_vagas.documentos.sanitizador import sanitizar_texto_para_pdf
from agente_vagas.dominio.modelos import (
    AnaliseIA,
    CotaSerpApi,
    MetricasGerais,
    PerfilCandidato,
    ResumoVarredura,
    VagaColetada,
)
from agente_vagas.notificacoes.email_sender import EnviadorEmailService
from agente_vagas.notificacoes.formatadores import (
    formatar_notificacao_vaga,
    formatar_relatorio_diario,
    formatar_relatorio_semanal_html,
    formatar_relatorio_semanal_telegram,
    formatar_resumo_varredura,
    montar_botao_link_vaga,
)
from agente_vagas.notificacoes.telegram_client import ClienteTelegram
from tests.conftest import ConfiguracoesTeste


def test_sanitizacao_remove_quadrado_full_stack() -> None:
    bruto = "Desenvolvimento full\u2011stack com React\u202f19 e \u201cqualidade\u201d \u25a0"
    limpo = sanitizar_texto_para_pdf(bruto)
    assert "\u2011" not in limpo
    assert "\u202f" not in limpo
    assert "full-stack" in limpo
    assert "React 19" in limpo
    assert '"qualidade"' in limpo


def test_gerar_pdf_dossie_e_carta(
    tmp_path: Path,
    perfil_fixture: PerfilCandidato,
    vaga_fixture: VagaColetada,
    analise_fixture: AnaliseIA,
) -> None:
    pdf = gerar_pdf_curriculo(perfil_fixture, analise_fixture, tmp_path / "cv.pdf")
    dossie = gerar_dossie_markdown(vaga_fixture, analise_fixture, tmp_path)
    carta = gerar_carta_apresentacao(vaga_fixture, analise_fixture, perfil_fixture, tmp_path)

    assert pdf.exists() and pdf.stat().st_size > 500
    assert dossie.exists() and "Startup Alpha" in dossie.read_text(encoding="utf-8")
    assert carta.exists() and "Prezada Ana," in carta.read_text(encoding="utf-8")


def test_email_sender_escapa_html_e_usa_perfil_real(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    perfil_fixture: PerfilCandidato,
    vaga_fixture: VagaColetada,
    analise_fixture: AnaliseIA,
) -> None:
    smtp_mock = MagicMock()
    cm_mock = MagicMock()
    cm_mock.__enter__.return_value = smtp_mock
    cm_mock.__exit__.return_value = False
    monkeypatch.setattr(
        "agente_vagas.notificacoes.email_sender.smtplib.SMTP_SSL",
        MagicMock(return_value=cm_mock),
    )

    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    vaga_com_email = vaga_fixture.model_copy(update={"email_candidatura": "rh@alpha.com"})

    cfg = ConfiguracoesTeste(gmail_user="eu@gmail.com", gmail_app_password="senha")
    enviador = EnviadorEmailService(cfg)
    ok = enviador.enviar_candidatura(vaga_com_email, analise_fixture, perfil_fixture, pdf)

    assert ok is True
    smtp_mock.send_message.assert_called_once()
    smtp_mock.quit.assert_not_called()
    msg_enviada = smtp_mock.send_message.call_args.args[0]
    html_part = msg_enviada.get_payload()[0].get_payload(decode=True).decode("utf-8")
    assert "<script>" not in html_part
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_part
    assert "Felipe Teste" in html_part
    assert "Candidato" not in msg_enviada["Subject"]


def test_cliente_telegram_fallback_html_e_valida_anexo(tmp_path: Path) -> None:
    sessao = MagicMock()
    sessao.post.side_effect = [
        MagicMock(
            status_code=400,
            headers={"content-type": "application/json"},
            json=lambda: {"description": "can't parse entities"},
            text="error",
        ),
        MagicMock(status_code=200),
    ]
    cliente = ClienteTelegram("token-123", sessao=sessao)
    assert cliente.enviar_mensagem("123", "<b>quebrado") is True
    assert sessao.post.call_count == 2

    arquivo = tmp_path / "doc.pdf"
    arquivo.write_bytes(b"pdf")
    sessao.post.side_effect = None
    sessao.post.return_value = MagicMock(
        status_code=500,
        headers={"content-type": "text/plain"},
        text="Internal error",
    )
    assert cliente.enviar_documento("123", arquivo) is False


def test_formatadores_escapam_html_e_usam_limiar_80(
    vaga_fixture: VagaColetada,
    analise_fixture: AnaliseIA,
) -> None:
    msg = formatar_notificacao_vaga(vaga_fixture, analise_fixture, modo_auto=True)
    assert "&lt;script&gt;" in msg
    assert montar_botao_link_vaga("javascript:alert(1)") is None
    assert montar_botao_link_vaga("https://empresa.com/vaga") is not None

    resumo = ResumoVarredura(vagas_coletadas=10, vagas_novas_processadas=1, vagas_auto_applied=1)
    assert "80%" in formatar_resumo_varredura(resumo)

    metricas = MetricasGerais(total_analisadas=20, total_qualificadas=5, total_auto_applies=2, media_score=82.5)
    cota = CotaSerpApi(usadas=10, restantes=90, limite=100, chaves_ativas=1, renovacao="2027-01-10")
    assert "2027-01-10" in formatar_relatorio_diario(metricas, cota, automatico=True)
    assert "Match &lt; 80%" in formatar_relatorio_semanal_html(metricas)
    assert "Match &lt; 80%" in formatar_relatorio_semanal_telegram(metricas)

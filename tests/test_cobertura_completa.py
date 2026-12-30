"""Testes complementares de adaptadores, polling, comandos e bootstrap."""

from __future__ import annotations

import socket
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from agente_vagas.bootstrap import montar_aplicacao
from agente_vagas.casos_uso.enviar_historico import EnviarHistoricoUseCase
from agente_vagas.casos_uso.executar_varredura import ExecutarVarreduraUseCase
from agente_vagas.casos_uso.processar_vaga import ProcessarVagaUseCase
from agente_vagas.casos_uso.relatorio_diario_cli import executar_relatorio_diario
from agente_vagas.core.logging_config import configurar_logging
from agente_vagas.dominio.modelos import AnaliseIA, PerfilCandidato, StatusVaga, VagaColetada
from agente_vagas.ia.adaptador_curriculo import AdaptadorCurriculoService
from agente_vagas.ia.provedores import ErroLimiteTaxaIA, ErroProvedorIA, ProvedorGroq
from agente_vagas.notificacoes.telegram_client import ClienteTelegram
from agente_vagas.repositorios.supabase_client import resetar_cliente_supabase
from agente_vagas.scrapers.cota_serpapi import GerenciadorCotaSerpApi
from agente_vagas.scrapers.extrator_url import ExtratorUrlService
from agente_vagas.scrapers.fontes import (
    ErroRateLimitLinkedIn,
    buscar_google_jobs,
    buscar_linkedin_publico,
    buscar_programathor,
    escolher_melhor_link_gratuito,
)
from agente_vagas.telegram.chat_ia import AssistenteChatIA
from agente_vagas.telegram.comandos import ControladorComandosTelegram
from agente_vagas.telegram.parser_entrada import (
    eh_conteudo_vaga,
    extrair_chat_id,
    extrair_file_id_maior_foto,
    extrair_titulo_e_empresa,
    parsear_limite_historico,
)
from agente_vagas.telegram.polling import BotTelegramPolling, adquirir_trava_instancia, prevenir_sono_sistema
from tests.conftest import (
    ConfiguracoesTeste,
    InMemoryRepositorioCotaSerpApi,
    InMemoryRepositorioVagas,
    ProvedorIAFake,
    dns_publico_fake,
)


def test_provedor_groq_texto_json_e_visao() -> None:
    cliente = MagicMock()
    cliente.chat.completions.create.return_value = MagicMock(
        choices=[MagicMock(message=MagicMock(content="  ok  "))]
    )
    groq_sem_visao = ProvedorGroq(cliente, modelo="openai/gpt-oss-20b", suporta_visao=False)
    assert groq_sem_visao.nome == "Groq"
    assert groq_sem_visao.modelo == "openai/gpt-oss-20b"
    assert groq_sem_visao.gerar_texto("sys", "usr") == "ok"
    assert groq_sem_visao.gerar_json("usr") == "ok"
    with pytest.raises(ErroProvedorIA):
        groq_sem_visao.extrair_texto_imagem("abc", "image/jpeg", "ocr")

    groq_visao = ProvedorGroq(cliente, modelo="qwen/qwen3.8-27b", suporta_visao=True)
    assert groq_visao.extrair_texto_imagem("abc", "image/jpeg", "ocr") == "ok"

    cliente.chat.completions.create.return_value = MagicMock(
        choices=[MagicMock(message=MagicMock(content=""))]
    )
    with pytest.raises(ErroProvedorIA):
        groq_visao.gerar_texto("sys", "usr")

    # Erro de rate limit
    from groq import RateLimitError

    resp_429 = MagicMock(status_code=429)
    cliente.chat.completions.create.side_effect = RateLimitError("429", response=resp_429, body=None)
    with pytest.raises(ErroLimiteTaxaIA):
        groq_visao.gerar_json("usr")


def test_cliente_telegram_updates_download_e_saude(tmp_path: Path) -> None:
    sessao = MagicMock()
    sessao.get.return_value = MagicMock(
        status_code=200,
        json=lambda: {"result": [{"update_id": 10}]},
    )
    cliente = ClienteTelegram("token-123", sessao=sessao)
    assert cliente.obter_updates(0) == [{"update_id": 10}]
    assert cliente.verificar_saude() is True

    sessao.get.side_effect = [
        MagicMock(status_code=200, json=lambda: {"result": {"file_path": "photos/a.jpg"}}),
        MagicMock(status_code=200, content=b"img-bytes"),
    ]
    destino = tmp_path / "a.jpg"
    assert cliente.baixar_arquivo("fid", destino) is True
    assert destino.read_bytes() == b"img-bytes"


def test_fontes_google_programathor_e_linkedin(monkeypatch: pytest.MonkeyPatch) -> None:
    assert escolher_melhor_link_gratuito([], "https://def.com") == "https://def.com"
    assert (
        escolher_melhor_link_gratuito(
            [{"title": "Outros", "link": "https://x.com"}, {"title": "Gupy", "link": "https://a.gupy.io/1"}],
            "https://def.com",
        )
        == "https://a.gupy.io/1"
    )

    mock_search = MagicMock()
    mock_search.return_value.get_dict.return_value = {
        "jobs_results": [
            {
                "title": "Dev Python Junior",
                "company_name": "ACME",
                "share_link": "https://share.com",
                "apply_options": [{"title": "LinkedIn", "link": "https://linkedin.com/jobs/view/1"}],
                "description": "Remoto",
            }
        ]
    }
    monkeypatch.setattr("agente_vagas.scrapers.fontes.GoogleSearch", mock_search)
    vagas_google = buscar_google_jobs("python", ["k1"])
    assert len(vagas_google) == 1
    assert vagas_google[0].fonte == "Google Jobs"

    sessao = MagicMock()
    html_pt = (
        '<div class="cell-list"><a href="/jobs/1"><h3>Dev Backend</h3>'
        "<span>EmpresaX</span></a></div>"
    )
    sessao.get.return_value = MagicMock(status_code=200, content=html_pt.encode("utf-8"))
    vagas_pt = buscar_programathor(sessao=sessao, paginas=1)
    assert len(vagas_pt) == 1
    assert vagas_pt[0].localizacao == "100% Remoto (Brasil)"
    assert "Dev Backend" in vagas_pt[0].descricao

    html_li_busca = (
        '<ul><li><h3 class="base-search-card__title">Dev Python</h3>'
        '<h4 class="base-search-card__subtitle">LiCorp</h4>'
        '<span class="job-search-card__location">Remoto</span>'
        '<a class="base-card__full-link" href="https://linkedin.com/jobs/view/dev-12345678?ref=x"></a></li></ul>'
    )
    html_li_det = '<div class="show-more-less-html__markup">Descricao detalhada</div>'
    sessao.get.side_effect = [
        MagicMock(status_code=200, text=html_li_busca),
        MagicMock(status_code=200, text=html_li_det),
    ]
    vagas_li = buscar_linkedin_publico("python", delay_detalhe=0, sessao=sessao)
    assert len(vagas_li) == 1
    assert vagas_li[0].descricao == "Descricao detalhada"
    url_busca = sessao.get.call_args_list[1].args[0]
    assert "geoId=106057199" in url_busca
    assert "f_WT=2" in url_busca

    # Quando detalhe retorna 429, deve descartar o stub e interromper o lote para evitar bloqueio
    html_li_sp = (
        '<ul><li><h3 class="base-search-card__title">Dev Python</h3>'
        '<h4 class="base-search-card__subtitle">LiCorp</h4>'
        '<span class="job-search-card__location">São Paulo, SP</span>'
        '<a class="base-card__full-link" href="https://linkedin.com/jobs/view/dev-99999999"></a></li>'
        '<li><h3 class="base-search-card__title">Dev React</h3>'
        '<h4 class="base-search-card__subtitle">OutraCo</h4>'
        '<span class="job-search-card__location">Remoto</span>'
        '<a class="base-card__full-link" href="https://linkedin.com/jobs/view/dev-88888888"></a></li></ul>'
    )
    sessao.get.reset_mock()
    sessao.get.side_effect = [
        MagicMock(status_code=200, text=html_li_sp),
        MagicMock(status_code=429, text=""),
    ]
    with pytest.raises(ErroRateLimitLinkedIn):
        buscar_linkedin_publico("python", delay_detalhe=0, sessao=sessao)
    assert sessao.get.call_count == 2

    # Para localizacao fora do Brasil, nao deve enviar geoId brasileiro
    sessao.get.side_effect = [MagicMock(status_code=200, text="<ul></ul>")]
    buscar_linkedin_publico("python", localizacao="United States", delay_detalhe=0, sessao=sessao)
    assert "geoId=" not in sessao.get.call_args_list[-1].args[0]


def test_extrator_url_linkedin_html_generico_e_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", dns_publico_fake)
    sessao = MagicMock()
    extrator = ExtratorUrlService(sessao=sessao)

    html_guest = (
        '<html><body><h2 class="top-card-layout__title">Dev Full Stack</h2>'
        '<a class="topcard__org-name-link">InovaTech</a>'
        '<span class="topcard__flavor--bullet">Remoto</span>'
        '<div class="show-more-less-html__markup">' + ("Requisitos completos da vaga. " * 20) + "</div></body></html>"
    )
    sessao.get.side_effect = [
        MagicMock(status_code=200, headers={}, url="https://www.linkedin.com/jobs/view/987654321"),
        MagicMock(
            status_code=200,
            headers={},
            url="https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/987654321",
            text=html_guest,
        ),
    ]
    texto_li = extrator.extrair_texto_url("https://lnkd.in/abc")
    assert "InovaTech" in texto_li

    sessao.get.side_effect = None
    sessao.get.return_value = MagicMock(
        status_code=200,
        headers={},
        url="https://empresa.com/vagas/abc",
        content=b"<html><body><p>Vaga aberta. Envie para talento@empresa.com.br</p></body></html>",
    )
    assert extrator.vaga_ainda_ativa("https://empresa.com/vagas/abc") is True
    assert extrator.extrair_email_profundo("https://empresa.com/vagas/abc") == "talento@empresa.com.br"

    sessao.get.return_value = MagicMock(
        status_code=200,
        headers={},
        url="https://empresa.com/vagas/abc",
        content=b"<html><body>Vaga encerrada</body></html>",
    )
    assert extrator.vaga_ainda_ativa("https://empresa.com/vagas/abc") is False

    # Rate-limit / anti-bot / timeout / 5xx / authwall / checkpoint nao devem descartar vaga como encerrada
    for codigo_transitorio in (401, 403, 408, 429, 503):
        sessao.get.return_value = MagicMock(
            status_code=codigo_transitorio,
            headers={},
            url="https://www.linkedin.com/jobs/view/123",
            content=b"",
        )
        assert extrator.vaga_ainda_ativa("https://www.linkedin.com/jobs/view/123") is True

    for url_wall in (
        "https://www.linkedin.com/authwall?trk=guest",
        "https://www.linkedin.com/checkpoint/lg/sign-in-submit",
    ):
        sessao.get.return_value = MagicMock(
            status_code=200,
            headers={},
            url=url_wall,
            content=b"<html><body>Sign in</body></html>",
        )
        assert extrator.vaga_ainda_ativa("https://www.linkedin.com/jobs/view/123") is True

    for codigo_fechado in (400, 404, 410):
        sessao.get.return_value = MagicMock(
            status_code=codigo_fechado,
            headers={},
            url="https://empresa.com/vagas/404",
            content=b"",
        )
        assert extrator.vaga_ainda_ativa("https://empresa.com/vagas/404") is False


def test_comandos_telegram_foto_historico_vaga_e_buscar(
    perfil_fixture: PerfilCandidato,
    vaga_fixture: VagaColetada,
    analise_fixture: AnaliseIA,
) -> None:
    repo = InMemoryRepositorioVagas()
    repo.registrar_vaga(vaga_fixture, analise_fixture, StatusVaga.ALERTA_MANUAL, nome_arquivo_pdf="cv.pdf")

    telegram_mock = MagicMock()
    telegram_mock.baixar_arquivo.return_value = True
    telegram_mock.enviar_mensagem.return_value = True
    telegram_mock.enviar_documento.return_value = True
    ocr_mock = MagicMock()
    ocr_mock.extrair_texto.return_value = "Vaga: Dev Python\nEmpresa: Acme\nRequisitos: Python e SQL remoto."
    extrator_mock = MagicMock()
    extrator_mock.extrair_texto_url.return_value = "Vaga: Dev React\nEmpresa: Beta\nRequisitos: React e TypeScript."

    cota = GerenciadorCotaSerpApi([], InMemoryRepositorioCotaSerpApi())
    provedor = ProvedorIAFake(resposta_json=analise_fixture.model_dump_json())
    adaptador = AdaptadorCurriculoService([provedor], espera_base_segundos=0)
    processar_vaga = ProcessarVagaUseCase(
        adaptador=adaptador,
        repositorio=repo,
        extrator_url=extrator_mock,
        enviador_email=None,
        cliente_telegram=telegram_mock,
        chat_id_padrao="999",
    )
    varredura = ExecutarVarreduraUseCase(
        orquestrador=MagicMock(coletar_todas_fontes=MagicMock(return_value=[])),
        repositorio=repo,
        extrator_url=extrator_mock,
        processar_vaga=processar_vaga,
        cliente_telegram=telegram_mock,
        chat_id_padrao="999",
        delay_entre_vagas=0,
    )
    historico = EnviarHistoricoUseCase(repositorio=repo, adaptador=adaptador, telegram=telegram_mock)
    controlador = ControladorComandosTelegram(
        chat_id_autorizado="999",
        telegram=telegram_mock,
        carregador_perfil=lambda: perfil_fixture,
        repositorio=repo,
        gerenciador_cota=cota,
        extrator_url=extrator_mock,
        extrator_ocr=ocr_mock,
        processar_vaga=processar_vaga,
        executar_varredura=varredura,
        enviar_historico=historico,
        assistente_chat=AssistenteChatIA([provedor], repo, cota),
    )

    # Foto autorizada -> OCR -> processamento
    controlador.processar_update(
        {"message": {"chat": {"id": 999}, "photo": [{"file_id": "f1"}], "caption": "olhe essa"}},
        assincrono=False,
    )
    ocr_mock.extrair_texto.assert_called_once()

    # /historico 3
    controlador.processar_update({"message": {"chat": {"id": 999}, "text": "/historico 3"}}, assincrono=False)
    assert telegram_mock.enviar_documento.call_count >= 1

    # /vaga com URL
    controlador.processar_update(
        {"message": {"chat": {"id": 999}, "text": "/vaga https://linkedin.com/jobs/view/123"}},
        assincrono=False,
    )
    extrator_mock.extrair_texto_url.assert_called_once()

    # /buscar
    controlador.processar_update({"message": {"chat": {"id": 999}, "text": "/buscar"}}, assincrono=False)

    # Comando desconhecido e /vaga vazio
    controlador.processar_update({"message": {"chat": {"id": 999}, "text": "/vaga"}}, assincrono=False)
    controlador.processar_update({"message": {"chat": {"id": 999}, "text": "/naoexiste"}}, assincrono=False)


def test_polling_ciclo_e_trava() -> None:
    telegram_mock = MagicMock()
    telegram_mock.obter_updates.return_value = [{"update_id": 42, "message": {"chat": {"id": 999}, "text": "/ajuda"}}]
    controlador_mock = MagicMock()
    polling = BotTelegramPolling(telegram_mock, controlador_mock)
    assert polling.executar_ciclo() == 1
    controlador_mock.processar_update.assert_called_once()

    trava = adquirir_trava_instancia(porta=0)
    assert trava is not None
    porta_ocupada = trava.getsockname()[1]
    assert adquirir_trava_instancia(porta=porta_ocupada) is None

    # Se a porta ja estiver ocupada, iniciar() deve retornar imediatamente sem entrar em loop
    polling_ocupado = BotTelegramPolling(telegram_mock, controlador_mock, porta_trava=porta_ocupada)
    polling_ocupado.iniciar()
    assert telegram_mock.obter_updates.call_count == 1
    prevenir_sono_sistema()
    trava.close()


def test_cliente_telegram_erros_409_json_invalido_e_anexo_ok(tmp_path: Path) -> None:
    sessao = MagicMock()
    sessao.get.return_value = MagicMock(status_code=409)
    cliente = ClienteTelegram("token-123", sessao=sessao)
    assert cliente.obter_updates(0) == []

    resp_json_ruim = MagicMock(status_code=200)
    resp_json_ruim.json.side_effect = ValueError("json ruim")
    sessao.get.return_value = resp_json_ruim
    assert cliente.obter_updates(0) == []

    sessao.get.return_value = MagicMock(status_code=500)
    assert cliente.obter_updates(0) == []
    assert cliente.baixar_arquivo("fid", tmp_path / "x.jpg") is False
    assert cliente.verificar_saude() is False

    import requests

    sessao.get.side_effect = requests.RequestException("offline")
    assert cliente.baixar_arquivo("fid", tmp_path / "x.jpg") is False
    assert cliente.verificar_saude() is False

    arquivo = tmp_path / "cv.pdf"
    arquivo.write_bytes(b"%PDF")
    sessao.post.return_value = MagicMock(status_code=200)
    assert cliente.enviar_documento("999", arquivo, legenda="<b>CV</b>") is True

    sessao.post.side_effect = requests.RequestException("rede")
    assert cliente.enviar_mensagem("999", "oi") is False
    assert cliente.enviar_documento("999", arquivo) is False


def test_bootstrap_logging_e_relatorio_diario_cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import logging
    from logging.handlers import RotatingFileHandler

    log_path = tmp_path / "logs" / "bot.log"
    configurar_logging(arquivo_log=log_path)
    configurar_logging(arquivo_log=log_path)
    try:
        assert log_path.exists()
        root_logger = logging.getLogger()
        matches = [
            h
            for h in root_logger.handlers
            if isinstance(h, RotatingFileHandler) and Path(h.baseFilename).resolve() == log_path.resolve()
        ]
        assert len(matches) == 1
    finally:
        root_logger = logging.getLogger()
        for handler in list(root_logger.handlers):
            if isinstance(handler, RotatingFileHandler) and Path(handler.baseFilename).resolve() == log_path.resolve():
                root_logger.removeHandler(handler)
                handler.close()
    resetar_cliente_supabase()
    monkeypatch.setattr("agente_vagas.bootstrap.obter_cliente_supabase", MagicMock(return_value=MagicMock()))
    monkeypatch.setattr(
        "agente_vagas.casos_uso.relatorio_diario_cli.obter_cliente_supabase",
        MagicMock(return_value=MagicMock()),
    )
    monkeypatch.setattr(
        "agente_vagas.casos_uso.relatorio_diario_cli.carregar_configuracoes",
        lambda: ConfiguracoesTeste(
            supabase_url="https://x.supabase.co",
            supabase_key="k",
            telegram_bot_token="tok",
            telegram_chat_id="999",
        ),
    )
    monkeypatch.setattr("agente_vagas.casos_uso.relatorio_diario_cli.ClienteTelegram", MagicMock())
    monkeypatch.setattr(
        "agente_vagas.casos_uso.relatorio_diario_cli.SupabaseRepositorioVagas",
        MagicMock(return_value=InMemoryRepositorioVagas()),
    )
    monkeypatch.setattr(
        "agente_vagas.casos_uso.relatorio_diario_cli.SupabaseRepositorioCotaSerpApi",
        MagicMock(return_value=InMemoryRepositorioCotaSerpApi()),
    )

    cfg = ConfiguracoesTeste(
        supabase_url="https://x.supabase.co",
        supabase_key="k",
        gemini_api_key="gem",
        telegram_bot_token="tok",
        telegram_chat_id="999",
    )
    app = montar_aplicacao(cfg)
    assert app.bot_polling is not None
    executar_relatorio_diario()


def test_parser_entrada_e_ramos_erro_comandos(perfil_fixture: PerfilCandidato) -> None:
    assert eh_conteudo_vaga("texto", "https://gupy.io/job/1") is True
    assert extrair_titulo_e_empresa("[Link]\nDesenvolvedor Backend Python Junior\nRequisitos: API") == (
        "Desenvolvedor Backend Python Junior",
        "Empresa via Telegram",
    )
    assert extrair_chat_id({"chat": "invalido"}) == ""
    assert extrair_file_id_maior_foto([]) is None
    assert extrair_file_id_maior_foto([{"file_id": 123}]) is None
    assert parsear_limite_historico("abc") == 5
    assert parsear_limite_historico("99") == 10

    telegram_mock = MagicMock()
    telegram_mock.baixar_arquivo.return_value = False
    repo_erro = MagicMock()
    repo_erro.obter_metricas.side_effect = RuntimeError("db off")
    cota = GerenciadorCotaSerpApi([], InMemoryRepositorioCotaSerpApi())
    extrator_mock = MagicMock()
    extrator_mock.extrair_texto_url.return_value = ""
    provedor_erro = ProvedorIAFake(erro=RuntimeError("ia off"))
    adaptador = AdaptadorCurriculoService([provedor_erro], espera_base_segundos=0)
    controlador = ControladorComandosTelegram(
        chat_id_autorizado="999",
        telegram=telegram_mock,
        carregador_perfil=lambda: perfil_fixture,
        repositorio=repo_erro,
        gerenciador_cota=cota,
        extrator_url=extrator_mock,
        extrator_ocr=MagicMock(),
        processar_vaga=ProcessarVagaUseCase(
            adaptador=adaptador,
            repositorio=InMemoryRepositorioVagas(),
            extrator_url=extrator_mock,
            enviador_email=None,
            cliente_telegram=telegram_mock,
            chat_id_padrao="999",
        ),
        executar_varredura=MagicMock(executar=MagicMock(side_effect=RuntimeError("boom"))),
        enviar_historico=MagicMock(executar=MagicMock(side_effect=RuntimeError("hist"))),
        assistente_chat=AssistenteChatIA([provedor_erro], InMemoryRepositorioVagas(), cota),
    )

    controlador.processar_update({"message": {"chat": {"id": 999}, "text": "/status"}}, assincrono=False)
    controlador.processar_update({"message": {"chat": {"id": 999}, "text": "/relatorio"}}, assincrono=False)
    controlador.processar_update({"message": {"chat": {"id": 999}, "text": "/historico 2"}}, assincrono=False)
    controlador.processar_update({"message": {"chat": {"id": 999}, "text": "/buscar"}}, assincrono=False)
    controlador.processar_update(
        {"message": {"chat": {"id": 999}, "photo": [{"file_id": "f1"}]}}, assincrono=False
    )
    controlador.processar_update(
        {"message": {"chat": {"id": 999}, "text": f"/vaga https://x.com/v {'Requisitos Python ' * 6}"}},
        assincrono=False,
    )
    controlador.processar_update({"message": {"chat": {"id": 999}, "text": "oi"}}, assincrono=False)
    assert telegram_mock.enviar_mensagem.call_count >= 7


def test_polling_loop_recupera_erros(monkeypatch: pytest.MonkeyPatch) -> None:
    import requests

    class _PararLoop(BaseException):
        pass

    telegram_mock = MagicMock()
    polling = BotTelegramPolling(telegram_mock, MagicMock(), porta_trava=0)
    monkeypatch.setattr(polling, "_iniciar_heartbeat", lambda: None)
    monkeypatch.setattr("agente_vagas.telegram.polling.time.sleep", MagicMock(return_value=None))
    monkeypatch.setattr(
        polling,
        "executar_ciclo",
        MagicMock(
            side_effect=[
                requests.exceptions.Timeout("timeout"),
                requests.RequestException("rede"),
                RuntimeError("bug"),
                _PararLoop(),
            ]
        ),
    )
    with pytest.raises(_PararLoop):
        polling.iniciar()

"""Testes de casos de uso e seguranca/comandos do bot Telegram."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

from agente_vagas.casos_uso.enviar_historico import EnviarHistoricoUseCase
from agente_vagas.casos_uso.executar_varredura import ExecutarVarreduraUseCase
from agente_vagas.casos_uso.gerar_relatorio_semanal import GerarRelatorioSemanalUseCase
from agente_vagas.casos_uso.processar_vaga import ProcessarVagaUseCase
from agente_vagas.dominio.modelos import PerfilCandidato, StatusVaga, VagaColetada
from agente_vagas.ia.adaptador_curriculo import AdaptadorCurriculoService
from agente_vagas.ia.extrator_ocr import ExtratorImagemOCRService
from agente_vagas.scrapers.cota_serpapi import GerenciadorCotaSerpApi
from agente_vagas.telegram.chat_ia import AssistenteChatIA
from agente_vagas.telegram.comandos import ControladorComandosTelegram
from agente_vagas.telegram.parser_entrada import eh_conteudo_vaga
from tests.conftest import InMemoryRepositorioCotaSerpApi, InMemoryRepositorioVagas, ProvedorIAFake


def _json_analise(score: int) -> str:
    return json.dumps(
        {
            "match_score": score,
            "justificativa_match": "Teste de aderencia.",
            "empresa_identificada": "Startup Alpha",
            "resumo_adaptado": "Dev full-stack com React e TypeScript.",
            "habilidades_destacadas": ["React", "TypeScript"],
            "experiencias_selecionadas": [
                {"empresa": "Go Tech", "cargo": "Dev", "periodo": "2026", "detalhes": ["React 19"]}
            ],
            "cover_letter": "Ola equipe.",
        }
    )


def test_processar_vaga_limiar_79_vs_80_e_auto_apply(
    perfil_fixture: PerfilCandidato,
    vaga_fixture: VagaColetada,
) -> None:
    repo = InMemoryRepositorioVagas()
    email_mock = MagicMock()
    email_mock.esta_configurado = True
    email_mock.enviar_candidatura.return_value = True
    telegram_mock = MagicMock()
    telegram_mock.enviar_mensagem.return_value = True
    telegram_mock.enviar_documento.return_value = True
    extrator_mock = MagicMock()

    # Score 79 -> descartada
    uc_79 = ProcessarVagaUseCase(
        adaptador=AdaptadorCurriculoService([ProvedorIAFake(resposta_json=_json_analise(79))], espera_base_segundos=0),
        repositorio=repo,
        extrator_url=extrator_mock,
        enviador_email=email_mock,
        cliente_telegram=telegram_mock,
        chat_id_padrao="999",
    )
    res_79 = uc_79.processar(vaga_fixture, perfil_fixture)
    assert res_79.status == StatusVaga.DESCARTADA
    email_mock.enviar_candidatura.assert_not_called()

    # Score 80 -> qualificada + Auto-Apply com perfil real (vaga distinta)
    vaga_80 = vaga_fixture.model_copy(
        update={
            "titulo": "Desenvolvedor Backend Junior",
            "empresa": "Empresa Beta",
            "link": "https://exemplo.com/vagas/456",
        }
    )

    def _verificar_reserva_e_enviar(*_args: object, **_kwargs: object) -> bool:
        assert len(repo.vagas) == 2
        assert repo.vaga_ja_existe(vaga_80.link, vaga_80.titulo, vaga_80.empresa) is True
        return True

    email_mock.enviar_candidatura.side_effect = _verificar_reserva_e_enviar

    uc_80 = ProcessarVagaUseCase(
        adaptador=AdaptadorCurriculoService([ProvedorIAFake(resposta_json=_json_analise(80))], espera_base_segundos=0),
        repositorio=repo,
        extrator_url=extrator_mock,
        enviador_email=email_mock,
        cliente_telegram=telegram_mock,
        chat_id_padrao="999",
    )
    res_80 = uc_80.processar(vaga_80, perfil_fixture)
    assert res_80.status == StatusVaga.CANDIDATADO_AUTO
    assert res_80.auto_applied is True
    assert res_80.vaga_id is not None
    # Reserva a vaga ANTES do SMTP e atualiza para CANDIDATADO_AUTO apos sucesso sem duplicar
    assert len(repo.vagas) == 2
    assert repo.vagas[res_80.vaga_id].status == StatusVaga.CANDIDATADO_AUTO
    assert email_mock.enviar_candidatura.call_count == 1
    perfil_enviado = email_mock.enviar_candidatura.call_args.args[2]
    assert perfil_enviado.nome == "Felipe Teste"
    assert telegram_mock.enviar_documento.call_count == 3


def test_executar_varredura_trata_duplicata_e_encerrada(
    perfil_fixture: PerfilCandidato,
    vaga_fixture: VagaColetada,
) -> None:
    repo = InMemoryRepositorioVagas()
    vaga_encerrada = vaga_fixture.model_copy(update={"titulo": "Outra", "link": "https://exemplo.com/closed"})
    repo.registrar_vaga(vaga_fixture, None, StatusVaga.ALERTA_MANUAL)

    orquestrador_mock = MagicMock()
    orquestrador_mock.coletar_todas_fontes.return_value = [vaga_fixture, vaga_encerrada]
    extrator_mock = MagicMock()
    extrator_mock.vaga_ainda_ativa.return_value = False
    telegram_mock = MagicMock()

    uc_varredura = ExecutarVarreduraUseCase(
        orquestrador=orquestrador_mock,
        repositorio=repo,
        extrator_url=extrator_mock,
        processar_vaga=MagicMock(),
        cliente_telegram=telegram_mock,
        chat_id_padrao="999",
        delay_entre_vagas=0,
    )
    resumo = uc_varredura.executar(perfil_fixture, manual=True)
    assert resumo.vagas_duplicadas == 1
    assert resumo.vagas_encerradas == 1
    telegram_mock.enviar_mensagem.assert_called_once()


def test_relatorio_semanal_envia_telegram_sem_gmail() -> None:
    repo = InMemoryRepositorioVagas()
    email_mock = MagicMock()
    email_mock.esta_configurado = False
    telegram_mock = MagicMock()

    uc = GerarRelatorioSemanalUseCase(
        repositorio=repo,
        enviador_email=email_mock,
        cliente_telegram=telegram_mock,
        chat_id_padrao="999",
    )
    uc.executar()
    email_mock.enviar_relatorio_html.assert_not_called()
    telegram_mock.enviar_mensagem.assert_called_once()


def test_telegram_bloqueia_foto_de_chat_nao_autorizado(perfil_fixture: PerfilCandidato) -> None:
    telegram_mock = MagicMock()
    ocr_mock = MagicMock(spec=ExtratorImagemOCRService)
    controlador = _criar_controlador(perfil_fixture, telegram_mock, ocr_mock)

    update_invasor: dict[str, object] = {
        "message": {
            "chat": {"id": 666},
            "photo": [{"file_id": "abc"}],
        }
    }
    controlador.processar_update(update_invasor, assincrono=False)
    telegram_mock.baixar_arquivo.assert_not_called()
    ocr_mock.extrair_texto.assert_not_called()
    telegram_mock.enviar_mensagem.assert_not_called()


def test_telegram_comandos_status_relatorio_e_chat(perfil_fixture: PerfilCandidato) -> None:
    telegram_mock = MagicMock()
    ocr_mock = MagicMock(spec=ExtratorImagemOCRService)
    controlador = _criar_controlador(perfil_fixture, telegram_mock, ocr_mock)

    for cmd in ("/ajuda", "/status", "/relatorio", "Ola, como estao minhas vagas?"):
        controlador.processar_update({"message": {"chat": {"id": 999}, "text": cmd}}, assincrono=False)

    assert telegram_mock.enviar_mensagem.call_count >= 4
    assert eh_conteudo_vaga("Vaga Python requisitos experiencia remoto", "") is True


def test_processar_vaga_manual_nao_reenvia_smtp_se_ja_candidatada(
    perfil_fixture: PerfilCandidato,
    vaga_fixture: VagaColetada,
) -> None:
    repo = InMemoryRepositorioVagas()
    repo.registrar_vaga(vaga_fixture, None, StatusVaga.CANDIDATADO_AUTO)
    email_mock = MagicMock()
    email_mock.esta_configurado = True
    telegram_mock = MagicMock()
    telegram_mock.enviar_mensagem.return_value = True
    telegram_mock.enviar_documento.return_value = True

    uc = ProcessarVagaUseCase(
        adaptador=AdaptadorCurriculoService([ProvedorIAFake(resposta_json=_json_analise(90))], espera_base_segundos=0),
        repositorio=repo,
        extrator_url=MagicMock(),
        enviador_email=email_mock,
        cliente_telegram=telegram_mock,
        chat_id_padrao="999",
    )
    res = uc.processar(vaga_fixture, perfil_fixture, forcar_geracao=True)
    assert res.status == StatusVaga.CANDIDATADO_AUTO
    assert res.auto_applied is False
    email_mock.enviar_candidatura.assert_not_called()
    assert telegram_mock.enviar_documento.call_count == 3


def _criar_controlador(
    perfil: PerfilCandidato,
    telegram_mock: MagicMock,
    ocr_mock: ExtratorImagemOCRService,
) -> ControladorComandosTelegram:
    repo = InMemoryRepositorioVagas()
    cota = GerenciadorCotaSerpApi([], InMemoryRepositorioCotaSerpApi())
    provedor = ProvedorIAFake(resposta_json=_json_analise(90))
    adaptador = AdaptadorCurriculoService([provedor], espera_base_segundos=0)
    extrator_url = MagicMock()
    processar_vaga = ProcessarVagaUseCase(
        adaptador=adaptador,
        repositorio=repo,
        extrator_url=extrator_url,
        enviador_email=None,
        cliente_telegram=telegram_mock,
        chat_id_padrao="999",
    )
    varredura = ExecutarVarreduraUseCase(
        orquestrador=MagicMock(),
        repositorio=repo,
        extrator_url=extrator_url,
        processar_vaga=processar_vaga,
        cliente_telegram=telegram_mock,
        chat_id_padrao="999",
        delay_entre_vagas=0,
    )
    historico = EnviarHistoricoUseCase(repositorio=repo, adaptador=adaptador, telegram=telegram_mock)
    return ControladorComandosTelegram(
        chat_id_autorizado="999",
        telegram=telegram_mock,
        carregador_perfil=lambda: perfil,
        repositorio=repo,
        gerenciador_cota=cota,
        extrator_url=extrator_url,
        extrator_ocr=ocr_mock,
        processar_vaga=processar_vaga,
        executar_varredura=varredura,
        enviar_historico=historico,
        assistente_chat=AssistenteChatIA([provedor], repo, cota),
    )

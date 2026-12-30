"""Caso de uso unico para processar uma vaga (varredura automatica ou Telegram)."""

from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path

from agente_vagas.core.constantes import SCORE_MINIMO_QUALIFICACAO
from agente_vagas.core.seguranca import extrair_primeiro_email, sanitizar_nome_arquivo
from agente_vagas.documentos.gerador_carta import gerar_carta_apresentacao
from agente_vagas.documentos.gerador_dossie import gerar_dossie_markdown
from agente_vagas.documentos.gerador_pdf import gerar_pdf_curriculo
from agente_vagas.dominio.modelos import AnaliseIA, PerfilCandidato, StatusVaga, VagaColetada
from agente_vagas.ia.adaptador_curriculo import AdaptadorCurriculoService
from agente_vagas.notificacoes.email_sender import EnviadorEmailService
from agente_vagas.notificacoes.formatadores import formatar_notificacao_vaga, montar_botao_link_vaga
from agente_vagas.notificacoes.telegram_client import ClienteTelegram
from agente_vagas.repositorios.contratos import RepositorioVagas
from agente_vagas.scrapers.extrator_url import ExtratorUrlService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResultadoProcessamentoVaga:
    """Desfecho estruturado do processamento de uma vaga."""

    status: StatusVaga
    match_score: int
    vaga_id: str | None = None
    auto_applied: bool = False


class ProcessarVagaUseCase:
    """Executa adaptacao, geracao de documentos em diretorio temporario, Auto-Apply e persistencia."""

    def __init__(
        self,
        *,
        adaptador: AdaptadorCurriculoService,
        repositorio: RepositorioVagas,
        extrator_url: ExtratorUrlService,
        enviador_email: EnviadorEmailService | None,
        cliente_telegram: ClienteTelegram | None,
        chat_id_padrao: str | None,
    ) -> None:
        self._adaptador = adaptador
        self._repositorio = repositorio
        self._extrator_url = extrator_url
        self._enviador_email = enviador_email
        self._cliente_telegram = cliente_telegram
        self._chat_id_padrao = chat_id_padrao

    def processar(
        self,
        vaga: VagaColetada,
        perfil: PerfilCandidato,
        *,
        forcar_geracao: bool = False,
        chat_id_destino: str | None = None,
    ) -> ResultadoProcessamentoVaga:
        """Analisa a vaga e gera/entrega documentos se atingir o limiar ou for forcada."""
        descricao = vaga.descricao.strip() or vaga.titulo
        analise = self._adaptador.adaptar(descricao, perfil)

        vaga_ajustada = self._enriquecer_vaga(vaga, analise)
        if not forcar_geracao and analise.match_score < SCORE_MINIMO_QUALIFICACAO:
            vaga_id = self._repositorio.registrar_vaga(vaga_ajustada, analise, StatusVaga.DESCARTADA)
            return ResultadoProcessamentoVaga(
                status=StatusVaga.DESCARTADA,
                match_score=analise.match_score,
                vaga_id=vaga_id,
            )

        return self._processar_qualificada(
            vaga_ajustada,
            analise,
            perfil,
            forcar_geracao=forcar_geracao,
            chat_id_destino=chat_id_destino or self._chat_id_padrao,
        )

    def _enriquecer_vaga(self, vaga: VagaColetada, analise: AnaliseIA) -> VagaColetada:
        empresa = vaga.empresa
        if empresa in {"", "Empresa nao informada", "Empresa via Telegram"}:
            empresa_ia = analise.empresa_identificada.strip()
            if empresa_ia and empresa_ia.lower() not in {"vazia", "nao informada", "não informada"}:
                empresa = empresa_ia
        return vaga.model_copy(update={"empresa": empresa})

    def _descobrir_email_recrutador(self, vaga: VagaColetada) -> str | None:
        if vaga.email_candidatura:
            return vaga.email_candidatura
        email = extrair_primeiro_email(vaga.descricao)
        if not email and vaga.link:
            email = self._extrator_url.extrair_email_profundo(vaga.link)
        return email

    def _nome_arquivo_pdf(self, vaga: VagaColetada, analise: AnaliseIA, perfil: PerfilCandidato) -> str:
        candidato = sanitizar_nome_arquivo(perfil.nome, limite=30, padrao="CANDIDATO").upper()
        sufixo_bruto = vaga.empresa
        if vaga.empresa == "Empresa via Telegram" and analise.tecnologia_principal.strip():
            sufixo_bruto = analise.tecnologia_principal
        sufixo = sanitizar_nome_arquivo(sufixo_bruto, limite=30, padrao="TECH").upper()
        return f"CV_{candidato}_{sufixo}.pdf"

    def _processar_qualificada(
        self,
        vaga: VagaColetada,
        analise: AnaliseIA,
        perfil: PerfilCandidato,
        *,
        forcar_geracao: bool,
        chat_id_destino: str | None,
    ) -> ResultadoProcessamentoVaga:
        email_recrutador = self._descobrir_email_recrutador(vaga)
        vaga_com_email = vaga.model_copy(update={"email_candidatura": email_recrutador}) if email_recrutador else vaga
        nome_pdf = self._nome_arquivo_pdf(vaga_com_email, analise, perfil)

        with tempfile.TemporaryDirectory() as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            caminho_pdf = gerar_pdf_curriculo(perfil, analise, tmp_dir / nome_pdf)
            caminho_dossie = gerar_dossie_markdown(vaga_com_email, analise, tmp_dir)
            caminho_carta = gerar_carta_apresentacao(vaga_com_email, analise, perfil, tmp_dir)

            # Reserva a vaga no banco ANTES do SMTP para impedir Auto-Apply duplicado em falha de persistencia
            ja_candidatada = self._repositorio.vaga_ja_candidatada(
                vaga_com_email.link,
                vaga_com_email.titulo,
                vaga_com_email.empresa,
            )
            status_inicial = StatusVaga.SOLICITADA_TELEGRAM if forcar_geracao else StatusVaga.ALERTA_MANUAL
            vaga_id = self._repositorio.registrar_vaga(
                vaga_com_email,
                analise,
                status_inicial,
                nome_arquivo_pdf=nome_pdf,
            )

            auto_applied = False
            status = StatusVaga.CANDIDATADO_AUTO if ja_candidatada else status_inicial
            if ja_candidatada:
                logger.warning(
                    "Auto-Apply ignorado para vaga %s: candidatura automatica ja registrada anteriormente.",
                    vaga_id,
                )
            elif email_recrutador and self._enviador_email and self._enviador_email.esta_configurado:
                auto_applied = self._enviador_email.enviar_candidatura(
                    vaga_com_email,
                    analise,
                    perfil,
                    caminho_pdf,
                )
                if auto_applied:
                    status = StatusVaga.CANDIDATADO_AUTO
                    try:
                        vaga_id = self._repositorio.registrar_vaga(
                            vaga_com_email,
                            analise,
                            status,
                            nome_arquivo_pdf=nome_pdf,
                        )
                    except (RuntimeError, ValueError, OSError):
                        logger.exception(
                            "ALERTA CRITICO: SMTP enviado para vaga %s, mas falha ao atualizar status no banco.",
                            vaga_id,
                        )

            self._notificar_telegram(
                chat_id_destino,
                vaga_com_email,
                analise,
                (caminho_pdf, caminho_dossie, caminho_carta),
                modo_auto=auto_applied,
            )

        return ResultadoProcessamentoVaga(
            status=status,
            match_score=analise.match_score,
            vaga_id=vaga_id,
            auto_applied=auto_applied,
        )

    def _notificar_telegram(
        self,
        chat_id: str | None,
        vaga: VagaColetada,
        analise: AnaliseIA,
        anexos: tuple[Path, Path, Path],
        *,
        modo_auto: bool,
    ) -> None:
        if not self._cliente_telegram or not chat_id:
            return
        mensagem = formatar_notificacao_vaga(vaga, analise, modo_auto=modo_auto)
        botao = montar_botao_link_vaga(vaga.link)
        enviado = self._cliente_telegram.enviar_mensagem(
            chat_id,
            mensagem,
            reply_markup=botao,
            desativar_preview=False,
        )
        if not enviado:
            return
        for caminho in anexos:
            self._cliente_telegram.enviar_documento(chat_id, caminho)

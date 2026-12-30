"""Caso de uso para listar historico paginado de vagas qualificadas com PDFs."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from agente_vagas.core.datas import FUSO_BRASILIA
from agente_vagas.core.seguranca import escapar_html, escapar_url_html, sanitizar_nome_arquivo
from agente_vagas.documentos.gerador_pdf import gerar_pdf_curriculo
from agente_vagas.dominio.modelos import PerfilCandidato
from agente_vagas.ia.adaptador_curriculo import AdaptadorCurriculoService
from agente_vagas.ia.provedores import ErroProvedorIA
from agente_vagas.notificacoes.telegram_client import ClienteTelegram
from agente_vagas.repositorios.contratos import RepositorioVagas

logger = logging.getLogger(__name__)


class EnviarHistoricoUseCase:
    """Envia ultimas vagas qualificadas com PDFs gerados em diretorio temporario."""

    def __init__(
        self,
        *,
        repositorio: RepositorioVagas,
        adaptador: AdaptadorCurriculoService,
        telegram: ClienteTelegram,
    ) -> None:
        self._repositorio = repositorio
        self._adaptador = adaptador
        self._telegram = telegram

    def executar(self, chat_id: str, perfil: PerfilCandidato, limite: int) -> int:
        """Retorna quantidade de vagas enviadas no historico."""
        try:
            vagas = self._repositorio.listar_vagas_qualificadas(limite=limite, offset=0)
            if not vagas:
                self._telegram.enviar_mensagem(chat_id, "ℹ️ Nenhuma vaga qualificada registrada ainda.")
                return 0

            self._telegram.enviar_mensagem(
                chat_id,
                f"📋 <b>[HISTORICO]</b> Exibindo as ultimas <b>{len(vagas)}</b> vaga(s) qualificada(s)...",
            )
            candidato_limpo = sanitizar_nome_arquivo(perfil.nome, limite=30, padrao="CANDIDATO")
            with tempfile.TemporaryDirectory() as tmp_dir:
                for idx, vaga in enumerate(vagas, start=1):
                    analise = self._repositorio.obter_analise_curriculo(vaga.id)
                    if analise is None:
                        analise = self._adaptador.adaptar(vaga.descricao or vaga.titulo, perfil)
                    empresa_limpa = sanitizar_nome_arquivo(vaga.empresa, limite=30, padrao="Empresa")
                    caminho_pdf = gerar_pdf_curriculo(
                        perfil,
                        analise,
                        Path(tmp_dir) / f"CV_{candidato_limpo}_{empresa_limpa}.pdf",
                    )
                    url_segura = escapar_url_html(vaga.link)
                    link_html = (
                        f'<a href="{url_segura}">🔗 Abrir Anuncio da Vaga</a>' if url_segura else "<i>Sem link</i>"
                    )
                    data_str = (
                        vaga.criado_em.astimezone(FUSO_BRASILIA).date().isoformat() if vaga.criado_em else "N/A"
                    )
                    legenda = (
                        f"<b>{idx}. {escapar_html(vaga.titulo)}</b>\n"
                        f"🏢 <b>Empresa:</b> {escapar_html(vaga.empresa)}\n"
                        f"🎯 <b>Match:</b> {vaga.match_score}%\n"
                        f"📅 <b>Data:</b> {data_str}\n"
                        f"{link_html}"
                    )
                    self._telegram.enviar_documento(chat_id, caminho_pdf, legenda=legenda)
        except (ErroProvedorIA, RuntimeError, ValueError, OSError):
            logger.exception("Erro ao enviar historico de vagas.")
            self._telegram.enviar_mensagem(chat_id, "❌ Erro interno ao carregar historico.")
            return 0
        return len(vagas)

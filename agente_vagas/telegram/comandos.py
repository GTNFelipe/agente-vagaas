"""Roteador de comandos e mensagens do bot Telegram com seguranca fail-closed."""

from __future__ import annotations

import logging
import re
import tempfile
import threading
from collections.abc import Callable, Mapping
from pathlib import Path

from agente_vagas.casos_uso.enviar_historico import EnviarHistoricoUseCase
from agente_vagas.casos_uso.executar_varredura import ExecutarVarreduraUseCase
from agente_vagas.casos_uso.processar_vaga import ProcessarVagaUseCase
from agente_vagas.core.constantes import PERIODICIDADE_VARREDURA_DESCRICAO, SCORE_MINIMO_QUALIFICACAO
from agente_vagas.core.datas import inicio_dia_brasilia_em_utc
from agente_vagas.core.seguranca import escapar_html
from agente_vagas.dominio.modelos import PerfilCandidato, VagaColetada
from agente_vagas.ia.extrator_ocr import ExtratorImagemOCRService
from agente_vagas.ia.provedores import ErroProvedorIA
from agente_vagas.notificacoes.formatadores import formatar_bloco_cota_serpapi, formatar_relatorio_diario
from agente_vagas.notificacoes.telegram_client import ClienteTelegram
from agente_vagas.repositorios.contratos import RepositorioVagas
from agente_vagas.scrapers.cota_serpapi import GerenciadorCotaSerpApi
from agente_vagas.scrapers.extrator_url import ExtratorUrlService
from agente_vagas.telegram.chat_ia import AssistenteChatIA
from agente_vagas.telegram.parser_entrada import (
    eh_conteudo_vaga,
    extrair_chat_id,
    extrair_file_id_maior_foto,
    extrair_titulo_e_empresa,
    parsear_limite_historico,
)

logger = logging.getLogger(__name__)

MENU_AJUDA = (
    "🤖 <b>[MENU DO AGENTE DE VAGAS]</b>\n\n"
    "Comandos disponiveis:\n"
    "📊 /status - Estatisticas gerais e cota SerpAPI ao vivo.\n"
    "📅 /relatorio - Resumo de desempenho do dia (Daily Digest).\n"
    "📋 /historico [N] - Ultimas N vagas qualificadas com PDF (padrao 5, max 10).\n"
    "⚡ /buscar - Dispara uma varredura de vagas na web agora.\n"
    "💼 /vaga &lt;link ou texto&gt; - Analisa uma vaga e gera CV, Dossie e Carta.\n"
    "❓ /ajuda - Exibe este menu.\n\n"
    "💡 Voce tambem pode enviar links, textos ou prints de vagas diretamente no chat!"
)


class ControladorComandosTelegram:
    """Processa updates com autorizacao fail-closed antes de foto, OCR, comandos ou texto."""

    def __init__(
        self,
        *,
        chat_id_autorizado: str,
        telegram: ClienteTelegram,
        carregador_perfil: Callable[[], PerfilCandidato],
        repositorio: RepositorioVagas,
        gerenciador_cota: GerenciadorCotaSerpApi,
        extrator_url: ExtratorUrlService,
        extrator_ocr: ExtratorImagemOCRService,
        processar_vaga: ProcessarVagaUseCase,
        executar_varredura: ExecutarVarreduraUseCase,
        enviar_historico: EnviarHistoricoUseCase,
        assistente_chat: AssistenteChatIA,
    ) -> None:
        self._chat_id_autorizado = chat_id_autorizado.strip()
        self._telegram = telegram
        self._carregador_perfil = carregador_perfil
        self._repositorio = repositorio
        self._gerenciador_cota = gerenciador_cota
        self._extrator_url = extrator_url
        self._extrator_ocr = extrator_ocr
        self._processar_vaga = processar_vaga
        self._executar_varredura = executar_varredura
        self._enviar_historico = enviar_historico
        self._assistente_chat = assistente_chat
        self._lock_busca = threading.Lock()
        self._busca_em_andamento = False

    def _esta_autorizado(self, chat_id: str) -> bool:
        if not self._chat_id_autorizado:
            logger.error("[BOT SECURITY] TELEGRAM_CHAT_ID nao configurado. Requisicao negada (fail-closed).")
            return False
        if chat_id != self._chat_id_autorizado:
            logger.warning("[BOT SECURITY] Mensagem bloqueada de chat nao autorizado: %s.", chat_id)
            return False
        return True

    def processar_update(self, update: Mapping[str, object], *, assincrono: bool = True) -> None:
        """Valida autorizacao ANTES de qualquer acao (incluindo fotos/OCR)."""
        mensagem = update.get("message")
        if not isinstance(mensagem, dict):
            return
        chat_id = extrair_chat_id(mensagem)
        if not self._esta_autorizado(chat_id):
            return

        file_id_foto = extrair_file_id_maior_foto(mensagem.get("photo"))
        legenda = str(mensagem.get("caption") or "").strip()
        if file_id_foto:
            self._despachar(self._processar_foto, (chat_id, file_id_foto, legenda), assincrono)
            return

        texto = str(mensagem.get("text") or "").strip()
        if not texto:
            return
        if texto.startswith("/"):
            self._processar_comando(chat_id, texto, assincrono=assincrono)
            return
        self._despachar(self._tratar_entrada, (chat_id, texto, False), assincrono)

    def _despachar(self, alvo: Callable[..., None], args: tuple[object, ...], assincrono: bool) -> None:
        if assincrono:
            threading.Thread(target=alvo, args=args, daemon=True).start()
        else:
            alvo(*args)

    def _processar_comando(self, chat_id: str, texto: str, *, assincrono: bool) -> None:
        partes = texto.split(maxsplit=1)
        cmd = partes[0].lower().split("@")[0]
        arg = partes[1].strip() if len(partes) > 1 else ""

        if cmd in {"/start", "/ajuda", "/help"}:
            self._telegram.enviar_mensagem(chat_id, MENU_AJUDA)
        elif cmd == "/status":
            self._despachar(self._enviar_status, (chat_id,), assincrono)
        elif cmd == "/relatorio":
            self._despachar(self._enviar_relatorio, (chat_id,), assincrono)
        elif cmd in {"/historico", "/vagas"}:
            limite = parsear_limite_historico(arg)
            self._despachar(self._worker_historico, (chat_id, limite), assincrono)
        elif cmd == "/buscar":
            self._iniciar_busca(chat_id, assincrono=assincrono)
        elif cmd in {"/vaga", "/analisar"}:
            if not arg:
                self._telegram.enviar_mensagem(chat_id, "⚠️ Envie o link ou texto apos <code>/vaga</code>.")
                return
            self._despachar(self._tratar_entrada, (chat_id, arg, True), assincrono)
        else:
            self._telegram.enviar_mensagem(chat_id, "⚠️ Comando nao reconhecido. Use /ajuda.")

    def _enviar_status(self, chat_id: str) -> None:
        try:
            metricas = self._repositorio.obter_metricas(desde_utc=None)
            cota = self._gerenciador_cota.consultar_cota()
            msg = (
                "📊 <b>[STATUS DO AGENTE DE VAGAS]</b>\n\n"
                f"🔍 <b>Vagas Analisadas:</b> {metricas.total_analisadas}\n"
                f"🎯 <b>Vagas Qualificadas (Match &gt;= {SCORE_MINIMO_QUALIFICACAO}%):</b> "
                f"{metricas.total_qualificadas}\n"
                f"🤖 <b>Auto-Applies Efetuados:</b> {metricas.total_auto_applies}\n\n"
                "💳 <b>[COTA SERPAPI AO VIVO]</b>\n"
                f"{formatar_bloco_cota_serpapi(cota)}\n\n"
                f"🟢 <i>Periodicidade: {escapar_html(PERIODICIDADE_VARREDURA_DESCRICAO)}.</i>"
            )
            self._telegram.enviar_mensagem(chat_id, msg)
        except (RuntimeError, ValueError, OSError):
            logger.exception("Erro ao gerar /status no Telegram.")
            self._telegram.enviar_mensagem(chat_id, "❌ Erro interno ao consultar status.")

    def _enviar_relatorio(self, chat_id: str) -> None:
        try:
            metricas = self._repositorio.obter_metricas(desde_utc=inicio_dia_brasilia_em_utc())
            cota = self._gerenciador_cota.consultar_cota()
            self._telegram.enviar_mensagem(chat_id, formatar_relatorio_diario(metricas, cota, automatico=False))
        except (RuntimeError, ValueError, OSError):
            logger.exception("Erro ao gerar /relatorio no Telegram.")
            self._telegram.enviar_mensagem(chat_id, "❌ Erro interno ao gerar relatorio.")

    def _worker_historico(self, chat_id: str, limite: int) -> None:
        try:
            perfil = self._carregador_perfil()
            self._enviar_historico.executar(chat_id, perfil, limite)
        except (RuntimeError, ValueError, OSError):
            logger.exception("Erro ao carregar perfil para /historico.")
            self._telegram.enviar_mensagem(chat_id, "❌ Erro interno ao carregar historico.")

    def _iniciar_busca(self, chat_id: str, *, assincrono: bool) -> None:
        with self._lock_busca:
            if self._busca_em_andamento:
                self._telegram.enviar_mensagem(chat_id, "⏳ Ja existe uma busca em andamento. Aguarde a conclusao.")
                return
            self._busca_em_andamento = True
        self._telegram.enviar_mensagem(chat_id, "⚡ <b>[BUSCA INICIADA]</b> Varrendo a web agora...")
        self._despachar(self._worker_busca, (chat_id,), assincrono)

    def _worker_busca(self, chat_id: str) -> None:
        try:
            perfil = self._carregador_perfil()
            self._executar_varredura.executar(perfil, manual=True, chat_id_destino=chat_id)
        except (ErroProvedorIA, RuntimeError, ValueError, OSError):
            logger.exception("Falha ao executar busca manual solicitada via Telegram.")
            self._telegram.enviar_mensagem(chat_id, "❌ Erro interno ao executar a varredura. Verifique os logs.")
        finally:
            with self._lock_busca:
                self._busca_em_andamento = False

    def _processar_foto(self, chat_id: str, file_id: str, legenda: str) -> None:
        self._telegram.enviar_mensagem(chat_id, "📸 <b>[IMAGEM RECEBIDA]</b> Extraindo texto via IA (OCR)...")
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                caminho_img = Path(tmp_dir) / "imagem_vaga.jpg"
                if not self._telegram.baixar_arquivo(file_id, caminho_img):
                    self._telegram.enviar_mensagem(chat_id, "⚠️ Nao foi possivel baixar a imagem enviada.")
                    return
                texto_extraido = self._extrator_ocr.extrair_texto(caminho_img)
        except (ErroProvedorIA, OSError):
            logger.exception("Erro ao processar imagem OCR.")
            self._telegram.enviar_mensagem(chat_id, "⚠️ Erro ao executar OCR na imagem. Tente colar o texto.")
            return

        if not texto_extraido:
            self._telegram.enviar_mensagem(chat_id, "⚠️ Nao consegui extrair texto legivel dessa imagem.")
            return
        self._telegram.enviar_mensagem(chat_id, "✅ Texto extraido com sucesso! Analisando a vaga...")
        conteudo = f"{legenda}\n\n[TEXTO DA IMAGEM]:\n{texto_extraido}".strip() if legenda else texto_extraido
        self._tratar_entrada(chat_id, conteudo, True)

    def _tratar_entrada(self, chat_id: str, texto: str, forcar_vaga: bool) -> None:
        urls = re.findall(r"(https?://[^\s]+)", texto)
        if urls:
            url_alvo = urls[0].rstrip(".,;)>]")
            extra = texto.replace(url_alvo, "").strip()
            self._telegram.enviar_mensagem(chat_id, "🔗 <b>[LINK DETECTADO]</b> Acessando link...")
            raspado = self._extrator_url.extrair_texto_url(url_alvo)
            if not raspado:
                if forcar_vaga and len(extra) >= 80:
                    self._processar_vaga_direta(chat_id, extra, url_origem=url_alvo)
                    return
                self._telegram.enviar_mensagem(
                    chat_id,
                    "⚠️ Nao foi possivel ler o link diretamente. Cole o texto da vaga ou envie um print.",
                )
                if not forcar_vaga:
                    self._responder_chat(chat_id, texto)
                return
            if forcar_vaga or eh_conteudo_vaga(raspado, url=url_alvo):
                final = f"{extra}\n\n[CONTEUDO DO LINK]:\n{raspado}".strip() if extra else raspado
                self._processar_vaga_direta(chat_id, final, url_origem=url_alvo)
            else:
                self._responder_chat(chat_id, f"{texto}\n\n[CONTEUDO DA PAGINA]:\n{raspado[:2500]}")
            return

        if forcar_vaga or (len(texto) >= 80 and eh_conteudo_vaga(texto)):
            self._processar_vaga_direta(chat_id, texto, url_origem="")
        else:
            self._responder_chat(chat_id, texto)

    def _processar_vaga_direta(self, chat_id: str, texto_vaga: str, url_origem: str) -> None:
        self._telegram.enviar_mensagem(chat_id, "⏳ Analisando vaga e gerando CV, Dossie e Carta...")
        titulo, empresa = extrair_titulo_e_empresa(texto_vaga)
        vaga = VagaColetada(titulo=titulo, empresa=empresa, link=url_origem, descricao=texto_vaga, fonte="Telegram")
        try:
            perfil = self._carregador_perfil()
            self._processar_vaga.processar(vaga, perfil, forcar_geracao=True, chat_id_destino=chat_id)
        except (ErroProvedorIA, RuntimeError, ValueError, OSError):
            logger.exception("Falha ao processar vaga enviada pelo Telegram.")
            self._telegram.enviar_mensagem(chat_id, "❌ Erro interno ao analisar a vaga. Verifique os logs.")

    def _responder_chat(self, chat_id: str, texto: str) -> None:
        self._telegram.enviar_mensagem(chat_id, "🤔 <i>Pensando...</i>")
        try:
            perfil = self._carregador_perfil()
            resposta = self._assistente_chat.responder(texto, perfil)
            self._telegram.enviar_mensagem(chat_id, resposta)
        except (ErroProvedorIA, RuntimeError, ValueError, OSError):
            logger.exception("Falha ao responder chat IA no Telegram.")
            self._telegram.enviar_mensagem(chat_id, "❌ Ops! Falha ao gerar resposta. Tente novamente.")

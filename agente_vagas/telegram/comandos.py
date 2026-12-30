"""Roteador de comandos e mensagens do bot Telegram com seguranca fail-closed."""

from __future__ import annotations

import logging
import re
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from agente_vagas.casos_uso.executar_varredura import ExecutarVarreduraUseCase
from agente_vagas.casos_uso.processar_vaga import ProcessarVagaUseCase
from agente_vagas.core.constantes import (
    MAX_ITENS_HISTORICO_POR_CONSULTA,
    PERIODICIDADE_VARREDURA_DESCRICAO,
    SCORE_MINIMO_QUALIFICACAO,
    TAMANHO_PAGINA_HISTORICO_PADRAO,
)
from agente_vagas.core.datas import inicio_dia_brasilia_em_utc
from agente_vagas.core.seguranca import escapar_html, escapar_url_html, sanitizar_nome_arquivo
from agente_vagas.documentos.gerador_pdf import gerar_pdf_curriculo
from agente_vagas.dominio.modelos import PerfilCandidato, VagaColetada
from agente_vagas.ia.adaptador_curriculo import AdaptadorCurriculoService
from agente_vagas.ia.extrator_ocr import ExtratorImagemOCRService
from agente_vagas.ia.provedores import ErroProvedorIA
from agente_vagas.notificacoes.formatadores import formatar_bloco_cota_serpapi, formatar_relatorio_diario
from agente_vagas.notificacoes.telegram_client import ClienteTelegram
from agente_vagas.repositorios.contratos import RepositorioVagas
from agente_vagas.scrapers.cota_serpapi import GerenciadorCotaSerpApi
from agente_vagas.scrapers.extrator_url import ExtratorUrlService
from agente_vagas.telegram.chat_ia import AssistenteChatIA

logger = logging.getLogger(__name__)

DOMINIOS_VAGAS: tuple[str, ...] = (
    "linkedin.com", "lnkd.in", "gupy.io", "greenhouse.io", "lever.co",
    "vagas.com", "indeed.com", "catho.com", "infojobs.com", "glassdoor.com",
    "trampos.co", "programathor.com", "workana.com", "remotar.com",
    "remotamente.com.br", "kenoby.com",
)

PALAVRAS_CHAVE_VAGA: tuple[str, ...] = (
    "vaga", "requisitos", "experiência", "experiencia", "habilidades", "salário",
    "salario", "benefícios", "beneficios", "contratação", "contratacao",
    "requirements", "experience", "sênior", "senior", "pleno", "junior", "júnior",
    "clt", "pj", "responsabilidades", "qualificações", "qualificacoes", "atividades",
    "candidatar", "job", "developer", "desenvolvedor", "desenvolvedora", "engenheiro",
    "engenheira", "analista", "full stack", "fullstack", "backend", "frontend",
    "estamos buscando", "oportunidade",
)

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


def eh_conteudo_vaga(texto: str, url: str = "") -> bool:
    """Identifica se o link ou texto recebido parece ser uma vaga de emprego."""
    if url and any(dom in url.lower() for dom in DOMINIOS_VAGAS):
        return True
    texto_lower = texto.lower()
    return sum(1 for kw in PALAVRAS_CHAVE_VAGA if kw in texto_lower) >= 2


def _extrair_titulo_e_empresa(texto_vaga: str) -> tuple[str, str]:
    titulo = "Vaga Solicitada via Telegram"
    empresa = "Empresa via Telegram"
    linhas = [linha.strip() for linha in texto_vaga.split("\n") if linha.strip()]
    for linha in linhas[:15]:
        lower = linha.lower()
        if lower.startswith(("vaga:", "cargo:", "título:", "titulo:")):
            titulo = linha.split(":", 1)[1].strip() or titulo
        elif lower.startswith("empresa:"):
            empresa = linha.split(":", 1)[1].strip() or empresa
    if titulo == "Vaga Solicitada via Telegram":
        for linha in linhas[:8]:
            if linha.startswith(("[", "🔗")):
                continue
            if 5 <= len(linha) <= 75 and not linha.lower().startswith(("descriç", "agree", "sign in", "skip to")):
                titulo = linha
                break
    return titulo, empresa


def _extrair_chat_id(mensagem: dict[str, object]) -> str:
    chat = mensagem.get("chat")
    if not isinstance(chat, dict):
        return ""
    chat_id = chat.get("id")
    return str(chat_id).strip() if chat_id is not None else ""


def _extrair_file_id_maior_foto(foto_obj: object) -> str | None:
    if not isinstance(foto_obj, list) or not foto_obj:
        return None
    ultima = foto_obj[-1]
    if not isinstance(ultima, dict):
        return None
    file_id = ultima.get("file_id")
    return str(file_id) if isinstance(file_id, str) and file_id else None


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
        adaptador: AdaptadorCurriculoService,
        processar_vaga: ProcessarVagaUseCase,
        executar_varredura: ExecutarVarreduraUseCase,
        assistente_chat: AssistenteChatIA,
    ) -> None:
        self._chat_id_autorizado = chat_id_autorizado.strip()
        self._telegram = telegram
        self._carregador_perfil = carregador_perfil
        self._repositorio = repositorio
        self._gerenciador_cota = gerenciador_cota
        self._extrator_url = extrator_url
        self._extrator_ocr = extrator_ocr
        self._adaptador = adaptador
        self._processar_vaga = processar_vaga
        self._executar_varredura = executar_varredura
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

    def processar_update(self, update: dict[str, object], *, assincrono: bool = True) -> None:
        """Valida autorizacao ANTES de qualquer acao (incluindo fotos/OCR)."""
        mensagem = update.get("message")
        if not isinstance(mensagem, dict):
            return
        chat_id = _extrair_chat_id(mensagem)
        if not self._esta_autorizado(chat_id):
            return

        file_id_foto = _extrair_file_id_maior_foto(mensagem.get("photo"))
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
            self._enviar_status(chat_id)
        elif cmd == "/relatorio":
            metricas = self._repositorio.obter_metricas(desde_utc=inicio_dia_brasilia_em_utc())
            cota = self._gerenciador_cota.consultar_cota()
            self._telegram.enviar_mensagem(chat_id, formatar_relatorio_diario(metricas, cota, automatico=False))
        elif cmd in {"/historico", "/vagas"}:
            limite = _parsear_limite_historico(arg)
            self._despachar(self._enviar_historico, (chat_id, limite), assincrono)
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
        metricas = self._repositorio.obter_metricas(desde_utc=None)
        cota = self._gerenciador_cota.consultar_cota()
        msg = (
            "📊 <b>[STATUS DO AGENTE DE VAGAS]</b>\n\n"
            f"🔍 <b>Vagas Analisadas:</b> {metricas.total_analisadas}\n"
            f"🎯 <b>Vagas Qualificadas (Match &gt;= {SCORE_MINIMO_QUALIFICACAO}%):</b> {metricas.total_qualificadas}\n"
            f"🤖 <b>Auto-Applies Efetuados:</b> {metricas.total_auto_applies}\n\n"
            "💳 <b>[COTA SERPAPI AO VIVO]</b>\n"
            f"{formatar_bloco_cota_serpapi(cota)}\n\n"
            f"🟢 <i>Periodicidade: {escapar_html(PERIODICIDADE_VARREDURA_DESCRICAO)}.</i>"
        )
        self._telegram.enviar_mensagem(chat_id, msg)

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
            self._telegram.enviar_mensagem(chat_id, "🔗 <b>[LINK DETECTADO]</b> Acessando link...")
            raspado = self._extrator_url.extrair_texto_url(url_alvo)
            if not raspado:
                self._telegram.enviar_mensagem(
                    chat_id,
                    "⚠️ Nao foi possivel ler o link diretamente. Cole o texto da vaga ou envie um print.",
                )
                if not forcar_vaga:
                    self._responder_chat(chat_id, texto)
                return
            if forcar_vaga or eh_conteudo_vaga(raspado, url=url_alvo):
                extra = texto.replace(url_alvo, "").strip()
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
        titulo, empresa = _extrair_titulo_e_empresa(texto_vaga)
        vaga = VagaColetada(
            titulo=titulo,
            empresa=empresa,
            link=url_origem,
            descricao=texto_vaga,
            fonte="Telegram",
        )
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

    def _enviar_historico(self, chat_id: str, limite: int) -> None:
        try:
            vagas = self._repositorio.listar_vagas_qualificadas(limite=limite, offset=0)
            if not vagas:
                self._telegram.enviar_mensagem(chat_id, "ℹ️ Nenhuma vaga qualificada registrada ainda.")
                return
            perfil = self._carregador_perfil()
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
                    data_str = vaga.criado_em.date().isoformat() if vaga.criado_em else "N/A"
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


def _parsear_limite_historico(arg: str) -> int:
    if not arg.isdigit():
        return TAMANHO_PAGINA_HISTORICO_PADRAO
    return max(1, min(int(arg), MAX_ITENS_HISTORICO_POR_CONSULTA))

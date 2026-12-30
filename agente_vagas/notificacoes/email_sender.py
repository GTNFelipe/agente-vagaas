"""Envio seguro de e-mails de candidatura (Auto-Apply) e relatorios via Gmail SMTP."""

from __future__ import annotations

import logging
import smtplib
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from agente_vagas.core.config import ConfiguracoesApp
from agente_vagas.core.constantes import TIMEOUT_SMTP_SEGUNDOS
from agente_vagas.core.seguranca import escapar_html
from agente_vagas.dominio.modelos import AnaliseIA, PerfilCandidato, VagaColetada

logger = logging.getLogger(__name__)


def _montar_rodape_candidato(perfil: PerfilCandidato, email_fallback: str) -> str:
    contato = perfil.contato
    email_exibicao = contato.email or email_fallback
    linhas = [f"<b>{escapar_html(perfil.nome)}</b>"]
    if perfil.cargo_atual:
        linhas.append(escapar_html(perfil.cargo_atual))

    local_tel = [escapar_html(x) for x in (perfil.localizacao, contato.phone) if x]
    if local_tel:
        linhas.append(" | ".join(local_tel))

    links: list[str] = []
    if email_exibicao:
        links.append(f"Email: {escapar_html(email_exibicao)}")
    if contato.linkedin:
        links.append(f"LinkedIn: {escapar_html(contato.linkedin)}")
    if contato.github:
        links.append(f"GitHub: {escapar_html(contato.github)}")
    if links:
        linhas.append(" | ".join(links))
    return "<br>".join(linhas)


class EnviadorEmailService:
    """Envia candidaturas e relatorios HTML usando SMTP SSL com escape rigoroso."""

    def __init__(self, config: ConfiguracoesApp) -> None:
        self._usuario = config.gmail_user
        self._senha_app = config.gmail_app_password
        self._destinatario_notificacao = config.email_notificacao_efetivo

    @property
    def esta_configurado(self) -> bool:
        """Indica se as credenciais Gmail estao presentes."""
        return bool(self._usuario and self._senha_app)

    def enviar_candidatura(
        self,
        vaga: VagaColetada,
        analise: AnaliseIA,
        perfil: PerfilCandidato,
        caminho_pdf: Path,
    ) -> bool:
        """Envia curriculo e carta escapada contra HTML injection ao recrutador com copia."""
        if not self._usuario or not self._senha_app or not vaga.email_candidatura:
            logger.warning("Auto-Apply ignorado: credenciais Gmail ou e-mail do recrutador ausentes.")
            return False

        carta_html = escapar_html(analise.cover_letter).replace("\n", "<br>")
        empresa_html = escapar_html(vaga.empresa)
        rodape_html = _montar_rodape_candidato(perfil, self._usuario)

        corpo_html = (
            '<div style="font-family: Arial, sans-serif; color: #2D3748; line-height: 1.6;">'
            f"<p>Prezado(a) Recrutador(a) / Equipe de Selecao da <b>{empresa_html}</b>,</p>"
            f"<p>{carta_html}</p>"
            '<hr style="border: 0; border-top: 1px solid #E2E8F0;">'
            f"<p>{rodape_html}</p>"
            "<p><i>O curriculo completo em formato PDF encontra-se em anexo nesta mensagem.</i></p>"
            "</div>"
        )

        msg = MIMEMultipart()
        msg["From"] = self._usuario
        msg["To"] = vaga.email_candidatura
        msg["Cc"] = self._usuario
        msg["Subject"] = f"Candidatura: {vaga.titulo} - {perfil.nome}"
        msg.attach(MIMEText(corpo_html, "html", "utf-8"))

        if caminho_pdf.exists():
            anexo = MIMEApplication(caminho_pdf.read_bytes(), _subtype="pdf")
            anexo.add_header("Content-Disposition", "attachment", filename=caminho_pdf.name)
            msg.attach(anexo)

        destinatarios = [vaga.email_candidatura, self._usuario]
        return self._disparar_smtp(msg, destinatarios)

    def enviar_relatorio_html(self, assunto: str, corpo_html: str) -> bool:
        """Envia relatorio HTML para o e-mail de notificacao configurado."""
        if not self._usuario or not self._senha_app or not self._destinatario_notificacao:
            logger.warning("Relatorio por e-mail ignorado: credenciais Gmail nao configuradas.")
            return False

        msg = MIMEMultipart()
        msg["From"] = self._usuario
        msg["To"] = self._destinatario_notificacao
        msg["Subject"] = assunto
        msg.attach(MIMEText(corpo_html, "html", "utf-8"))
        return self._disparar_smtp(msg, [self._destinatario_notificacao])

    def _disparar_smtp(self, msg: MIMEMultipart, destinatarios: list[str]) -> bool:
        if not self._usuario or not self._senha_app:
            return False
        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=TIMEOUT_SMTP_SEGUNDOS) as servidor:
                servidor.login(self._usuario, self._senha_app)
                servidor.send_message(msg, to_addrs=destinatarios)
        except (smtplib.SMTPException, OSError):
            logger.exception("Erro ao enviar e-mail via SMTP.")
            return False
        logger.info("E-mail enviado com sucesso para %d destinatario(s).", len(destinatarios))
        return True

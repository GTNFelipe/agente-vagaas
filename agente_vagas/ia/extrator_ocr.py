"""Servico de OCR via IA priorizando Gemini Vision com fallback compativel."""

from __future__ import annotations

import base64
import io
import logging
from collections.abc import Sequence
from pathlib import Path

from PIL import Image

from agente_vagas.documentos.sanitizador import sanitizar_texto_para_pdf
from agente_vagas.ia.provedores import ErroProvedorIA, ProvedorIA

logger = logging.getLogger(__name__)

PROMPT_OCR_VAGA = (
    "Transcreva todo o texto presente nesta imagem. "
    "Se for uma vaga de emprego, mantenha o foco em cargo, empresa, requisitos, responsabilidades e descricao. "
    "Retorne APENAS o texto extraido, sem comentarios adicionais."
)


def _preparar_imagem_base64(caminho_imagem: Path, max_dimensao: int = 1024) -> str:
    with Image.open(caminho_imagem) as aberta:
        imagem = aberta.convert("RGB") if aberta.mode != "RGB" else aberta.copy()
        imagem.thumbnail((max_dimensao, max_dimensao), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        imagem.save(buffer, format="JPEG", quality=85)
        return base64.b64encode(buffer.getvalue()).decode("utf-8")


class ExtratorImagemOCRService:
    """Extrai texto de imagens de vagas usando apenas provedores com suporte a Vision."""

    def __init__(self, provedores: Sequence[ProvedorIA]) -> None:
        self._provedores_visao = [p for p in provedores if p.suporta_visao]

    def extrair_texto(self, caminho_imagem: Path) -> str:
        """Retorna texto sanitizado da imagem ou string vazia em falha."""
        if not caminho_imagem.exists():
            raise FileNotFoundError(f"Imagem nao encontrada: {caminho_imagem}")
        if not self._provedores_visao:
            raise ErroProvedorIA("Nenhum provedor com suporte a visao (OCR) configurado.")

        imagem_b64 = _preparar_imagem_base64(caminho_imagem)
        for provedor in self._provedores_visao:
            try:
                texto = provedor.extrair_texto_imagem(imagem_b64, "image/jpeg", PROMPT_OCR_VAGA)
                return sanitizar_texto_para_pdf(texto)
            except ErroProvedorIA as exc:
                logger.warning("Falha no OCR com '%s' (%s): %s", provedor.modelo, provedor.nome, exc)
        return ""

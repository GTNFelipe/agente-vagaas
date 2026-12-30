"""Cliente HTTP unico e verificado para a API do Telegram Bot."""

from __future__ import annotations

import logging
from pathlib import Path

import requests

from agente_vagas.core.http_client import criar_sessao_http

logger = logging.getLogger(__name__)


def _extrair_descricao_erro(resposta: requests.Response) -> str:
    content_type = resposta.headers.get("content-type", "")
    if content_type.startswith("application/json"):
        try:
            dados: object = resposta.json()
        except ValueError:
            return resposta.text
        if isinstance(dados, dict):
            return str(dados.get("description", resposta.text))
    return resposta.text


class ClienteTelegram:
    """Encapsula comunicacao HTTP com a Bot API verificando status em todas as chamadas."""

    def __init__(self, token: str, sessao: requests.Session | None = None) -> None:
        if not token.strip():
            raise ValueError("[FAIL FAST] TELEGRAM_BOT_TOKEN nao pode estar vazio.")
        self._token = token.strip()
        self._api_url = f"https://api.telegram.org/bot{self._token}"
        self._file_url = f"https://api.telegram.org/file/bot{self._token}"
        self._sessao = sessao or criar_sessao_http(retries=1, backoff_factor=0.3)

    def enviar_mensagem(
        self,
        chat_id: str,
        texto: str,
        *,
        reply_markup: dict[str, object] | None = None,
        desativar_preview: bool = True,
    ) -> bool:
        """Envia mensagem HTML com fallback automatico para texto puro em erro de entidade."""
        if not chat_id or not texto:
            return False
        payload: dict[str, object] = {
            "chat_id": chat_id,
            "text": texto,
            "parse_mode": "HTML",
            "disable_web_page_preview": desativar_preview,
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup

        url = f"{self._api_url}/sendMessage"
        try:
            resp = self._sessao.post(url, json=payload, timeout=10)
            if resp.status_code != 200:
                desc = _extrair_descricao_erro(resp)
                if any(chave in desc.lower() for chave in ("parse", "entity", "tag")):
                    logger.warning("Falha de parse HTML no Telegram (%s). Reenviando texto puro.", desc)
                    payload.pop("parse_mode", None)
                    resp = self._sessao.post(url, json=payload, timeout=10)
        except requests.RequestException:
            logger.exception("Falha de conexao ao enviar mensagem Telegram.")
            return False
        if resp.status_code == 200:
            return True
        logger.error(
            "Erro ao enviar mensagem Telegram (HTTP %s): %s",
            resp.status_code,
            _extrair_descricao_erro(resp),
        )
        return False

    def enviar_documento(self, chat_id: str, caminho_arquivo: Path, legenda: str | None = None) -> bool:
        """Envia arquivo em anexo e valida explicitamente o codigo HTTP da resposta."""
        if not chat_id or not caminho_arquivo.exists():
            return False
        url = f"{self._api_url}/sendDocument"
        dados: dict[str, str] = {"chat_id": chat_id}
        if legenda:
            dados["caption"] = legenda
            dados["parse_mode"] = "HTML"
        try:
            with caminho_arquivo.open("rb") as arquivo:
                resp = self._sessao.post(
                    url,
                    data=dados,
                    files={"document": (caminho_arquivo.name, arquivo)},
                    timeout=15,
                )
        except (requests.RequestException, OSError):
            logger.exception("Erro ao enviar anexo '%s' para Telegram.", caminho_arquivo.name)
            return False
        if resp.status_code == 200:
            return True
        logger.error(
            "Falha ao enviar anexo '%s' (HTTP %s): %s",
            caminho_arquivo.name,
            resp.status_code,
            _extrair_descricao_erro(resp),
        )
        return False

    def obter_updates(self, offset: int, timeout_long_polling: int = 15) -> list[dict[str, object]]:
        """Executa long polling e retorna lista de updates do Telegram."""
        url = f"{self._api_url}/getUpdates"
        resp = self._sessao.get(
            url,
            params={"offset": offset, "timeout": timeout_long_polling},
            timeout=(10, timeout_long_polling + 10),
        )
        if resp.status_code == 409:
            logger.warning("Conflito de polling (409) detectado no Telegram.")
            return []
        if resp.status_code != 200:
            logger.warning("getUpdates retornou HTTP %s.", resp.status_code)
            return []
        try:
            dados: object = resp.json()
        except ValueError:
            logger.warning("getUpdates retornou JSON invalido.")
            return []
        if not isinstance(dados, dict):
            return []
        resultado = dados.get("result")
        if not isinstance(resultado, list):
            return []
        return [item for item in resultado if isinstance(item, dict)]

    def baixar_arquivo(self, file_id: str, destino: Path) -> bool:
        """Baixa arquivo (foto) via getFile para o caminho informado."""
        try:
            resp_meta = self._sessao.get(f"{self._api_url}/getFile", params={"file_id": file_id}, timeout=10)
            if resp_meta.status_code != 200:
                return False
            meta: object = resp_meta.json()
            if not isinstance(meta, dict):
                return False
            result = meta.get("result")
            if not isinstance(result, dict):
                return False
            file_path = result.get("file_path")
            if not isinstance(file_path, str) or not file_path:
                return False
            resp_arquivo = self._sessao.get(f"{self._file_url}/{file_path}", timeout=15)
            if resp_arquivo.status_code != 200:
                return False
            destino.write_bytes(resp_arquivo.content)
        except (requests.RequestException, OSError):
            logger.exception("Erro ao baixar arquivo do Telegram.")
            return False
        return True

    def verificar_saude(self) -> bool:
        """Executa ping getMe para validar conectividade com a API."""
        try:
            resp = self._sessao.get(f"{self._api_url}/getMe", timeout=10)
        except requests.RequestException:
            return False
        return resp.status_code == 200

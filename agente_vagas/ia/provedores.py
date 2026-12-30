"""Adaptadores de provedores de IA (Google Gemini REST nativo com header auth e Groq)."""

from __future__ import annotations

import logging
from typing import Protocol

import requests
from groq import Groq, GroqError, RateLimitError

from agente_vagas.core.config import ConfiguracoesApp
from agente_vagas.core.constantes import (
    MODELOS_GEMINI_PADRAO,
    MODELOS_GROQ_PADRAO,
    TIMEOUT_API_GEMINI_SEGUNDOS,
    TIMEOUT_API_GROQ_SEGUNDOS,
)
from agente_vagas.core.http_client import criar_sessao_http

logger = logging.getLogger(__name__)

ENDPOINT_GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class ErroProvedorIA(RuntimeError):
    """Erro base ao comunicar com um provedor de IA."""


class ErroLimiteTaxaIA(ErroProvedorIA):
    """Erro especifico de rate limit (HTTP 429)."""


class ProvedorIA(Protocol):
    """Contrato comum para geracao de texto, JSON estruturado e OCR."""

    @property
    def nome(self) -> str: ...

    @property
    def modelo(self) -> str: ...

    @property
    def suporta_visao(self) -> bool: ...

    def gerar_texto(
        self,
        prompt_sistema: str,
        prompt_usuario: str,
        temperatura: float = 0.7,
        max_tokens: int = 600,
    ) -> str:
        """Gera resposta textual livre."""
        ...

    def gerar_json(self, prompt_usuario: str, temperatura: float = 0.1) -> str:
        """Gera resposta em formato JSON estrito."""
        ...

    def extrair_texto_imagem(self, imagem_base64: str, mime_type: str, prompt: str) -> str:
        """Extrai texto de uma imagem codificada em base64."""
        ...


def _extrair_texto_resposta_gemini(dados: object) -> str:
    if not isinstance(dados, dict):
        raise ErroProvedorIA("Resposta invalida da API Gemini (objeto esperado).")
    candidatos = dados.get("candidates")
    if not isinstance(candidatos, list) or not candidatos:
        raise ErroProvedorIA("API Gemini nao retornou candidatos de resposta.")
    primeiro = candidatos[0]
    if not isinstance(primeiro, dict):
        raise ErroProvedorIA("Formato inesperado de candidato na API Gemini.")
    conteudo = primeiro.get("content")
    if not isinstance(conteudo, dict):
        raise ErroProvedorIA("Candidato Gemini sem campo 'content'.")
    partes = conteudo.get("parts")
    if not isinstance(partes, list) or not partes:
        raise ErroProvedorIA("Conteudo Gemini sem campo 'parts'.")
    textos = [str(parte["text"]) for parte in partes if isinstance(parte, dict) and isinstance(parte.get("text"), str)]
    texto_final = "\n".join(textos).strip()
    if not texto_final:
        raise ErroProvedorIA("API Gemini retornou resposta textual vazia.")
    return texto_final


class ProvedorGeminiHTTP:
    """Cliente REST nativo do Google Gemini com autenticacao via header e suporte a Vision."""

    def __init__(
        self,
        api_key: str,
        modelo: str,
        timeout: float = TIMEOUT_API_GEMINI_SEGUNDOS,
        sessao: requests.Session | None = None,
    ) -> None:
        self._api_key = api_key
        self._modelo = modelo
        self._timeout = timeout
        self._sessao = sessao or criar_sessao_http(retries=1, backoff_factor=0.3)

    @property
    def nome(self) -> str:
        return "Google Gemini"

    @property
    def modelo(self) -> str:
        return self._modelo

    @property
    def suporta_visao(self) -> bool:
        return True

    def _executar(self, payload: dict[str, object]) -> str:
        url = f"{ENDPOINT_GEMINI_BASE}/{self._modelo}:generateContent"
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        try:
            resposta = self._sessao.post(url, headers=headers, json=payload, timeout=self._timeout)
        except requests.RequestException as exc:
            raise ErroProvedorIA(f"Falha de rede ao chamar Gemini ({self._modelo}): {exc}") from exc

        if resposta.status_code == 429:
            raise ErroLimiteTaxaIA(f"Rate limit (429) no Gemini ({self._modelo}).")
        if resposta.status_code >= 400:
            raise ErroProvedorIA(f"Gemini ({self._modelo}) retornou HTTP {resposta.status_code}.")
        try:
            dados: object = resposta.json()
        except ValueError as exc:
            raise ErroProvedorIA(f"Gemini ({self._modelo}) retornou JSON invalido.") from exc
        return _extrair_texto_resposta_gemini(dados)

    def gerar_texto(
        self,
        prompt_sistema: str,
        prompt_usuario: str,
        temperatura: float = 0.7,
        max_tokens: int = 600,
    ) -> str:
        payload: dict[str, object] = {
            "system_instruction": {"parts": [{"text": prompt_sistema}]},
            "contents": [{"role": "user", "parts": [{"text": prompt_usuario}]}],
            "generationConfig": {"temperature": temperatura, "maxOutputTokens": max_tokens},
        }
        return self._executar(payload)

    def gerar_json(self, prompt_usuario: str, temperatura: float = 0.1) -> str:
        payload: dict[str, object] = {
            "contents": [{"role": "user", "parts": [{"text": prompt_usuario}]}],
            "generationConfig": {
                "temperature": temperatura,
                "responseMimeType": "application/json",
            },
        }
        return self._executar(payload)

    def extrair_texto_imagem(self, imagem_base64: str, mime_type: str, prompt: str) -> str:
        payload: dict[str, object] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": mime_type, "data": imagem_base64}},
                    ],
                }
            ],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 1000},
        }
        return self._executar(payload)


class ProvedorGroq:
    """Adaptador do SDK Groq para fallback de chat, JSON e OCR em modelos vision."""

    def __init__(self, cliente: Groq, modelo: str, suporta_visao: bool = False) -> None:
        self._cliente = cliente
        self._modelo = modelo
        self._suporta_visao = suporta_visao

    @property
    def nome(self) -> str:
        return "Groq"

    @property
    def modelo(self) -> str:
        return self._modelo

    @property
    def suporta_visao(self) -> bool:
        return self._suporta_visao

    def gerar_texto(
        self,
        prompt_sistema: str,
        prompt_usuario: str,
        temperatura: float = 0.7,
        max_tokens: int = 600,
    ) -> str:
        try:
            resposta = self._cliente.chat.completions.create(
                model=self._modelo,
                messages=[
                    {"role": "system", "content": prompt_sistema},
                    {"role": "user", "content": prompt_usuario},
                ],
                temperature=temperatura,
                max_tokens=max_tokens,
            )
        except RateLimitError as exc:
            raise ErroLimiteTaxaIA(f"Rate limit na Groq ({self._modelo}).") from exc
        except GroqError as exc:
            raise ErroProvedorIA(f"Erro da Groq ({self._modelo}): {exc}") from exc

        if not resposta.choices:
            raise ErroProvedorIA(f"Groq ({self._modelo}) nao retornou escolhas.")
        conteudo = resposta.choices[0].message.content
        if not conteudo or not conteudo.strip():
            raise ErroProvedorIA(f"Groq ({self._modelo}) retornou resposta vazia.")
        return conteudo.strip()

    def gerar_json(self, prompt_usuario: str, temperatura: float = 0.1) -> str:
        try:
            resposta = self._cliente.chat.completions.create(
                model=self._modelo,
                messages=[{"role": "user", "content": prompt_usuario}],
                temperature=temperatura,
                response_format={"type": "json_object"},
            )
        except RateLimitError as exc:
            raise ErroLimiteTaxaIA(f"Rate limit na Groq ({self._modelo}).") from exc
        except GroqError as exc:
            raise ErroProvedorIA(f"Erro da Groq ({self._modelo}): {exc}") from exc

        if not resposta.choices:
            raise ErroProvedorIA(f"Groq ({self._modelo}) nao retornou escolhas JSON.")
        conteudo = resposta.choices[0].message.content
        if not conteudo or not conteudo.strip():
            raise ErroProvedorIA(f"Groq ({self._modelo}) retornou JSON vazio.")
        return conteudo.strip()

    def extrair_texto_imagem(self, imagem_base64: str, mime_type: str, prompt: str) -> str:
        if not self._suporta_visao:
            raise ErroProvedorIA(f"Modelo Groq '{self._modelo}' nao suporta entrada de imagem.")
        try:
            resposta = self._cliente.chat.completions.create(
                model=self._modelo,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:{mime_type};base64,{imagem_base64}"},
                            },
                        ],
                    }
                ],
                temperature=0.1,
                max_tokens=1000,
            )
        except RateLimitError as exc:
            raise ErroLimiteTaxaIA(f"Rate limit no OCR Groq ({self._modelo}).") from exc
        except GroqError as exc:
            raise ErroProvedorIA(f"Erro no OCR Groq ({self._modelo}): {exc}") from exc

        if not resposta.choices:
            raise ErroProvedorIA(f"OCR Groq ({self._modelo}) nao retornou escolhas.")
        conteudo = resposta.choices[0].message.content
        if not conteudo or not conteudo.strip():
            raise ErroProvedorIA(f"OCR Groq ({self._modelo}) retornou texto vazio.")
        return conteudo.strip()


def montar_cadeia_provedores(config: ConfiguracoesApp) -> list[ProvedorIA]:
    """Monta cadeia priorizada Gemini -> Groq com base nas chaves disponiveis."""
    provedores: list[ProvedorIA] = []
    chave_gemini = config.chave_gemini_efetiva
    if chave_gemini:
        for modelo in MODELOS_GEMINI_PADRAO:
            provedores.append(ProvedorGeminiHTTP(api_key=chave_gemini, modelo=modelo))

    if config.groq_api_key:
        cliente_groq = Groq(api_key=config.groq_api_key, timeout=TIMEOUT_API_GROQ_SEGUNDOS)
        modelos_groq: list[str] = []
        modelo_env = config.groq_model or config.llm_model
        if modelo_env:
            modelos_groq.append(modelo_env)
        for modelo in MODELOS_GROQ_PADRAO:
            if modelo not in modelos_groq:
                modelos_groq.append(modelo)
        for modelo in modelos_groq:
            provedores.append(
                ProvedorGroq(
                    cliente=cliente_groq,
                    modelo=modelo,
                    suporta_visao=(modelo == "qwen/qwen3.8-27b"),
                )
            )
    return provedores

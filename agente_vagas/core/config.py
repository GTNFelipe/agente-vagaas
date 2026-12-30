"""Configuracao central tipada via Pydantic Settings."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _limpar_valor_env(valor: str | None) -> str | None:
    if valor is None:
        return None
    limpo = valor.strip().strip('"').strip("'")
    return limpo or None


class ConfiguracoesApp(BaseSettings):
    """Variaveis de ambiente validadas sem sobrescrever o ambiente do CI."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    gemini_api_key: str | None = None
    google_api_key: str | None = None
    groq_api_key: str | None = None
    groq_model: str | None = None
    llm_model: str | None = None

    supabase_url: str | None = None
    supabase_key: str | None = None

    gmail_user: str | None = None
    gmail_app_password: str | None = None
    notify_email: str | None = None

    serpapi_key: str | None = None
    serpapi_keys: str | None = None

    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None

    github_token: str | None = None

    @field_validator(
        "gemini_api_key",
        "google_api_key",
        "groq_api_key",
        "groq_model",
        "llm_model",
        "supabase_key",
        "gmail_user",
        "gmail_app_password",
        "notify_email",
        "serpapi_key",
        "serpapi_keys",
        "telegram_bot_token",
        "telegram_chat_id",
        "github_token",
        mode="before",
    )
    @classmethod
    def _normalizar_strings_opcionais(cls, valor: object) -> str | None:
        if valor is None:
            return None
        return _limpar_valor_env(str(valor))

    @field_validator("supabase_url", mode="before")
    @classmethod
    def _normalizar_supabase_url(cls, valor: object) -> str | None:
        if valor is None:
            return None
        url = _limpar_valor_env(str(valor))
        if not url:
            return None
        if url.lower().startswith("http://"):
            raise ValueError("SUPABASE_URL deve utilizar HTTPS.")
        if not url.lower().startswith("https://"):
            url = f"https://{url}"
        partes = urlsplit(url)
        if partes.scheme.lower() != "https" or not (partes.hostname or "").strip():
            raise ValueError("SUPABASE_URL invalida: informe um hostname HTTPS valido.")
        return url.rstrip("/")

    @property
    def chave_gemini_efetiva(self) -> str | None:
        """Retorna a chave Gemini configurada em qualquer das duas variaveis."""
        return self.gemini_api_key or self.google_api_key

    @property
    def email_notificacao_efetivo(self) -> str | None:
        """Retorna o e-mail de destino para copias e relatorios."""
        return self.notify_email or self.gmail_user

    @property
    def chaves_serpapi(self) -> list[str]:
        """Retorna lista deduplicada de chaves SerpAPI mantendo a ordem."""
        bruto = self.serpapi_keys or self.serpapi_key or ""
        vistas: set[str] = set()
        chaves: list[str] = []
        for item in re.split(r"[,;\s]+", bruto):
            chave = item.strip()
            if chave and chave not in vistas:
                vistas.add(chave)
                chaves.append(chave)
        return chaves


def carregar_configuracoes() -> ConfiguracoesApp:
    """Instancia configuracoes a partir do ambiente atual (e `.env` se existir)."""
    return ConfiguracoesApp()

"""Carregamento e validacao fail-fast do perfil mestre do candidato."""

from __future__ import annotations

import json
import os
from pathlib import Path

from agente_vagas.dominio.modelos import PerfilCandidato

CAMINHO_PERFIL_PADRAO = Path("master_profile.json")


def carregar_perfil_base(caminho_arquivo: Path = CAMINHO_PERFIL_PADRAO) -> PerfilCandidato:
    """Carrega e valida o perfil base via MASTER_PROFILE_JSON ou arquivo local."""
    conteudo_env = os.environ.get("MASTER_PROFILE_JSON")
    if conteudo_env:
        dados_env: object = json.loads(conteudo_env)
        if not isinstance(dados_env, dict):
            raise TypeError("[FAIL FAST] MASTER_PROFILE_JSON deve conter um objeto JSON valido.")
        return PerfilCandidato.model_validate(dados_env)

    if caminho_arquivo.exists():
        dados_arquivo: object = json.loads(caminho_arquivo.read_text(encoding="utf-8"))
        if not isinstance(dados_arquivo, dict):
            raise TypeError(f"[FAIL FAST] O conteudo de '{caminho_arquivo}' nao e um objeto JSON valido.")
        return PerfilCandidato.model_validate(dados_arquivo)

    raise FileNotFoundError(
        "Perfil mestre nao encontrado. Defina a variavel MASTER_PROFILE_JSON ou crie o arquivo master_profile.json."
    )

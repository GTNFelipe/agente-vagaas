"""Entrypoint principal da varredura autonoma de vagas."""

from __future__ import annotations

from agente_vagas.bootstrap import montar_aplicacao
from agente_vagas.core.logging_config import configurar_logging
from agente_vagas.dominio.perfil_loader import carregar_perfil_base


def main(*, manual: bool = False, target_chat_id: str | None = None) -> None:
    """Executa uma rodada completa de coleta, analise e candidatura."""
    configurar_logging()
    perfil = carregar_perfil_base()
    app = montar_aplicacao()
    app.varredura.executar(perfil, manual=manual, chat_id_destino=target_chat_id)


if __name__ == "__main__":
    main()

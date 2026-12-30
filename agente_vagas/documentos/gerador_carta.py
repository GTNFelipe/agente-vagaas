"""Geracao de carta de apresentacao em arquivo texto puro."""

from __future__ import annotations

import logging
from pathlib import Path

from agente_vagas.core.datas import agora_brasilia
from agente_vagas.core.seguranca import sanitizar_nome_arquivo
from agente_vagas.documentos.sanitizador import sanitizar_texto_para_pdf
from agente_vagas.dominio.modelos import AnaliseIA, PerfilCandidato, VagaColetada

logger = logging.getLogger(__name__)


def _montar_saudacao(vaga: VagaColetada, analise: AnaliseIA) -> str:
    nome_recrutador = analise.nome_recrutador.strip()
    genero = analise.genero_recrutador.strip().upper()
    if nome_recrutador and nome_recrutador.lower() not in {"vazio", "nao identificado", "não identificado"}:
        if genero == "M":
            return f"Prezado {nome_recrutador},"
        if genero == "F":
            return f"Prezada {nome_recrutador},"
        return f"Prezado(a) {nome_recrutador},"
    return f"Prezado(a) Recrutador(a) / Equipe de Selecao da {vaga.empresa},"


def gerar_carta_apresentacao(
    vaga: VagaColetada,
    analise: AnaliseIA,
    perfil: PerfilCandidato,
    diretorio_saida: Path,
) -> Path:
    """Gera carta de apresentacao sanitizada no diretorio informado."""
    diretorio_saida.mkdir(parents=True, exist_ok=True)
    titulo_limpo = sanitizar_nome_arquivo(vaga.titulo, limite=35, padrao="Vaga")
    empresa_limpa = sanitizar_nome_arquivo(vaga.empresa, limite=30, padrao="Empresa")
    caminho = diretorio_saida / f"Carta_Apresentacao_{titulo_limpo}_{empresa_limpa}.txt"

    contato = perfil.contato
    saudacao = _montar_saudacao(vaga, analise)
    data_str = agora_brasilia().strftime("%d/%m/%Y")

    conteudo = (
        "================================================================================\n"
        "CARTA DE APRESENTACAO PROFISSIONAL\n"
        f"Candidato: {perfil.nome}\n"
        f"Cargo Alvo: {vaga.titulo}\n"
        f"Empresa: {vaga.empresa}\n"
        f"Data: {data_str}\n"
        f"Contatos: {contato.email} | Tel: {contato.phone} | {perfil.localizacao}\n"
        f"LinkedIn: {contato.linkedin} | GitHub: {contato.github}\n"
        "================================================================================\n\n"
        f"{saudacao}\n\n"
        f"{analise.cover_letter}\n\n"
        "Atenciosamente,\n"
        f"{perfil.nome}\n"
        f"{perfil.cargo_atual or 'Software Engineer'}\n"
        f"{contato.email} | {contato.phone}\n"
    )

    caminho.write_text(sanitizar_texto_para_pdf(conteudo), encoding="utf-8")
    logger.info("Carta de apresentacao salva em '%s'.", caminho)
    return caminho

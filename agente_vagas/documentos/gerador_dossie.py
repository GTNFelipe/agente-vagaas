"""Geracao do dossie de preparacao para entrevista em Markdown."""

from __future__ import annotations

import logging
from pathlib import Path

from agente_vagas.core.datas import agora_brasilia
from agente_vagas.core.seguranca import sanitizar_nome_arquivo
from agente_vagas.documentos.sanitizador import sanitizar_texto_para_pdf
from agente_vagas.dominio.modelos import AnaliseIA, VagaColetada

logger = logging.getLogger(__name__)


def gerar_dossie_markdown(vaga: VagaColetada, analise: AnaliseIA, diretorio_saida: Path) -> Path:
    """Gera arquivo Markdown com insights, perguntas provaveis e pitch para entrevista."""
    diretorio_saida.mkdir(parents=True, exist_ok=True)
    titulo_limpo = sanitizar_nome_arquivo(vaga.titulo, limite=35, padrao="Vaga")
    empresa_limpa = sanitizar_nome_arquivo(vaga.empresa, limite=30, padrao="Empresa")
    caminho = diretorio_saida / f"Dossie_{titulo_limpo}_{empresa_limpa}.md"

    dossie = analise.dossie_entrevista
    pitch = dossie.pitch_elevador or (
        "Apresente sua trajetoria destacando entregas praticas em engenharia de software e resultados reais."
    )
    data_str = agora_brasilia().strftime("%d/%m/%Y %H:%M")

    linhas: list[str] = [
        "# Dossie de Preparacao para Entrevista",
        "",
        f"**Cargo:** {vaga.titulo}",
        f"**Empresa:** {vaga.empresa}",
        f"**Score de Aderencia (Match):** {analise.match_score}%",
        f"**Link da Vaga:** {vaga.link or 'N/A'}",
        f"**Data da Analise:** {data_str} (BRT)",
        "",
        "---",
        "",
        "## Justificativa do Match",
        analise.justificativa_match or "N/A",
        "",
        "---",
        "",
        "## Pitch de Apresentacao (1 Minuto)",
        f'> "{pitch}"',
        "",
        "---",
        "",
        "## Pontos Fortes a Destacar",
    ]
    linhas.extend(f"- {ponto}" for ponto in dossie.pontos_fortes)

    linhas.extend(["", "---", "", "## Perguntas Provaveis e Respostas Sugeridas", ""])
    for indice, qa in enumerate(dossie.perguntas_provaveis, start=1):
        resposta = qa.resposta_sugerida or "Responda com base nas experiencias factuais do perfil."
        linhas.extend([f"### {indice}. {qa.pergunta}", f"**Resposta Recomendada:** {resposta}", ""])

    linhas.extend(["---", "", "## Perguntas Estrategicas para o Recrutador", ""])
    linhas.extend(f"- {pergunta}" for pergunta in dossie.perguntas_para_recrutador)

    linhas.extend(
        [
            "",
            "---",
            "",
            "## Resumo Profissional Otimizado para ATS",
            analise.resumo_adaptado,
            "",
            "---",
            "",
            "## Carta de Apresentacao Gerada",
            analise.cover_letter,
            "",
        ]
    )

    caminho.write_text(sanitizar_texto_para_pdf("\n".join(linhas)), encoding="utf-8")
    logger.info("Dossie gerado em '%s'.", caminho)
    return caminho

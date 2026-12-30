"""Geracao de curriculo em PDF ATS-friendly via ReportLab."""

from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Flowable, HRFlowable, Paragraph, SimpleDocTemplate, Spacer

from agente_vagas.documentos.sanitizador import formatar_para_paragrafo_pdf
from agente_vagas.dominio.modelos import (
    AnaliseIA,
    ExperienciaProfissional,
    FormacaoAcademica,
    PerfilCandidato,
)
from agente_vagas.dominio.validacao_habilidades import (
    habilidades_fallback_perfil,
    validar_habilidades_factuais,
)


def _criar_estilos() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "titulo": ParagraphStyle(
            "TitleStyle",
            parent=base["Heading1"],
            fontSize=18,
            leading=22,
            textColor=colors.HexColor("#1A202C"),
            spaceAfter=4,
        ),
        "contato": ParagraphStyle(
            "ContactStyle",
            parent=base["Normal"],
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#4A5568"),
            spaceAfter=10,
        ),
        "secao": ParagraphStyle(
            "SectionStyle",
            parent=base["Heading2"],
            fontSize=12,
            leading=16,
            textColor=colors.HexColor("#2B6CB0"),
            spaceBefore=10,
            spaceAfter=4,
        ),
        "corpo": ParagraphStyle(
            "BodyStyle",
            parent=base["Normal"],
            fontSize=10,
            leading=14,
            textColor=colors.HexColor("#2D3748"),
        ),
    }


def _selecionar_experiencias(perfil: PerfilCandidato, analise: AnaliseIA) -> list[ExperienciaProfissional]:
    if analise.is_english and analise.experiencias_traduzidas:
        return analise.experiencias_traduzidas
    if analise.experiencias_selecionadas:
        return analise.experiencias_selecionadas
    return perfil.experiencias[:3]


def _selecionar_formacoes(perfil: PerfilCandidato, analise: AnaliseIA) -> list[FormacaoAcademica]:
    if analise.is_english and analise.formacao_traduzida:
        return analise.formacao_traduzida
    return perfil.formacao


def _adicionar_cabecalho(story: list[Flowable], perfil: PerfilCandidato, estilos: dict[str, ParagraphStyle]) -> None:
    contato = perfil.contato
    partes_contato = [
        formatar_para_paragrafo_pdf(perfil.cargo_atual),
        formatar_para_paragrafo_pdf(perfil.localizacao),
        f"Email: {formatar_para_paragrafo_pdf(contato.email)}" if contato.email.strip() else "",
        f"Tel: {formatar_para_paragrafo_pdf(contato.phone)}" if contato.phone.strip() else "",
        f"LinkedIn: {formatar_para_paragrafo_pdf(contato.linkedin)}" if contato.linkedin.strip() else "",
    ]
    story.append(Paragraph(f"<b>{formatar_para_paragrafo_pdf(perfil.nome)}</b>", estilos["titulo"]))
    story.append(Paragraph(" | ".join(p for p in partes_contato if p), estilos["contato"]))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CBD5E0"), spaceAfter=10))


def _adicionar_habilidades(
    story: list[Flowable],
    perfil: PerfilCandidato,
    analise: AnaliseIA,
    estilos: dict[str, ParagraphStyle],
) -> None:
    titulo_secao = "TECHNICAL SKILLS" if analise.is_english else "HABILIDADES TECNICAS"
    story.append(Paragraph(f"<b>{titulo_secao}</b>", estilos["secao"]))
    validadas = validar_habilidades_factuais(analise.habilidades_destacadas, perfil)
    if not validadas:
        validadas = habilidades_fallback_perfil(perfil, limite=8)
    texto = ", ".join(formatar_para_paragrafo_pdf(h) for h in validadas)
    story.append(Paragraph(texto, estilos["corpo"]))
    story.append(Spacer(1, 10))


def _adicionar_experiencias(
    story: list[Flowable],
    perfil: PerfilCandidato,
    analise: AnaliseIA,
    estilos: dict[str, ParagraphStyle],
) -> None:
    titulo_secao = "PROFESSIONAL EXPERIENCE" if analise.is_english else "EXPERIENCIA PROFISSIONAL"
    story.append(Paragraph(f"<b>{titulo_secao}</b>", estilos["secao"]))
    for exp in _selecionar_experiencias(perfil, analise):
        cargo = formatar_para_paragrafo_pdf(exp.cargo)
        empresa = formatar_para_paragrafo_pdf(exp.empresa)
        periodo = formatar_para_paragrafo_pdf(exp.periodo)
        story.append(Paragraph(f"<b>{cargo}</b> - {empresa} ({periodo})", estilos["corpo"]))
        for detalhe in exp.detalhes:
            story.append(Paragraph(f"• {formatar_para_paragrafo_pdf(detalhe)}", estilos["corpo"]))
        story.append(Spacer(1, 6))


def _adicionar_formacao(
    story: list[Flowable],
    perfil: PerfilCandidato,
    analise: AnaliseIA,
    estilos: dict[str, ParagraphStyle],
) -> None:
    story.append(Spacer(1, 4))
    titulo_secao = "EDUCATION" if analise.is_english else "FORMACAO ACADEMICA"
    story.append(Paragraph(f"<b>{titulo_secao}</b>", estilos["secao"]))
    rotulo_conc = "Graduated: " if analise.is_english else "Conclusao: "
    for form in _selecionar_formacoes(perfil, analise):
        curso = formatar_para_paragrafo_pdf(form.curso)
        inst = formatar_para_paragrafo_pdf(form.instituicao)
        conc = formatar_para_paragrafo_pdf(form.conclusao)
        sufixo_conc = f" ({rotulo_conc}{conc})" if conc else ""
        story.append(Paragraph(f"<b>{curso}</b> - {inst}{sufixo_conc}", estilos["corpo"]))


def gerar_pdf_curriculo(perfil: PerfilCandidato, analise: AnaliseIA, caminho_saida: Path) -> Path:
    """Gera PDF limpo e sanitizado para ATS no caminho especificado."""
    caminho_saida.parent.mkdir(parents=True, exist_ok=True)
    estilos = _criar_estilos()
    story: list[Flowable] = []

    _adicionar_cabecalho(story, perfil, estilos)

    titulo_resumo = "PROFESSIONAL SUMMARY" if analise.is_english else "RESUMO PROFISSIONAL"
    story.append(Paragraph(f"<b>{titulo_resumo}</b>", estilos["secao"]))
    resumo = analise.resumo_adaptado or perfil.resumo_profissional
    story.append(Paragraph(formatar_para_paragrafo_pdf(resumo), estilos["corpo"]))
    story.append(Spacer(1, 10))

    _adicionar_habilidades(story, perfil, analise, estilos)
    _adicionar_experiencias(story, perfil, analise, estilos)
    _adicionar_formacao(story, perfil, analise, estilos)

    doc = SimpleDocTemplate(
        str(caminho_saida),
        pagesize=letter,
        rightMargin=40,
        leftMargin=40,
        topMargin=40,
        bottomMargin=40,
    )
    doc.build(story)
    return caminho_saida

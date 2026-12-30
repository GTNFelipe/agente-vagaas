"""Filtros estritos de elegibilidade, localidade, gratuicidade e nivel."""

from __future__ import annotations

import logging
import re

from agente_vagas.dominio.modelos import VagaColetada

logger = logging.getLogger(__name__)

PADROES_PAYWALL: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"assine\b.*?\bpara\s+(se\s+)?candidatar\b",
        r"vaga\s+exclusiva\s+para\s+assinantes\b",
        r"membros?\s+premium\b",
        r"plano\s+vip\b",
        r"seja\s+vip\b",
        r"torne-se\s+vip\b",
        r"\bvaga\s+vip\b",
        r"\bárea\s+vip\b",
        r"assinatura\s+paga\b",
        r"fa[cç]a\s+um\s+plano\s+para\b",
        r"candidatura\s+paga\b",
        r"pague\s+para\s+candidatar\b",
        r"trabalhaes\.com\.br",
        r"bebee\.com",
    )
)

AREAS_EXCLUIDAS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bcloud\b", r"\bdevops\b", r"\bsre\b",
        r"\bdados\b", r"\bdata\b", r"\bbi\b", r"\bbusiness\s+intelligence\b",
        r"\bsuporte\b", r"\bhelpdesk\b", r"\bservice\s*desk\b", r"\bn1\b", r"\bn2\b", r"\bn3\b",
        r"\binfraestrutura\b", r"\binfra\b", r"\bredes\b", r"\bt[eé]cnico\b", r"\binfosec\b", r"\bsoc\b",
        r"\bprofessor[a]?\b", r"\bdocente\b", r"\binstrutor[a]?\b", r"\btutor[a]?\b", r"\btreinador[a]?\b",
        r"\bcomercial\b", r"\bvendas\b", r"\bvendedor[a]?\b", r"\bsdr\b", r"\bbdr\b",
        r"\bscrum\s*master\b", r"\bagile\s*coach\b", r"\bproduct\s*owner\b", r"\bproduct\s*manager\b",
        r"\bdesigner\b", r"\bux\b", r"\bui\b",
        r"\best[aá]gio\b", r"\bestagi[aá]rio\b", r"\bintern\b", r"\binternship\b", r"\btrainee\b",
        r"\bbanco\s+de\s+talentos\b", r"\btalent\s+pool\b",
    )
)

SENIORIDADES_ALTAS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bs[eê]nior\b", r"\bsr\.?\b", r"\bsnr\b", r"\bstaff\b", r"\bprincipal\b", r"\bdistinguished\b",
        r"\blead\b", r"\bl[ií]der\b", r"\bcoordenador\b", r"\bgerente\b", r"\bmanager\b",
        r"\bhead\b", r"\bdiretor\b", r"\barquitet[oa]\b", r"\barchitect\b", r"\bespecialista\b", r"\bspecialist\b",
    )
)

TITULOS_DEV_ANALISTA: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bdesenvolvedor[a]?\b", r"\bdeveloper\b", r"\bprogramador[a]?\b", r"\bprogrammer\b",
        r"\bsoftware\s+engineer\b", r"\bengenheiro[a]?\s+de\s+software\b",
        r"\banalista\b", r"\bautoma[cç][aã]o\b", r"\bn8n\b",
        r"\bno\s*-?\s*code\b", r"\blow\s*-?\s*code\b", r"\bvibe\s*cod(e|ing)\b",
        r"\bfull\s*stack\b", r"\bfullstack\b", r"\bbackend\b", r"\bback\s*-?\s*end\b",
        r"\bfrontend\b", r"\bfront\s*-?\s*end\b",
        r"\bagentes?\s+de\s+ia\b", r"\bai\s+engineer\b", r"\bai\s+developer\b",
        r"\bai\s+software\s+engineer\b", r"\bengenheiro[a]?\s+de\s+ia\b",
    )
)

STACKS_INCOMPATIVEIS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"(?<!\w)c\+\+(?!\w)", r"(?<!\w)c#(?!\w)", r"(?<!\w)(?:asp)?\.net\b", r"\bdotnet\b", r"\bphp\b", r"\bruby\b",
        r"\bgolang\b", r"\bgo\b", r"\bflutter\b", r"\bkotlin\b", r"\bswift\b",
        r"\bios\b", r"\bandroid\b", r"\bmobile\b",
    )
)

PADRAO_HIBRIDO = re.compile(r"\b(h[ií]brid[oa]s?|hybrid)\b", re.IGNORECASE)
PADRAO_PRESENCIAL = re.compile(
    r"\b(presencia(?:l|is)|on[\s-]?site|no\s+escrit[oó]rio|in[\s-]*office)\b",
    re.IGNORECASE,
)
PADRAO_EXCECAO_NAO_PRESENCIAL = re.compile(
    r"\b(n[aã]o\s+[eé]\s+(?:modelo\s+|vaga\s+)?(?:presencia(?:l|is)|h[ií]brid[oa]s?)|"
    r"sem\s+(?:modelo\s+|dias?\s+)?(?:presencia(?:l|is)|h[ií]brid[oa]s?)|"
    r"(?:encontros?|eventos?|confraterniza[cç][oõ]es?)\s+presencia(?:l|is)\s+(?:anuais?|anual|semestrais?|opciona(?:l|is)))\b",
    re.IGNORECASE,
)
PADRAO_REMOTO = re.compile(
    r"\b(remota|remoto|remote|home\s*office|teletrabalho|work\s*from\s*home|anywhere)\b",
    re.IGNORECASE,
)
PADRAO_PJ = re.compile(
    r"\b(pj|pessoa\s+jur[ií]dica|contractor|freelancer?|mei|contrato\s+b2b|b2b\s+contractor)\b",
    re.IGNORECASE,
)
PADRAO_PJ_NEGADO = re.compile(
    r"\b(n[aã]o\s+(?:aceitamos|contratamos|trabalhamos|[eé])\s+(?:como\s+|com\s+|regime\s+)?pj|sem\s+pj|"
    r"(?:apenas|somente|exclusiv(?:o|amente))\s+clt|exceto\s+pj)\b",
    re.IGNORECASE,
)
PADRAO_CLT = re.compile(
    r"\b(clt|carteira\s+assinada|celetista|fgts|13[ºo]?\s*sal[aá]rio)\b",
    re.IGNORECASE,
)
PADRAO_JUNIOR = re.compile(r"\b(j[uú]nior|jr\.?|entry\s*-?\s*level)\b", re.IGNORECASE)
PADRAO_PLENO = re.compile(r"\b(pleno|pl(?!\s*/\s*sql)\.?|mid\s*-?\s*level|intermediate)\b", re.IGNORECASE)
PADRAO_INGLES_FLUENTE = re.compile(
    r"\b(ingl[eê]s\s*[:\-]?\s*(?:fluente|avan[cç]ado)|fluent\s+(?:in\s+)?english|"
    r"advanced\s+english|english\s+fluency|c1\s*/\s*c2|(?:ingl[eê]s|english).{0,15}\b(?:c1|c2))\b",
    re.IGNORECASE,
)
PADRAO_MARCADOR_PT = re.compile(
    r"\b(vaga|desenvolvedor|desenvolvedora|engenheiro|engenheira|empresa|requisitos|experi[eê]ncia|"
    r"atuar|trabalhar|contrata[cç][aã]o|remoto|benef[ií]cios|diferencial|conhecimento|habilidades|"
    r"sobre|responsabilidades|atividades|gradua[cç][aã]o|voc[eê]|nosso|nossa|equipe)\b",
    re.IGNORECASE,
)
PADRAO_MARCADOR_EN = re.compile(
    r"\b(we['’]re\s+looking|responsibilities|requirements|qualifications|experience\s+with|"
    r"about\s+the\s+role|what\s+you['’]ll|you\s+will|our\s+team|join\s+us|benefits|headquarters)\b",
    re.IGNORECASE,
)
PADRAO_USO_IA = re.compile(
    r"\b(ia|(?-i:AI)|intelig[eê]ncia\s+artificial|artificial\s+intelligence|llms?|"
    r"openai|gemini|claude|anthropic|groq|ollama|chatgpt|gpt[-\s]?\d*|n8n|"
    r"langchain|langgraph|crewai|dify|hugging\s*face|rag|mcp|deepseek|windsurf|"
    r"cursor\s+(?:ai|ide)|copilot|antigravity|vibe\s*cod(e|ing)|"
    r"prompt\s+engineering|engenharia\s+de\s+prompt|prompts?\s+(?:de\s+)?ia|"
    r"automa[cç][aã]o\s+(?:com|de)\s+ia)\b",
    re.IGNORECASE,
)

BLOQUEIOS_IMIGRACAO: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"relocat(e|ion)\s+to",
        r"must\s+be\s+located\s+in\s+the\s+u\.?s\.?",
        r"us\s+work\s+authorization",
        r"must\s+reside\s+in\s+europe",
        r"eu\s+work\s+permit",
        r"right\s+to\s+work\s+in\s+the\s+uk",
        r"right\s+to\s+work\s+in\s+the\s+us",
    )
)

PADROES_EXCLUSIVOS_TITULO: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bpcd\b",
        r"\belas\s+(?:in|na|em)\s+tech\b",
        r"\bprograma\s+elas\b",
        r"\bwomen\s+(?:in\s+)?tech\b",
        r"\bmulheres\s+(?:na|in)\s+tech\b",
        r"\bvaga\s+feminina\b",
        r"\bpara\s+elas\b",
        r"\b(?:exclusiv[ao]|afirmativ[ao]|somente|apenas)\b.*?\bmulheres\b",
    )
)

PADROES_EXCLUSIVOS_DESCRICAO: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\b(?:vaga|oportunidade)\s+(?:exclusiva|afirmativa)\s+para\s+mulheres\b",
        r"\b(?:vaga|oportunidade)\s+(?:exclusiva|afirmativa)\s+para\s+pessoas?\s+com\s+defici[êe]ncia\b",
        r"\bvagas?\s+(?:exclusivas?|afirmativas?)\s+para\s+pcd\b",
        r"\b(?:exclusiva|somente|apenas)\s+para\s+pcd\b",
        r"\b(?:exclusiva|somente|apenas)\s+para\s+mulheres\b",
        r"\bprograma\s+elas\s+na\s+tech\b",
    )
)


def eh_candidatura_gratuita(vaga: VagaColetada) -> bool:
    """Descarta portais pagos/VIP e o portal Bebee."""
    link = vaga.link.lower()
    if "bebee.com" in link:
        logger.info("[FILTRO BEBEE] Vaga descartada: '%s'", vaga.titulo)
        return False

    texto = f"{link} {vaga.titulo} {vaga.empresa} {vaga.descricao}"
    if any(padrao.search(texto) for padrao in PADROES_PAYWALL):
        logger.info("[FILTRO PAYWALL] Vaga descartada: '%s'", vaga.titulo)
        return False
    return True


PADRAO_EXCECAO_STACK_ALVO = re.compile(
    r"\b(n8n|cobol|mainframe|no\s*-?\s*code|low\s*-?\s*code|vibe\s*cod(e|ing))\b",
    re.IGNORECASE,
)
PADRAO_STACK_COMPATIVEL = re.compile(
    r"\b(typescript|javascript|node\.?js|nestjs|react|python|java(?!\s*script)|sql|postgresql|postgres|"
    r"full\s*stack|fullstack|backend|back\s*-?\s*end|frontend|front\s*-?\s*end|"
    r"software\s+engineer|engenheiro[a]?\s+de\s+software|n8n|no\s*-?\s*code|low\s*-?\s*code|vibe\s*cod(e|ing))\b",
    re.IGNORECASE,
)


def vaga_menciona_ia(vaga: VagaColetada) -> bool:
    """Indica se titulo ou descricao mencionam uso pratico de IA (usado para priorizacao)."""
    return bool(PADRAO_USO_IA.search(f"{vaga.titulo} {vaga.descricao}"))


def eh_cargo_e_nivel_permitido(vaga: VagaColetada) -> bool:
    """Filtra vagas de Dev/Engenheiro de Software Junior (ou Jr/Pleno) compativeis com a stack."""
    titulo = vaga.titulo
    texto = f"{titulo} {vaga.descricao}"

    if any(p.search(titulo) for p in AREAS_EXCLUIDAS):
        return False
    if any(p.search(titulo) for p in SENIORIDADES_ALTAS):
        return False
    if not any(p.search(titulo) for p in TITULOS_DEV_ANALISTA):
        return False

    eh_pleno = bool(PADRAO_PLENO.search(titulo))
    eh_junior = bool(PADRAO_JUNIOR.search(titulo))
    if eh_pleno and not eh_junior:
        return False

    if not (PADRAO_STACK_COMPATIVEL.search(texto) or PADRAO_USO_IA.search(texto)):
        return False

    excecao_stack = bool(PADRAO_EXCECAO_STACK_ALVO.search(texto))
    return not (any(p.search(titulo) for p in STACKS_INCOMPATIVEIS) and not excecao_stack)


def eh_regime_pj_compativel(vaga: VagaColetada) -> bool:
    """Rejeita vagas exclusivamente CLT ou que vedam PJ; aceita PJ, 'CLT ou PJ' ou sem regime informado."""
    texto = f"{vaga.titulo} {vaga.descricao}"
    if PADRAO_PJ_NEGADO.search(texto):
        return False
    return not (PADRAO_CLT.search(texto) and not PADRAO_PJ.search(texto))


def eh_vaga_100_remota(vaga: VagaColetada) -> bool:
    """Permite exclusivamente vagas 100% remotas (bloqueia hibrido e presencial, inclusive RJ)."""
    texto = f"{vaga.titulo} {vaga.empresa} {vaga.localizacao} {vaga.descricao}"
    texto_sem_excecoes = PADRAO_EXCECAO_NAO_PRESENCIAL.sub(" ", texto)
    if PADRAO_HIBRIDO.search(texto_sem_excecoes) or PADRAO_PRESENCIAL.search(texto_sem_excecoes):
        return False
    if any(p.search(texto) for p in BLOQUEIOS_IMIGRACAO):
        return False
    return bool(PADRAO_REMOTO.search(texto))


def eh_vaga_publico_geral(vaga: VagaColetada) -> bool:
    """Descarta apenas vagas explicitamente exclusivas/afirmativas sem falso positivo."""
    if any(p.search(vaga.titulo) for p in PADROES_EXCLUSIVOS_TITULO):
        return False
    return not any(p.search(vaga.descricao) for p in PADROES_EXCLUSIVOS_DESCRICAO)


def eh_vaga_em_portugues(vaga: VagaColetada) -> bool:
    """Rejeita vagas redigidas em ingles ou que exijam ingles fluente/avancado."""
    texto = f"{vaga.titulo} {vaga.descricao}"
    if PADRAO_INGLES_FLUENTE.search(texto):
        return False
    pt_hits = len(PADRAO_MARCADOR_PT.findall(texto))
    en_hits = len(PADRAO_MARCADOR_EN.findall(texto))
    if en_hits >= 2 and pt_hits < 2:
        return False
    return not (en_hits >= 1 and pt_hits == 0)


def vaga_passa_filtros(vaga: VagaColetada) -> bool:
    """Aplica todos os filtros de negocio em sequencia."""
    return (
        eh_cargo_e_nivel_permitido(vaga)
        and eh_vaga_em_portugues(vaga)
        and eh_regime_pj_compativel(vaga)
        and eh_vaga_publico_geral(vaga)
        and eh_candidatura_gratuita(vaga)
        and eh_vaga_100_remota(vaga)
    )

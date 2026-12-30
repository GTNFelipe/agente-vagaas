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
    )
)

SENIORIDADES_ALTAS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bs[eê]nior\b", r"\bsr\.?\b", r"\bsnr\b",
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
        r"\bno\s*-?\s*code\b", r"\blow\s*-?\s*code\b", r"\bvibe\s*code\b",
        r"\bfull\s*stack\b", r"\bfullstack\b", r"\bbackend\b", r"\bback\s*-?\s*end\b",
        r"\bfrontend\b", r"\bfront\s*-?\s*end\b",
    )
)

STACKS_INCOMPATIVEIS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bc\+\+\b", r"\bc#\b", r"\b\.net\b", r"\bdotnet\b", r"\bphp\b", r"\bruby\b",
        r"\bgolang\b", r"\bgo\b", r"\bflutter\b", r"\bkotlin\b", r"\bswift\b",
        r"\bios\b", r"\bandroid\b", r"\bmobile\b",
    )
)

PADRAO_HIBRIDO = re.compile(r"\b(h[ií]brid[oa]|hybrid)\b", re.IGNORECASE)
PADRAO_PRESENCIAL = re.compile(r"\b(presencial|on-site|onsite|no\s+escrit[oó]rio|in\s*office)\b", re.IGNORECASE)
PADRAO_REMOTO = re.compile(
    r"\b(100%\s*remoto|remoto\s*brasil|totalmente\s*remoto|remota|remoto|remote|"
    r"home\s*office|teletrabalho|work\s*from\s*home|anywhere)\b",
    re.IGNORECASE,
)
PADRAO_RJ = re.compile(
    r"\b(rio\s*de\s*janeiro|rj|barra\s*da\s*tijuca|centro\s*-\s*rj|botafogo|niter[oó]i|tijuca|duque\s*de\s*caxias)\b",
    re.IGNORECASE,
)
PADRAO_OUTRA_REGIAO = re.compile(
    r"\b(s[aã]o\s*paulo|sp|barueri|alphaville|campinas|santo\s*andr[eé]|s[aã]o\s*bernardo|"
    r"guarulhos|osasco|sorocaba|belo\s*horizonte|mg|curitiba|pr|porto\s*alegre|rs|"
    r"florian[oó]polis|sc|blumenau|bras[íi]lia|df|salvador|ba|recife|pe|fortaleza|ce|goi[aâ]nia|go)\b",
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


def _detectar_stacks_alvo(texto: str) -> dict[str, bool]:
    return {
        "automacao": bool(re.search(r"\b(n8n|automa[cç][aã]o)\b", texto, re.IGNORECASE)),
        "cobol": bool(re.search(r"\b(cobol|mainframe)\b", texto, re.IGNORECASE)),
        "java": bool(re.search(r"\bjava(?!\s*script)\b", texto, re.IGNORECASE)),
        "python": bool(re.search(r"\bpython\b", texto, re.IGNORECASE)),
        "low_code": bool(re.search(r"\b(no\s*-?\s*code|low\s*-?\s*code|vibe\s*code)\b", texto, re.IGNORECASE)),
        "web": bool(
            re.search(
                r"\b(full\s*stack|fullstack|backend|back\s*-?\s*end|frontend|front\s*-?\s*end|react)\b",
                texto,
                re.IGNORECASE,
            )
        ),
        "analista": bool(re.search(r"\banalista\s+de\s+sistemas\b", texto, re.IGNORECASE)),
    }


def eh_cargo_e_nivel_permitido(vaga: VagaColetada) -> bool:
    """Filtra vagas por area, senioridade e aderencia tecnica basica."""
    titulo = vaga.titulo.lower()
    texto = f"{titulo} {vaga.descricao.lower()}"

    if any(p.search(titulo) for p in AREAS_EXCLUIDAS):
        return False
    if any(p.search(titulo) for p in SENIORIDADES_ALTAS):
        return False
    if not any(p.search(titulo) for p in TITULOS_DEV_ANALISTA):
        return False

    stacks = _detectar_stacks_alvo(texto)
    excecao_stack = stacks["automacao"] or stacks["cobol"] or stacks["low_code"]
    if any(p.search(titulo) for p in STACKS_INCOMPATIVEIS) and not excecao_stack:
        return False

    if not any(stacks.values()):
        return False

    eh_pleno = bool(re.search(r"\b(pleno|pl\.?|mid\s*-?\s*level)\b", titulo, re.IGNORECASE))
    return not (eh_pleno and not (stacks["automacao"] or stacks["low_code"] or stacks["cobol"]))


def eh_vaga_remota_ou_rj(vaga: VagaColetada) -> bool:
    """Permite vagas remotas sem restricao de visto ou presenciais/hibridas no RJ."""
    texto = f"{vaga.titulo} {vaga.empresa} {vaga.localizacao} {vaga.descricao}".lower()
    eh_hibrido = bool(PADRAO_HIBRIDO.search(texto))
    eh_presencial = bool(PADRAO_PRESENCIAL.search(texto))
    eh_remoto = bool(PADRAO_REMOTO.search(texto))
    tem_rj = bool(PADRAO_RJ.search(texto))
    tem_outra_regiao = bool(PADRAO_OUTRA_REGIAO.search(texto))

    if (eh_hibrido or eh_presencial) and not tem_rj:
        return False
    if any(p.search(texto) for p in BLOQUEIOS_IMIGRACAO):
        return False
    if eh_remoto and not (eh_hibrido and tem_outra_regiao):
        return True
    return tem_rj and (eh_hibrido or eh_presencial)


def eh_vaga_publico_geral(vaga: VagaColetada) -> bool:
    """Descarta apenas vagas explicitamente exclusivas/afirmativas sem falso positivo."""
    if any(p.search(vaga.titulo) for p in PADROES_EXCLUSIVOS_TITULO):
        return False
    return not any(p.search(vaga.descricao) for p in PADROES_EXCLUSIVOS_DESCRICAO)


def vaga_passa_filtros(vaga: VagaColetada) -> bool:
    """Aplica todos os filtros de negocio em sequencia."""
    return (
        eh_cargo_e_nivel_permitido(vaga)
        and eh_vaga_publico_geral(vaga)
        and eh_candidatura_gratuita(vaga)
        and eh_vaga_remota_ou_rj(vaga)
    )

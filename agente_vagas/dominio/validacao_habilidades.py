"""Validacao factual unica de habilidades para impedir alucinacoes da IA."""

from __future__ import annotations

from agente_vagas.dominio.modelos import PerfilCandidato

HABILIDADES_ALUCINACAO_BLOQUEADAS: frozenset[str] = frozenset(
    {
        "aws",
        "ec2",
        "s3",
        "lambda",
        "azure",
        "gcp",
        "cypress",
        "playwright",
        "selenium",
        "restassured",
        "angular",
        "vue",
        "react native",
        "kubernetes",
    }
)


def validar_habilidades_factuais(habilidades_brutas: list[str], perfil: PerfilCandidato) -> list[str]:
    """Mantem exclusivamente habilidades que correspondam ao perfil mestre."""
    skills_factuais = perfil.todas_habilidades_factuais()
    alucinacoes_ativas = {
        aluc for aluc in HABILIDADES_ALUCINACAO_BLOQUEADAS if not any(aluc in sf for sf in skills_factuais)
    }

    validadas: list[str] = []
    vistas: set[str] = set()
    for bruto in habilidades_brutas:
        item = bruto.strip()
        item_lower = item.lower()
        if not item or item_lower in vistas:
            continue
        if any(aluc in item_lower for aluc in alucinacoes_ativas):
            continue
        if any(skill in item_lower for skill in skills_factuais):
            validadas.append(item)
            vistas.add(item_lower)
    return validadas


def habilidades_fallback_perfil(perfil: PerfilCandidato, limite: int = 8) -> list[str]:
    """Retorna primeiras habilidades reais do perfil para uso quando a IA nao retorna validas."""
    resultado: list[str] = []
    vistas: set[str] = set()
    for categoria in perfil.habilidades_tecnicas.values():
        for item in categoria:
            limpo = item.strip()
            if limpo and limpo.lower() not in vistas:
                resultado.append(limpo)
                vistas.add(limpo.lower())
                if len(resultado) >= limite:
                    return resultado
    return resultado

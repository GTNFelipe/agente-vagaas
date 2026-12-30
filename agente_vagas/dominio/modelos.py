"""Modelos de dominio, enums e DTOs fortemente tipados do Agente de Vagas."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StatusVaga(StrEnum):
    """Estados canonicos de uma vaga persistida no Supabase."""

    ALERTA_MANUAL = "alerta_manual"
    CANDIDATADO_AUTO = "candidatado_auto"
    SOLICITADA_TELEGRAM = "solicitada_telegram"
    DESCARTADA = "descartada"
    ENCERRADA = "encerrada"

    @property
    def eh_qualificada(self) -> bool:
        """Indica se a vaga foi qualificada e gerou material de candidatura."""
        return self in {
            StatusVaga.ALERTA_MANUAL,
            StatusVaga.CANDIDATADO_AUTO,
            StatusVaga.SOLICITADA_TELEGRAM,
        }


class ContatoCandidato(BaseModel):
    """Dados de contato do candidato."""

    model_config = ConfigDict(extra="ignore")

    email: str = ""
    phone: str = ""
    linkedin: str = ""
    github: str = ""


class ExperienciaProfissional(BaseModel):
    """Registro de experiencia profissional (usado no perfil base e no curriculo filtrado)."""

    model_config = ConfigDict(extra="ignore")

    empresa: str
    cargo: str
    periodo: str
    detalhes: list[str] = Field(default_factory=list)
    tecnologias: list[str] = Field(default_factory=list)


class FormacaoAcademica(BaseModel):
    """Registro de formacao academica."""

    model_config = ConfigDict(extra="ignore")

    curso: str
    instituicao: str
    conclusao: str = ""


class IdiomaCandidato(BaseModel):
    """Idioma e nivel de proficiencia."""

    model_config = ConfigDict(extra="ignore")

    idioma: str
    nivel: str


class PerfilCandidato(BaseModel):
    """Perfil mestre factual do candidato (fonte unica de verdade)."""

    model_config = ConfigDict(extra="ignore")

    nome: str
    cargo_atual: str = ""
    localizacao: str = ""
    contato: ContatoCandidato = Field(default_factory=ContatoCandidato)
    cargos_alvo: list[str] = Field(default_factory=list)
    modalidades_aceitas: list[str] = Field(default_factory=list)
    regimes_aceitos: list[str] = Field(default_factory=list)
    resumo_profissional: str = ""
    habilidades_tecnicas: dict[str, list[str]] = Field(default_factory=dict)
    experiencias: list[ExperienciaProfissional] = Field(default_factory=list)
    formacao: list[FormacaoAcademica] = Field(default_factory=list)
    idiomas: list[IdiomaCandidato] = Field(default_factory=list)
    soft_skills: list[str] = Field(default_factory=list)

    def todas_habilidades_factuais(self) -> set[str]:
        """Retorna conjunto normalizado de todas as competencias reais do perfil."""
        skills: set[str] = set()
        for categoria in self.habilidades_tecnicas.values():
            for item in categoria:
                limpo = item.lower().strip()
                if limpo:
                    skills.add(limpo)
        for experiencia in self.experiencias:
            for tech in experiencia.tecnologias:
                limpo = tech.lower().strip()
                if limpo:
                    skills.add(limpo)
        return skills


class VagaColetada(BaseModel):
    """Vaga coletada por scraper ou enviada diretamente pelo usuario."""

    model_config = ConfigDict(extra="ignore")

    titulo: str
    empresa: str = "Empresa nao informada"
    link: str = ""
    descricao: str = ""
    fonte: str = "Desconhecida"
    localizacao: str = ""
    email_candidatura: str | None = None


class PerguntaEntrevista(BaseModel):
    """Par pergunta/resposta sugerida para preparacao de entrevista."""

    model_config = ConfigDict(extra="ignore")

    pergunta: str
    resposta_sugerida: str = ""


class DossieEntrevista(BaseModel):
    """Estrutura do dossie de preparacao para entrevista."""

    model_config = ConfigDict(extra="ignore")

    pontos_fortes: list[str] = Field(default_factory=list)
    perguntas_provaveis: list[PerguntaEntrevista] = Field(default_factory=list)
    perguntas_para_recrutador: list[str] = Field(default_factory=list)
    pitch_elevador: str = ""


class AnaliseIA(BaseModel):
    """Resultado validado da adaptacao de curriculo feita pela IA."""

    model_config = ConfigDict(extra="ignore")

    match_score: int = Field(ge=0, le=100)
    justificativa_match: str = ""
    empresa_identificada: str = ""
    nome_recrutador: str = ""
    genero_recrutador: Literal["M", "F", "N/A"] = "N/A"
    tecnologia_principal: str = ""
    is_english: bool = False
    resumo_adaptado: str = ""
    habilidades_destacadas: list[str] = Field(default_factory=list)
    experiencias_selecionadas: list[ExperienciaProfissional] = Field(default_factory=list)
    experiencias_traduzidas: list[ExperienciaProfissional] = Field(default_factory=list)
    formacao_traduzida: list[FormacaoAcademica] = Field(default_factory=list)
    cover_letter: str = ""
    dossie_entrevista: DossieEntrevista = Field(default_factory=DossieEntrevista)

    @field_validator("genero_recrutador", mode="before")
    @classmethod
    def _normalizar_genero_recrutador(cls, valor: object) -> Literal["M", "F", "N/A"]:
        if isinstance(valor, str):
            normalizado = valor.strip().upper()
            if normalizado == "M":
                return "M"
            if normalizado == "F":
                return "F"
        return "N/A"


class VagaRegistrada(BaseModel):
    """Representacao de uma vaga persistida no banco de dados."""

    model_config = ConfigDict(extra="ignore")

    id: str
    titulo: str
    empresa: str
    link: str
    descricao: str = ""
    fonte: str = ""
    match_score: int = 0
    justificativa: str = ""
    resumo_adaptado: str = ""
    status: StatusVaga = StatusVaga.ALERTA_MANUAL
    criado_em: datetime | None = None


class ResumoVarredura(BaseModel):
    """Consolidado numerico de uma execucao de varredura."""

    vagas_coletadas: int = 0
    vagas_novas_processadas: int = 0
    vagas_duplicadas: int = 0
    vagas_encerradas: int = 0
    vagas_descartadas_score: int = 0
    vagas_auto_applied: int = 0
    origem_manual: bool = False


class CotaSerpApi(BaseModel):
    """Status consolidado da cota mensal e diaria da SerpAPI."""

    usadas: int = 0
    restantes: int = 0
    limite: int = 0
    limite_diario: int = 0
    dias_restantes: int = 1
    renovacao: str = "N/A"
    chaves_ativas: int = 0


class MetricasGerais(BaseModel):
    """Metricas agregadas retornadas diretamente pelo PostgreSQL."""

    total_analisadas: int = 0
    total_qualificadas: int = 0
    total_auto_applies: int = 0
    total_alertas_manuais: int = 0
    total_descartadas: int = 0
    total_encerradas: int = 0
    media_score: float = 0.0

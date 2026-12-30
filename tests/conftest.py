"""Fixtures compartilhadas e repositorios InMemory exclusivos para testes."""

from __future__ import annotations

import socket
from datetime import date, datetime

import pytest
from pydantic_settings import SettingsConfigDict

from agente_vagas.core.config import ConfiguracoesApp
from agente_vagas.core.datas import agora_utc
from agente_vagas.core.seguranca import normalizar_texto, normalizar_url
from agente_vagas.dominio.modelos import (
    AnaliseIA,
    ContatoCandidato,
    DossieEntrevista,
    ExperienciaProfissional,
    FormacaoAcademica,
    IdiomaCandidato,
    MetricasGerais,
    PerfilCandidato,
    PerguntaEntrevista,
    StatusVaga,
    VagaColetada,
    VagaRegistrada,
)


class ConfiguracoesTeste(ConfiguracoesApp):
    """Configuracao isolada de testes que ignora arquivo `.env` local."""

    model_config = SettingsConfigDict(env_file=None, extra="ignore", case_sensitive=False)


def dns_publico_fake(*_args: object, **_kwargs: object) -> list[tuple[object, ...]]:
    """Fake tipado de `socket.getaddrinfo` retornando IP publico."""
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]


def dns_privado_fake(*_args: object, **_kwargs: object) -> list[tuple[object, ...]]:
    """Fake tipado de `socket.getaddrinfo` retornando IP de loopback."""
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))]


class InMemoryRepositorioVagas:
    """Adapter em memoria para testar casos de uso e bot sem tocar o Supabase."""

    def __init__(self) -> None:
        self.vagas: dict[str, VagaRegistrada] = {}
        self.curriculos: dict[str, AnaliseIA] = {}
        self._seq = 0

    def _encontrar_id(self, link: str | None, titulo: str, empresa: str) -> str | None:
        link_norm = normalizar_url(link)
        titulo_norm = normalizar_texto(titulo)
        empresa_norm = normalizar_texto(empresa)
        for vaga_id, v in self.vagas.items():
            if link_norm and normalizar_url(v.link) == link_norm:
                return vaga_id
            if (
                titulo_norm
                and empresa_norm
                and normalizar_texto(v.titulo) == titulo_norm
                and normalizar_texto(v.empresa) == empresa_norm
            ):
                return vaga_id
        return None

    def vaga_ja_existe(self, link: str | None, titulo: str, empresa: str) -> bool:
        return self._encontrar_id(link, titulo, empresa) is not None

    def vaga_ja_candidatada(self, link: str | None, titulo: str, empresa: str) -> bool:
        existente_id = self._encontrar_id(link, titulo, empresa)
        if existente_id is None:
            return False
        return self.vagas[existente_id].status == StatusVaga.CANDIDATADO_AUTO

    def registrar_vaga(
        self,
        vaga: VagaColetada,
        analise: AnaliseIA | None,
        status: StatusVaga,
        nome_arquivo_pdf: str | None = None,
    ) -> str:
        existente_id = self._encontrar_id(vaga.link, vaga.titulo, vaga.empresa)
        if existente_id is not None:
            atual = self.vagas[existente_id]
            novo_status = status
            if atual.status == StatusVaga.CANDIDATADO_AUTO:
                novo_status = atual.status
            elif status == StatusVaga.CANDIDATADO_AUTO:
                novo_status = status
            elif atual.status in {StatusVaga.ALERTA_MANUAL, StatusVaga.SOLICITADA_TELEGRAM} and status in {
                StatusVaga.DESCARTADA,
                StatusVaga.ENCERRADA,
            }:
                novo_status = atual.status

            novo_score = max(atual.match_score, analise.match_score if analise else 0)
            nova_justificativa = (
                analise.justificativa_match if analise and analise.justificativa_match else atual.justificativa
            )
            novo_resumo = (
                analise.resumo_adaptado if analise and analise.resumo_adaptado else atual.resumo_adaptado
            )
            self.vagas[existente_id] = atual.model_copy(
                update={
                    "match_score": novo_score,
                    "justificativa": nova_justificativa,
                    "resumo_adaptado": novo_resumo,
                    "status": novo_status,
                }
            )
            if analise and nome_arquivo_pdf and existente_id not in self.curriculos:
                self.curriculos[existente_id] = analise
            return existente_id

        self._seq += 1
        vaga_id = f"uuid-{self._seq}"
        self.vagas[vaga_id] = VagaRegistrada(
            id=vaga_id,
            titulo=vaga.titulo,
            empresa=vaga.empresa,
            link=vaga.link,
            descricao=vaga.descricao,
            fonte=vaga.fonte,
            match_score=analise.match_score if analise else 0,
            justificativa=analise.justificativa_match if analise else "",
            resumo_adaptado=analise.resumo_adaptado if analise else "",
            status=status,
            criado_em=agora_utc(),
        )
        if analise and nome_arquivo_pdf:
            self.curriculos[vaga_id] = analise
        return vaga_id

    def obter_metricas(self, desde_utc: datetime | None = None) -> MetricasGerais:
        selecionadas = [
            v
            for v in self.vagas.values()
            if desde_utc is None or (v.criado_em is not None and v.criado_em >= desde_utc)
        ]
        scores = [v.match_score for v in selecionadas if v.match_score > 0]
        return MetricasGerais(
            total_analisadas=len(selecionadas),
            total_qualificadas=sum(1 for v in selecionadas if v.status.eh_qualificada),
            total_auto_applies=sum(1 for v in selecionadas if v.status == StatusVaga.CANDIDATADO_AUTO),
            total_alertas_manuais=sum(1 for v in selecionadas if v.status == StatusVaga.ALERTA_MANUAL),
            total_descartadas=sum(1 for v in selecionadas if v.status == StatusVaga.DESCARTADA),
            total_encerradas=sum(1 for v in selecionadas if v.status == StatusVaga.ENCERRADA),
            media_score=round(sum(scores) / len(scores), 1) if scores else 0.0,
        )

    def listar_vagas_qualificadas(self, limite: int = 5, offset: int = 0) -> list[VagaRegistrada]:
        qualificadas = [v for v in self.vagas.values() if v.status.eh_qualificada]
        qualificadas.reverse()
        return qualificadas[offset : offset + limite]

    def listar_vagas_recentes(self, desde_utc: datetime, limite: int = 20) -> list[VagaRegistrada]:
        recentes = [v for v in self.vagas.values() if v.criado_em is not None and v.criado_em >= desde_utc]
        recentes.reverse()
        return recentes[:limite]

    def obter_analise_curriculo(self, vaga_id: str) -> AnaliseIA | None:
        return self.curriculos.get(vaga_id)


class InMemoryRepositorioCotaSerpApi:
    """Adapter em memoria para testar cota diaria SerpAPI."""

    def __init__(self) -> None:
        self.contadores: dict[date, int] = {}

    def obter_buscas_no_dia(self, data_ref: date) -> int:
        return self.contadores.get(data_ref, 0)

    def registrar_busca_no_dia(self, data_ref: date) -> int:
        novo = self.contadores.get(data_ref, 0) + 1
        self.contadores[data_ref] = novo
        return novo


class ProvedorIAFake:
    """Provedor deterministico para testes unitarios sem chamadas externas."""

    def __init__(
        self,
        *,
        nome: str = "FakeIA",
        modelo: str = "fake-1",
        resposta_texto: str = "Resposta <b>segura</b>",
        resposta_json: str = "{}",
        resposta_ocr: str = "Vaga Desenvolvedor Python Junior Remoto",
        suporta_visao: bool = True,
        erro: Exception | None = None,
    ) -> None:
        self._nome = nome
        self._modelo = modelo
        self._resposta_texto = resposta_texto
        self._resposta_json = resposta_json
        self._resposta_ocr = resposta_ocr
        self._suporta_visao = suporta_visao
        self._erro = erro

    @property
    def nome(self) -> str:
        return self._nome

    @property
    def modelo(self) -> str:
        return self._modelo

    @property
    def suporta_visao(self) -> bool:
        return self._suporta_visao

    def gerar_texto(
        self,
        prompt_sistema: str,
        prompt_usuario: str,
        temperatura: float = 0.7,
        max_tokens: int = 600,
    ) -> str:
        if self._erro:
            raise self._erro
        return self._resposta_texto

    def gerar_json(self, prompt_usuario: str, temperatura: float = 0.1) -> str:
        if self._erro:
            raise self._erro
        return self._resposta_json

    def extrair_texto_imagem(self, imagem_base64: str, mime_type: str, prompt: str) -> str:
        if self._erro:
            raise self._erro
        return self._resposta_ocr


@pytest.fixture
def perfil_fixture() -> PerfilCandidato:
    return PerfilCandidato(
        nome="Felipe Teste",
        cargo_atual="Software Engineer",
        localizacao="Rio de Janeiro, RJ",
        contato=ContatoCandidato(
            email="felipe@example.com",
            phone="21999999999",
            linkedin="https://linkedin.com/in/felipe",
            github="https://github.com/felipe",
        ),
        cargos_alvo=[
            "Desenvolvedor Full Stack Junior (React / Node.js / TypeScript)",
            "Desenvolvedor Backend Junior (NestJS / TypeScript)",
        ],
        modalidades_aceitas=["100% Remoto"],
        regimes_aceitos=["PJ"],
        resumo_profissional="Engenheiro de Software com foco em full-stack e backend.",
        habilidades_tecnicas={
            "linguagens": ["TypeScript", "Python", "SQL"],
            "frameworks": ["React", "NestJS", "Vitest"],
            "bancos": ["PostgreSQL", "Supabase"],
        },
        experiencias=[
            ExperienciaProfissional(
                empresa="FIRJAN SENAI",
                cargo="Bolsista Backend",
                periodo="09/2026 - Atual",
                detalhes=["APIs REST com NestJS", "Banco PostgreSQL", "Docker Alpine", "Testes Vitest"],
                tecnologias=["NestJS", "TypeScript", "PostgreSQL", "Docker", "Vitest"],
            ),
            ExperienciaProfissional(
                empresa="Go Tech",
                cargo="Dev Full Stack Junior",
                periodo="10/2026 - Atual",
                detalhes=["React 19 e TypeScript", "Supabase RLS", "Testes unitarios"],
                tecnologias=["React", "TypeScript", "Supabase"],
            ),
        ],
        formacao=[FormacaoAcademica(curso="Engenharia de Software", instituicao="Instituicao X", conclusao="2026")],
        idiomas=[IdiomaCandidato(idioma="Portugues", nivel="Nativo")],
    )


@pytest.fixture
def vaga_fixture() -> VagaColetada:
    return VagaColetada(
        titulo="Desenvolvedor Full Stack Junior",
        empresa="Startup Alpha",
        link="https://exemplo.com/vagas/123?utm_source=linkedin",
        descricao=(
            "Vaga PJ 100% remota para trabalhar com React, TypeScript, NestJS, PostgreSQL e IA Generativa. "
            "Envie CV para rh@alpha.com"
        ),
        fonte="LinkedIn Public",
        localizacao="Remoto",
    )


@pytest.fixture
def analise_fixture() -> AnaliseIA:
    return AnaliseIA(
        match_score=92,
        justificativa_match="Forte aderencia em React, TypeScript e PostgreSQL.",
        empresa_identificada="Startup Alpha",
        nome_recrutador="Ana",
        genero_recrutador="F",
        tecnologia_principal="Full Stack",
        resumo_adaptado="Desenvolvedor full-stack com React 19, TypeScript e PostgreSQL.",
        habilidades_destacadas=["React", "TypeScript", "PostgreSQL"],
        experiencias_selecionadas=[
            ExperienciaProfissional(
                empresa="Go Tech",
                cargo="Dev Full Stack Junior",
                periodo="10/2026 - Atual",
                detalhes=["React 19 e TypeScript", "Supabase RLS"],
            )
        ],
        cover_letter="Ola equipe,\nTenho interesse na vaga.\n<script>alert(1)</script>",
        dossie_entrevista=DossieEntrevista(
            pontos_fortes=["React 19", "PostgreSQL"],
            perguntas_provaveis=[PerguntaEntrevista(pergunta="Fale sobre React", resposta_sugerida="Usei no ERP.")],
            perguntas_para_recrutador=["Qual a stack?"],
            pitch_elevador="Desenvolvedor focado em resultados.",
        ),
    )

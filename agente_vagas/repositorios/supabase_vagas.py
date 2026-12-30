"""Implementacao Supabase de RepositorioVagas (PostgreSQL como fonte unica de verdade)."""

from __future__ import annotations

from datetime import datetime

from agente_vagas.core.seguranca import normalizar_texto, normalizar_url
from agente_vagas.dominio.modelos import (
    AnaliseIA,
    MetricasGerais,
    StatusVaga,
    VagaColetada,
    VagaRegistrada,
)
from agente_vagas.repositorios.supabase_client import ClienteSupabaseProtocol

STATUS_QUALIFICADOS: list[str] = [
    StatusVaga.ALERTA_MANUAL.value,
    StatusVaga.CANDIDATADO_AUTO.value,
    StatusVaga.SOLICITADA_TELEGRAM.value,
]

COLUNAS_VAGA = (
    "id,titulo,empresa,link,descricao,fonte,match_score,justificativa,resumo_adaptado,status,criado_em"
)


def _extrair_lista_dicts(data: object) -> list[dict[str, object]]:
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


class SupabaseRepositorioVagas:
    """Acesso a vagas, curriculos e dossies via PostgREST e RPCs transacionais."""

    def __init__(self, cliente: ClienteSupabaseProtocol) -> None:
        self._cliente = cliente

    def vaga_ja_existe(self, link: str | None, titulo: str, empresa: str) -> bool:
        """Verifica duplicidade por link normalizado OU par composto (titulo, empresa)."""
        return self._existe_vaga(link, titulo, empresa, apenas_candidatada=False)

    def vaga_ja_candidatada(self, link: str | None, titulo: str, empresa: str) -> bool:
        """Verifica se a vaga ja foi enviada automaticamente por e-mail."""
        return self._existe_vaga(link, titulo, empresa, apenas_candidatada=True)

    def _existe_vaga(
        self,
        link: str | None,
        titulo: str,
        empresa: str,
        *,
        apenas_candidatada: bool,
    ) -> bool:
        link_norm = normalizar_url(link)
        if link_norm:
            consulta_link = self._cliente.table("vagas").select("id").eq("link_normalizado", link_norm)
            if apenas_candidatada:
                consulta_link = consulta_link.eq("status", StatusVaga.CANDIDATADO_AUTO.value)
            if _extrair_lista_dicts(consulta_link.limit(1).execute().data):
                return True

        titulo_norm = normalizar_texto(titulo)
        empresa_norm = normalizar_texto(empresa)
        if titulo_norm and empresa_norm:
            consulta_par = (
                self._cliente.table("vagas")
                .select("id")
                .eq("titulo_normalizado", titulo_norm)
                .eq("empresa_normalizada", empresa_norm)
            )
            if apenas_candidatada:
                consulta_par = consulta_par.eq("status", StatusVaga.CANDIDATADO_AUTO.value)
            if _extrair_lista_dicts(consulta_par.limit(1).execute().data):
                return True

        return False

    def registrar_vaga(
        self,
        vaga: VagaColetada,
        analise: AnaliseIA | None,
        status: StatusVaga,
        nome_arquivo_pdf: str | None = None,
    ) -> str:
        """Registra atomicamente vaga, curriculo e dossie via RPC transacional."""
        empresa_limpa = vaga.empresa.strip() or "Empresa nao informada"
        params: dict[str, object] = {
            "p_titulo": vaga.titulo.strip(),
            "p_titulo_normalizado": normalizar_texto(vaga.titulo),
            "p_empresa": empresa_limpa,
            "p_empresa_normalizada": normalizar_texto(empresa_limpa),
            "p_link": vaga.link.strip(),
            "p_link_normalizado": normalizar_url(vaga.link),
            "p_descricao": vaga.descricao,
            "p_fonte": vaga.fonte,
            "p_match_score": analise.match_score if analise else 0,
            "p_justificativa": analise.justificativa_match if analise else "",
            "p_resumo_adaptado": analise.resumo_adaptado if analise else "",
            "p_status": status.value,
            "p_nome_arquivo_pdf": nome_arquivo_pdf,
            "p_conteudo_curriculo": (
                analise.model_dump(mode="json") if analise and nome_arquivo_pdf else None
            ),
            "p_conteudo_dossie": (
                analise.dossie_entrevista.model_dump(mode="json")
                if analise and status.eh_qualificada
                else None
            ),
        }
        resposta = self._cliente.rpc("registrar_vaga_completa", params).execute()
        if isinstance(resposta.data, str) and resposta.data:
            return resposta.data
        raise RuntimeError("RPC 'registrar_vaga_completa' nao retornou o UUID da vaga.")

    def obter_metricas(self, desde_utc: datetime | None = None) -> MetricasGerais:
        """Obtem metricas agregadas diretamente no PostgreSQL via RPC."""
        params: dict[str, object] = {"p_desde": desde_utc.isoformat() if desde_utc else None}
        resposta = self._cliente.rpc("obter_metricas_vagas", params).execute()
        linhas = _extrair_lista_dicts(resposta.data)
        if not linhas:
            return MetricasGerais()
        return MetricasGerais.model_validate(linhas[0])

    def listar_vagas_qualificadas(self, limite: int = 5, offset: int = 0) -> list[VagaRegistrada]:
        """Lista vagas qualificadas com paginacao real."""
        limite_seguro = max(1, limite)
        offset_seguro = max(0, offset)
        resposta = (
            self._cliente.table("vagas")
            .select(COLUNAS_VAGA)
            .in_("status", STATUS_QUALIFICADOS)
            .order("criado_em", desc=True)
            .range(offset_seguro, offset_seguro + limite_seguro - 1)
            .execute()
        )
        return [self._mapear_vaga(item) for item in _extrair_lista_dicts(resposta.data)]

    def listar_vagas_recentes(self, desde_utc: datetime, limite: int = 20) -> list[VagaRegistrada]:
        """Lista vagas analisadas desde o timestamp UTC informado."""
        resposta = (
            self._cliente.table("vagas")
            .select(COLUNAS_VAGA)
            .gte("criado_em", desde_utc.isoformat())
            .order("criado_em", desc=True)
            .limit(max(1, limite))
            .execute()
        )
        return [self._mapear_vaga(item) for item in _extrair_lista_dicts(resposta.data)]

    def obter_analise_curriculo(self, vaga_id: str) -> AnaliseIA | None:
        """Busca a analise de curriculo mais recente salva para a vaga."""
        resposta = (
            self._cliente.table("curriculos_gerados")
            .select("conteudo_json")
            .eq("vaga_id", vaga_id)
            .order("criado_em", desc=True)
            .limit(1)
            .execute()
        )
        linhas = _extrair_lista_dicts(resposta.data)
        if not linhas:
            return None
        conteudo = linhas[0].get("conteudo_json")
        if not isinstance(conteudo, dict):
            return None
        return AnaliseIA.model_validate(conteudo)

    @staticmethod
    def _mapear_vaga(linha: dict[str, object]) -> VagaRegistrada:
        return VagaRegistrada.model_validate(
            {
                **linha,
                "link": linha.get("link") or "",
                "descricao": linha.get("descricao") or "",
                "fonte": linha.get("fonte") or "",
                "justificativa": linha.get("justificativa") or "",
                "resumo_adaptado": linha.get("resumo_adaptado") or "",
            }
        )

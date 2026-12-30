"""Heuristicas puras de parsing para mensagens e comandos recebidos do Telegram."""

from __future__ import annotations

from collections.abc import Mapping

from agente_vagas.core.constantes import (
    MAX_ITENS_HISTORICO_POR_CONSULTA,
    TAMANHO_PAGINA_HISTORICO_PADRAO,
)

DOMINIOS_VAGAS: tuple[str, ...] = (
    "linkedin.com", "lnkd.in", "gupy.io", "greenhouse.io", "lever.co",
    "vagas.com", "indeed.com", "catho.com", "infojobs.com", "glassdoor.com",
    "trampos.co", "programathor.com", "workana.com", "remotar.com",
    "remotamente.com.br", "kenoby.com",
)

PALAVRAS_CHAVE_VAGA: tuple[str, ...] = (
    "vaga", "requisitos", "experiência", "experiencia", "habilidades", "salário",
    "salario", "benefícios", "beneficios", "contratação", "contratacao",
    "requirements", "experience", "sênior", "senior", "pleno", "junior", "júnior",
    "clt", "pj", "responsabilidades", "qualificações", "qualificacoes", "atividades",
    "candidatar", "job", "developer", "desenvolvedor", "desenvolvedora", "engenheiro",
    "engenheira", "analista", "full stack", "fullstack", "backend", "frontend",
    "estamos buscando", "oportunidade",
)


def eh_conteudo_vaga(texto: str, url: str = "") -> bool:
    """Identifica se o link ou texto recebido parece ser uma vaga de emprego."""
    if url and any(dom in url.lower() for dom in DOMINIOS_VAGAS):
        return True
    texto_lower = texto.lower()
    return sum(1 for kw in PALAVRAS_CHAVE_VAGA if kw in texto_lower) >= 2


def extrair_titulo_e_empresa(texto_vaga: str) -> tuple[str, str]:
    """Extrai titulo e empresa de cabecalhos comuns em descricoes de vaga."""
    titulo = "Vaga Solicitada via Telegram"
    empresa = "Empresa via Telegram"
    linhas = [linha.strip() for linha in texto_vaga.split("\n") if linha.strip()]
    for linha in linhas[:15]:
        lower = linha.lower()
        if lower.startswith(("vaga:", "cargo:", "título:", "titulo:")):
            titulo = linha.split(":", 1)[1].strip() or titulo
        elif lower.startswith("empresa:"):
            empresa = linha.split(":", 1)[1].strip() or empresa
    if titulo == "Vaga Solicitada via Telegram":
        for linha in linhas[:8]:
            if linha.startswith(("[", "🔗")):
                continue
            if 5 <= len(linha) <= 75 and not linha.lower().startswith(("descriç", "agree", "sign in", "skip to")):
                titulo = linha
                break
    return titulo, empresa


def extrair_chat_id(mensagem: Mapping[str, object]) -> str:
    """Extrai o chat_id de uma mensagem do Telegram."""
    chat = mensagem.get("chat")
    if not isinstance(chat, dict):
        return ""
    chat_id = chat.get("id")
    return str(chat_id).strip() if chat_id is not None else ""


def extrair_file_id_maior_foto(foto_obj: object) -> str | None:
    """Retorna o file_id da foto de maior resolucao, se presente."""
    if not isinstance(foto_obj, list) or not foto_obj:
        return None
    ultima = foto_obj[-1]
    if not isinstance(ultima, dict):
        return None
    file_id = ultima.get("file_id")
    return str(file_id) if isinstance(file_id, str) and file_id else None


def parsear_limite_historico(arg: str) -> int:
    """Converte argumento de /historico para limite seguro entre 1 e o teto."""
    if not arg.isdigit():
        return TAMANHO_PAGINA_HISTORICO_PADRAO
    return max(1, min(int(arg), MAX_ITENS_HISTORICO_POR_CONSULTA))

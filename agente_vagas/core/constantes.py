"""Constantes de negocio e limites operacionais do sistema."""

SCORE_MINIMO_QUALIFICACAO = 80
DELAY_ENTRE_VAGAS_SEGUNDOS = 3.0
LIMITE_CARACTERES_DESCRICAO_IA = 4000
MAX_TENTATIVAS_IA = 3
ESPERA_BASE_RETRY_IA_SEGUNDOS = 15.0
MAX_EXPERIENCIAS_SELECIONADAS = 4
MAX_DETALHES_POR_EXPERIENCIA = 5

PORTA_TRAVA_BOT_PADRAO = 47891
INTERVALO_HEARTBEAT_SEGUNDOS = 60
INTERVALO_INATIVIDADE_PING_SEGUNDOS = 120
INTERVALO_KEEPALIVE_SEGUNDOS = 300
TIMEOUT_LONG_POLLING_SEGUNDOS = 15

TAMANHO_PAGINA_HISTORICO_PADRAO = 5
MAX_ITENS_HISTORICO_POR_CONSULTA = 10

TIMEOUT_HTTP_PADRAO = 12.0
TIMEOUT_HTTP_VALIDACAO_VAGA = 8.0
TIMEOUT_SMTP_SEGUNDOS = 15
TIMEOUT_API_GEMINI_SEGUNDOS = 45.0
TIMEOUT_API_GROQ_SEGUNDOS = 20.0
MAX_REDIRECTS_SEGUROS = 5

PERIODICIDADE_VARREDURA_DESCRICAO = "3x ao dia (08h, 14h e 20h BRT)"
SERPAPI_LIMITE_PADRAO = 100

MODELOS_GEMINI_PADRAO: tuple[str, ...] = (
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
)

MODELOS_GROQ_PADRAO: tuple[str, ...] = (
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
)

REPOSITORIOS_GITHUB_ALVO: tuple[str, ...] = (
    "backend-br/vagas",
    "frontendbr/vagas",
    "react-brasil/vagas",
    "soujava/vagas-java",
)

URLS_RSS_PADRAO: tuple[str, ...] = (
    "https://weworkremotely.com/categories/remote-programming-jobs.rss",
    "https://weworkremotely.com/categories/remote-full-stack-programming-jobs.rss",
    "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss",
    "https://weworkremotely.com/categories/remote-front-end-programming-jobs.rss",
)

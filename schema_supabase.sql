-- ==============================================================================
-- SCHEMA NORMALIZADO v2 - AGENTE DE VAGAS (SUPABASE / POSTGRESQL)
-- Execute no SQL Editor do painel Supabase: https://supabase.com/dashboard
-- ==============================================================================
-- ATENCAO: A secao de RESET abaixo apaga o historico antigo conforme decidido
-- para recriar o banco normalizado do zero. Faca backup se quiser preservar.
-- ==============================================================================

-- ------------------------------------------------------------------------------
-- 1. RESET LIMPO (Remova ou comente se estiver apenas criando pela primeira vez)
-- ------------------------------------------------------------------------------
DROP FUNCTION IF EXISTS public.registrar_vaga_completa(
    TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, SMALLINT, TEXT, TEXT,
    public.status_vaga_enum, TEXT, JSONB, JSONB
);
DROP FUNCTION IF EXISTS public.incrementar_cota_serpapi(DATE);
DROP FUNCTION IF EXISTS public.obter_metricas_vagas(TIMESTAMPTZ);

DROP TABLE IF EXISTS public.dossies_entrevista CASCADE;
DROP TABLE IF EXISTS public.prep_dossies CASCADE;
DROP TABLE IF EXISTS public.curriculos_gerados CASCADE;
DROP TABLE IF EXISTS public.vagas_processadas CASCADE;
DROP TABLE IF EXISTS public.cota_serpapi_diaria CASCADE;
DROP TABLE IF EXISTS public.vagas CASCADE;

DROP TYPE IF EXISTS public.status_vaga_enum CASCADE;

-- ------------------------------------------------------------------------------
-- 2. EXTENSOES E ENUM DE STATUS
-- ------------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TYPE public.status_vaga_enum AS ENUM (
    'alerta_manual',
    'candidatado_auto',
    'solicitada_telegram',
    'descartada',
    'encerrada'
);

-- ------------------------------------------------------------------------------
-- 3. TABELA PRINCIPAL: vagas (Fonte unica de verdade de todas as vagas)
-- ------------------------------------------------------------------------------
CREATE TABLE public.vagas (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    titulo TEXT NOT NULL,
    titulo_normalizado TEXT NOT NULL,
    empresa TEXT NOT NULL DEFAULT 'Empresa nao informada',
    empresa_normalizada TEXT NOT NULL,
    link TEXT,
    link_normalizado TEXT,
    descricao TEXT NOT NULL DEFAULT '',
    fonte TEXT NOT NULL DEFAULT 'desconhecida',
    match_score SMALLINT NOT NULL DEFAULT 0 CHECK (match_score BETWEEN 0 AND 100),
    justificativa TEXT NOT NULL DEFAULT '',
    resumo_adaptado TEXT NOT NULL DEFAULT '',
    status public.status_vaga_enum NOT NULL DEFAULT 'alerta_manual',
    criado_em TIMESTAMPTZ(3) NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX uq_vagas_link_normalizado
    ON public.vagas (link_normalizado)
    WHERE link_normalizado IS NOT NULL AND link_normalizado <> '';

CREATE UNIQUE INDEX uq_vagas_titulo_empresa
    ON public.vagas (titulo_normalizado, empresa_normalizada);

CREATE INDEX idx_vagas_criado_em ON public.vagas (criado_em DESC);
CREATE INDEX idx_vagas_status ON public.vagas (status);

-- ------------------------------------------------------------------------------
-- 4. TABELA: curriculos_gerados
-- ------------------------------------------------------------------------------
CREATE TABLE public.curriculos_gerados (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    vaga_id UUID NOT NULL REFERENCES public.vagas(id) ON DELETE CASCADE,
    nome_arquivo TEXT NOT NULL,
    conteudo_json JSONB NOT NULL,
    criado_em TIMESTAMPTZ(3) NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_curriculos_vaga_id ON public.curriculos_gerados (vaga_id);

-- ------------------------------------------------------------------------------
-- 5. TABELA: dossies_entrevista
-- ------------------------------------------------------------------------------
CREATE TABLE public.dossies_entrevista (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    vaga_id UUID NOT NULL REFERENCES public.vagas(id) ON DELETE CASCADE,
    resumo_empresa TEXT NOT NULL DEFAULT '',
    conteudo_json JSONB NOT NULL,
    criado_em TIMESTAMPTZ(3) NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_dossies_vaga_id ON public.dossies_entrevista (vaga_id);

-- ------------------------------------------------------------------------------
-- 6. TABELA: cota_serpapi_diaria (Substitui serpapi_daily_tracker.json)
-- ------------------------------------------------------------------------------
CREATE TABLE public.cota_serpapi_diaria (
    data_referencia DATE PRIMARY KEY,
    buscas_executadas INT NOT NULL DEFAULT 0 CHECK (buscas_executadas >= 0),
    atualizado_em TIMESTAMPTZ(3) NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------------------------
-- 7. FUNCAO RPC: escrita atomica e concorrente em vagas + curriculos + dossies
-- ------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.registrar_vaga_completa(
    p_titulo TEXT,
    p_titulo_normalizado TEXT,
    p_empresa TEXT,
    p_empresa_normalizada TEXT,
    p_link TEXT,
    p_link_normalizado TEXT,
    p_descricao TEXT,
    p_fonte TEXT,
    p_match_score SMALLINT,
    p_justificativa TEXT,
    p_resumo_adaptado TEXT,
    p_status public.status_vaga_enum,
    p_nome_arquivo_pdf TEXT DEFAULT NULL,
    p_conteudo_curriculo JSONB DEFAULT NULL,
    p_conteudo_dossie JSONB DEFAULT NULL
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_vaga_id UUID;
BEGIN
    -- Insercao idempotente segura sob concorrencia (cron vs Telegram)
    INSERT INTO public.vagas (
        titulo, titulo_normalizado, empresa, empresa_normalizada,
        link, link_normalizado, descricao, fonte,
        match_score, justificativa, resumo_adaptado, status
    )
    VALUES (
        p_titulo, p_titulo_normalizado, p_empresa, p_empresa_normalizada,
        NULLIF(p_link, ''), NULLIF(p_link_normalizado, ''),
        COALESCE(p_descricao, ''), COALESCE(p_fonte, 'desconhecida'),
        COALESCE(p_match_score, 0), COALESCE(p_justificativa, ''),
        COALESCE(p_resumo_adaptado, ''), p_status
    )
    ON CONFLICT DO NOTHING
    RETURNING id INTO v_vaga_id;

    -- Se houve conflito, localiza o registro existente por link normalizado ou par (titulo, empresa)
    IF v_vaga_id IS NULL AND p_link_normalizado IS NOT NULL AND p_link_normalizado <> '' THEN
        SELECT id INTO v_vaga_id
        FROM public.vagas
        WHERE link_normalizado = p_link_normalizado
        LIMIT 1;
    END IF;

    IF v_vaga_id IS NULL THEN
        SELECT id INTO v_vaga_id
        FROM public.vagas
        WHERE titulo_normalizado = p_titulo_normalizado
          AND empresa_normalizada = p_empresa_normalizada
        LIMIT 1;
    END IF;

    -- Nunca regride status terminal 'candidatado_auto' nem rebaixa vaga qualificada para descartada/encerrada
    UPDATE public.vagas
    SET match_score = GREATEST(match_score, COALESCE(p_match_score, 0)),
        justificativa = CASE WHEN COALESCE(p_justificativa, '') <> '' THEN p_justificativa ELSE justificativa END,
        resumo_adaptado = CASE WHEN COALESCE(p_resumo_adaptado, '') <> '' THEN p_resumo_adaptado ELSE resumo_adaptado END,
        status = CASE
            WHEN status = 'candidatado_auto' THEN status
            WHEN p_status = 'candidatado_auto' THEN p_status
            WHEN status IN ('alerta_manual', 'solicitada_telegram') AND p_status IN ('descartada', 'encerrada') THEN status
            ELSE p_status
        END
    WHERE id = v_vaga_id;

    IF p_conteudo_curriculo IS NOT NULL AND p_nome_arquivo_pdf IS NOT NULL THEN
        IF NOT EXISTS (SELECT 1 FROM public.curriculos_gerados WHERE vaga_id = v_vaga_id) THEN
            INSERT INTO public.curriculos_gerados (vaga_id, nome_arquivo, conteudo_json)
            VALUES (v_vaga_id, p_nome_arquivo_pdf, p_conteudo_curriculo);
        END IF;
    END IF;

    IF p_conteudo_dossie IS NOT NULL THEN
        IF NOT EXISTS (SELECT 1 FROM public.dossies_entrevista WHERE vaga_id = v_vaga_id) THEN
            INSERT INTO public.dossies_entrevista (vaga_id, resumo_empresa, conteudo_json)
            VALUES (v_vaga_id, '', p_conteudo_dossie);
        END IF;
    END IF;

    RETURN v_vaga_id;
END;
$$;

-- ------------------------------------------------------------------------------
-- 8. FUNCAO RPC: incremento atomico de cota diaria SerpAPI
-- ------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.incrementar_cota_serpapi(p_data DATE)
RETURNS INT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_total INT;
BEGIN
    INSERT INTO public.cota_serpapi_diaria (data_referencia, buscas_executadas, atualizado_em)
    VALUES (p_data, 1, NOW())
    ON CONFLICT (data_referencia)
    DO UPDATE SET
        buscas_executadas = public.cota_serpapi_diaria.buscas_executadas + 1,
        atualizado_em = NOW()
    RETURNING buscas_executadas INTO v_total;

    RETURN v_total;
END;
$$;

-- ------------------------------------------------------------------------------
-- 9. FUNCAO RPC: metricas agregadas sem limite de 1.000 linhas do PostgREST
-- ------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.obter_metricas_vagas(p_desde TIMESTAMPTZ DEFAULT NULL)
RETURNS TABLE (
    total_analisadas BIGINT,
    total_qualificadas BIGINT,
    total_auto_applies BIGINT,
    total_alertas_manuais BIGINT,
    total_descartadas BIGINT,
    total_encerradas BIGINT,
    media_score NUMERIC(5, 1)
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT
        COUNT(*)::BIGINT AS total_analisadas,
        COUNT(*) FILTER (WHERE status IN ('alerta_manual', 'candidatado_auto', 'solicitada_telegram'))::BIGINT AS total_qualificadas,
        COUNT(*) FILTER (WHERE status = 'candidatado_auto')::BIGINT AS total_auto_applies,
        COUNT(*) FILTER (WHERE status = 'alerta_manual')::BIGINT AS total_alertas_manuais,
        COUNT(*) FILTER (WHERE status = 'descartada')::BIGINT AS total_descartadas,
        COUNT(*) FILTER (WHERE status = 'encerrada')::BIGINT AS total_encerradas,
        COALESCE(ROUND(AVG(match_score) FILTER (WHERE match_score > 0), 1), 0.0)::NUMERIC(5, 1) AS media_score
    FROM public.vagas
    WHERE p_desde IS NULL OR criado_em >= p_desde;
$$;

-- ------------------------------------------------------------------------------
-- 10. SEGURANCA, PERMISSOES E ROW LEVEL SECURITY (RLS)
-- ------------------------------------------------------------------------------
REVOKE ALL ON public.vagas FROM anon, authenticated;
REVOKE ALL ON public.curriculos_gerados FROM anon, authenticated;
REVOKE ALL ON public.dossies_entrevista FROM anon, authenticated;
REVOKE ALL ON public.cota_serpapi_diaria FROM anon, authenticated;

REVOKE EXECUTE ON FUNCTION public.registrar_vaga_completa FROM anon, authenticated, PUBLIC;
REVOKE EXECUTE ON FUNCTION public.incrementar_cota_serpapi FROM anon, authenticated, PUBLIC;
REVOKE EXECUTE ON FUNCTION public.obter_metricas_vagas FROM anon, authenticated, PUBLIC;

GRANT ALL ON public.vagas TO service_role;
GRANT ALL ON public.curriculos_gerados TO service_role;
GRANT ALL ON public.dossies_entrevista TO service_role;
GRANT ALL ON public.cota_serpapi_diaria TO service_role;

GRANT EXECUTE ON FUNCTION public.registrar_vaga_completa TO service_role;
GRANT EXECUTE ON FUNCTION public.incrementar_cota_serpapi TO service_role;
GRANT EXECUTE ON FUNCTION public.obter_metricas_vagas TO service_role;

ALTER TABLE public.vagas ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.curriculos_gerados ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dossies_entrevista ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cota_serpapi_diaria ENABLE ROW LEVEL SECURITY;

CREATE POLICY "service_role_acesso_total_vagas"
    ON public.vagas FOR ALL TO service_role USING (true) WITH CHECK (true);

CREATE POLICY "service_role_acesso_total_curriculos"
    ON public.curriculos_gerados FOR ALL TO service_role USING (true) WITH CHECK (true);

CREATE POLICY "service_role_acesso_total_dossies"
    ON public.dossies_entrevista FOR ALL TO service_role USING (true) WITH CHECK (true);

CREATE POLICY "service_role_acesso_total_cota_serpapi"
    ON public.cota_serpapi_diaria FOR ALL TO service_role USING (true) WITH CHECK (true);

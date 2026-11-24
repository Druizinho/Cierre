-- =============================================================================
-- 0001_initial_schema.sql
-- Esquema inicial SaaS Multi-Tenant (PostgreSQL 15+ / Supabase) con RLS
-- Niveles: superadmin -> accounting_firm -> client_company
-- =============================================================================

-- 1. Enum de los 3 niveles de perfil SaaS
CREATE TYPE public.user_role AS ENUM (
    'superadmin',
    'accounting_firm',
    'client_company'
);

-- 2. Tabla de Firmas Contables (Tenants)
CREATE TABLE public.accounting_firms (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    rif TEXT,
    contact_email TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Tabla de Empresas Clientes (Hijas de una Firma Contable)
CREATE TABLE public.client_companies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id UUID NOT NULL REFERENCES public.accounting_firms(id) ON DELETE CASCADE,
    business_name TEXT NOT NULL,
    rif TEXT NOT NULL,
    default_bank TEXT NOT NULL DEFAULT 'BDV',
    account_mask TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (firm_id, rif)
);

-- 4. Tabla de Perfiles de Usuario (Vinculada a auth.users)
CREATE TABLE public.user_profiles (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    role public.user_role NOT NULL DEFAULT 'accounting_firm',
    full_name TEXT,
    firm_id UUID REFERENCES public.accounting_firms(id) ON DELETE SET NULL,
    company_id UUID REFERENCES public.client_companies(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. Tabla de Historial de Estados de Cuenta Generados (1 fila resumen por documento)
CREATE TABLE public.generated_statements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id UUID NOT NULL REFERENCES public.accounting_firms(id) ON DELETE CASCADE,
    company_id UUID NOT NULL REFERENCES public.client_companies(id) ON DELETE CASCADE,
    bank_code TEXT NOT NULL,
    sudeban_code TEXT,
    period_label TEXT NOT NULL,
    original_pdf_filename TEXT NOT NULL,
    pdf_storage_path TEXT NOT NULL,
    excel_storage_path TEXT NOT NULL,
    transactions_count INTEGER NOT NULL DEFAULT 0,
    unclassified_rows_count INTEGER NOT NULL DEFAULT 0,
    unclassified_rows_detail JSONB NOT NULL DEFAULT '[]'::jsonb,
    totals_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indices de consulta frecuentes
CREATE INDEX idx_client_companies_firm_id ON public.client_companies(firm_id);
CREATE INDEX idx_generated_statements_company_created
    ON public.generated_statements(company_id, created_at DESC);

-- =============================================================================
-- Politicas de Row Level Security (RLS)
-- =============================================================================

ALTER TABLE public.accounting_firms ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.client_companies ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.generated_statements ENABLE ROW LEVEL SECURITY;

-- Funciones auxiliares para leer el perfil del usuario autenticado
CREATE OR REPLACE FUNCTION public.current_user_role()
RETURNS public.user_role
LANGUAGE sql STABLE SECURITY DEFINER AS $$
    SELECT role FROM public.user_profiles WHERE id = auth.uid();
$$;

CREATE OR REPLACE FUNCTION public.current_user_firm_id()
RETURNS UUID
LANGUAGE sql STABLE SECURITY DEFINER AS $$
    SELECT firm_id FROM public.user_profiles WHERE id = auth.uid();
$$;

CREATE OR REPLACE FUNCTION public.current_user_company_id()
RETURNS UUID
LANGUAGE sql STABLE SECURITY DEFINER AS $$
    SELECT company_id FROM public.user_profiles WHERE id = auth.uid();
$$;

-- user_profiles: cada usuario lee su perfil; superadmin gestiona todos
CREATE POLICY "profiles_select_own_or_superadmin" ON public.user_profiles
    FOR SELECT USING (id = auth.uid() OR public.current_user_role() = 'superadmin');

-- accounting_firms: superadmin gestiona todas; la firma ve solo la suya
CREATE POLICY "firms_superadmin_all" ON public.accounting_firms
    FOR ALL USING (public.current_user_role() = 'superadmin');

CREATE POLICY "firms_member_select" ON public.accounting_firms
    FOR SELECT USING (id = public.current_user_firm_id());

-- client_companies: aisladas por firm_id (o company_id para client_company)
CREATE POLICY "companies_firm_all" ON public.client_companies
    FOR ALL USING (
        public.current_user_role() = 'superadmin'
        OR (public.current_user_role() = 'accounting_firm' AND firm_id = public.current_user_firm_id())
    );

CREATE POLICY "companies_client_select" ON public.client_companies
    FOR SELECT USING (
        public.current_user_role() = 'client_company' AND id = public.current_user_company_id()
    );

-- generated_statements: aisladas por firm_id
CREATE POLICY "statements_firm_all" ON public.generated_statements
    FOR ALL USING (
        public.current_user_role() = 'superadmin'
        OR (public.current_user_role() = 'accounting_firm' AND firm_id = public.current_user_firm_id())
    );

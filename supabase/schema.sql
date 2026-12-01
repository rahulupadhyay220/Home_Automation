-- Supabase PostgreSQL schema & Row Level Security (RLS) for NILM Admin Dashboard
-- Run via Supabase SQL Editor or MCP migration.

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE SCHEMA IF NOT EXISTS private;

-- 1. Administrator profile table linked to Supabase Auth users
CREATE TABLE IF NOT EXISTS public.admins (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    auth_user_id UUID NOT NULL UNIQUE REFERENCES auth.users(id) ON DELETE CASCADE,
    full_name TEXT NOT NULL
        CONSTRAINT admins_full_name_length CHECK (char_length(full_name) BETWEEN 1 AND 100),
    email TEXT NOT NULL UNIQUE
        CONSTRAINT admins_email_length CHECK (char_length(email) BETWEEN 3 AND 254)
        CONSTRAINT admins_email_normalized CHECK (email = lower(btrim(email))),
    role TEXT NOT NULL DEFAULT 'admin' CHECK (role IN ('admin', 'super_admin')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_admins_role ON public.admins (role);

-- 2. Admin-only application settings table (enforced single global row)
CREATE TABLE IF NOT EXISTS public.admin_settings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    singleton_key BOOLEAN NOT NULL DEFAULT TRUE UNIQUE
        CONSTRAINT admin_settings_singleton_true CHECK (singleton_key),
    default_tariff_inr NUMERIC(8, 2) NOT NULL DEFAULT 8.00
        CONSTRAINT admin_settings_tariff_range CHECK (
            default_tariff_inr BETWEEN 0 AND 999999.99
        ),
    high_load_threshold_w INTEGER NOT NULL DEFAULT 2000
        CONSTRAINT admin_settings_threshold_range CHECK (
            high_load_threshold_w BETWEEN 500 AND 10000
        ),
    updated_by UUID REFERENCES public.admins(auth_user_id) ON DELETE SET NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_admin_settings_updated_by ON public.admin_settings (updated_by);

-- 2.1 Security audit log. Writes are performed by database triggers only.
CREATE TABLE IF NOT EXISTS public.admin_audit (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    action TEXT NOT NULL CHECK (
        action IN (
            'admins.insert', 'admins.update', 'admins.delete',
            'admin_settings.insert', 'admin_settings.update', 'admin_settings.delete'
        )
    ),
    actor_id UUID REFERENCES public.admins(auth_user_id) ON DELETE SET NULL,
    target_id TEXT,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT now(),
    details JSONB NOT NULL DEFAULT '{}'::JSONB
);

CREATE INDEX IF NOT EXISTS idx_admin_audit_timestamp
    ON public.admin_audit (timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_admin_audit_actor
    ON public.admin_audit (actor_id);

-- 3. Non-exposed Security-Definer RBAC helpers (prevent recursive RLS & public RPC exposure)
CREATE OR REPLACE FUNCTION private.is_admin()
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT (SELECT auth.uid()) IS NOT NULL
       AND EXISTS (
           SELECT 1
           FROM public.admins
           WHERE auth_user_id = (SELECT auth.uid())
             AND role IN ('admin', 'super_admin')
       );
$$;

CREATE OR REPLACE FUNCTION private.is_super_admin()
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT (SELECT auth.uid()) IS NOT NULL
       AND EXISTS (
           SELECT 1
           FROM public.admins
           WHERE auth_user_id = (SELECT auth.uid())
             AND role = 'super_admin'
       );
$$;

REVOKE ALL ON SCHEMA private FROM PUBLIC;
GRANT USAGE ON SCHEMA private TO authenticated;

REVOKE ALL ON FUNCTION private.is_admin() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION private.is_admin() TO authenticated;

REVOKE ALL ON FUNCTION private.is_super_admin() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION private.is_super_admin() TO authenticated;

CREATE OR REPLACE FUNCTION private.current_admin_role()
RETURNS TEXT
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT role
    FROM public.admins
    WHERE auth_user_id = (SELECT auth.uid())
    LIMIT 1;
$$;

REVOKE ALL ON FUNCTION private.current_admin_role() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION private.current_admin_role() TO authenticated;

CREATE OR REPLACE FUNCTION private.audit_admin_changes()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor UUID := auth.uid();
    v_old JSONB;
    v_new JSONB;
    v_target TEXT;
BEGIN
    IF TG_OP = 'INSERT' THEN
        v_new := pg_catalog.to_jsonb(NEW);
        v_target := COALESCE(v_new ->> 'auth_user_id', v_new ->> 'id');
    ELSIF TG_OP = 'UPDATE' THEN
        v_old := pg_catalog.to_jsonb(OLD);
        v_new := pg_catalog.to_jsonb(NEW);
        v_target := COALESCE(v_new ->> 'auth_user_id', v_new ->> 'id');
    ELSE
        v_old := pg_catalog.to_jsonb(OLD);
        v_target := COALESCE(v_old ->> 'auth_user_id', v_old ->> 'id');
    END IF;

    INSERT INTO public.admin_audit (action, actor_id, target_id, details)
    VALUES (
        TG_TABLE_NAME || '.' || pg_catalog.lower(TG_OP),
        v_actor,
        v_target,
        pg_catalog.jsonb_build_object('before', v_old, 'after', v_new)
    );

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION private.audit_admin_changes() FROM PUBLIC, anon, authenticated;

DROP TRIGGER IF EXISTS audit_admin_changes ON public.admins;
CREATE TRIGGER audit_admin_changes
AFTER INSERT OR UPDATE OR DELETE ON public.admins
FOR EACH ROW EXECUTE FUNCTION private.audit_admin_changes();

DROP TRIGGER IF EXISTS audit_admin_settings_changes ON public.admin_settings;
CREATE TRIGGER audit_admin_settings_changes
AFTER INSERT OR UPDATE OR DELETE ON public.admin_settings
FOR EACH ROW EXECUTE FUNCTION private.audit_admin_changes();

-- 4. Grant table access to authenticated role (RLS governs row-level permissions)
GRANT SELECT, INSERT, UPDATE, DELETE ON public.admins TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.admin_settings TO authenticated;
REVOKE UPDATE ON public.admins FROM authenticated;
GRANT UPDATE (full_name, role) ON public.admins TO authenticated;
REVOKE INSERT, UPDATE ON public.admin_settings FROM authenticated;
GRANT INSERT (default_tariff_inr, high_load_threshold_w, updated_by)
    ON public.admin_settings TO authenticated;
GRANT UPDATE (default_tariff_inr, high_load_threshold_w, updated_by)
    ON public.admin_settings TO authenticated;
REVOKE ALL ON public.admin_audit FROM anon, authenticated;
GRANT SELECT ON public.admin_audit TO authenticated;

-- 5. Enable Row Level Security
ALTER TABLE public.admins ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.admin_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.admin_audit ENABLE ROW LEVEL SECURITY;

-- Policies for public.admins
DROP POLICY IF EXISTS "Admins can view own profile or admin directory" ON public.admins;
DROP POLICY IF EXISTS "Admins can view own profile or super-admin directory" ON public.admins;
CREATE POLICY "Admins can view own profile or super-admin directory"
ON public.admins
FOR SELECT
TO authenticated
USING ((SELECT auth.uid()) = auth_user_id OR private.is_super_admin());

DROP POLICY IF EXISTS "Super admins or initial bootstrap can insert admins" ON public.admins;
CREATE POLICY "Super admins or initial bootstrap can insert admins"
ON public.admins
FOR INSERT
TO authenticated
WITH CHECK (private.is_super_admin());

DROP POLICY IF EXISTS "Super admins can update admin roles" ON public.admins;
CREATE POLICY "Super admins can update admin roles"
ON public.admins
FOR UPDATE
TO authenticated
USING (
    private.is_super_admin()
    OR (SELECT auth.uid()) = auth_user_id
)
WITH CHECK (
    private.is_super_admin()
    OR (
        (SELECT auth.uid()) = auth_user_id
        AND role = private.current_admin_role()
    )
);

DROP POLICY IF EXISTS "Super admins can delete other admins" ON public.admins;
CREATE POLICY "Super admins can delete other admins"
ON public.admins
FOR DELETE
TO authenticated
USING (private.is_super_admin() AND (SELECT auth.uid()) <> auth_user_id);

-- Policies for public.admin_settings
DROP POLICY IF EXISTS "Admins can read settings" ON public.admin_settings;
CREATE POLICY "Admins can read settings"
ON public.admin_settings
FOR SELECT
TO authenticated
USING (private.is_admin());

DROP POLICY IF EXISTS "Admins can insert settings" ON public.admin_settings;
CREATE POLICY "Admins can insert settings"
ON public.admin_settings
FOR INSERT
TO authenticated
WITH CHECK (
    private.is_admin()
    AND updated_by = (SELECT auth.uid())
);

DROP POLICY IF EXISTS "Admins can update settings" ON public.admin_settings;
CREATE POLICY "Admins can update settings"
ON public.admin_settings
FOR UPDATE
TO authenticated
USING (private.is_admin())
WITH CHECK (
    private.is_admin()
    AND updated_by = (SELECT auth.uid())
);

DROP POLICY IF EXISTS "Admins can delete settings" ON public.admin_settings;
DROP POLICY IF EXISTS "Super admins can delete settings" ON public.admin_settings;
CREATE POLICY "Super admins can delete settings"
ON public.admin_settings
FOR DELETE
TO authenticated
USING (private.is_super_admin());

DROP POLICY IF EXISTS "Super admins can read audit log" ON public.admin_audit;
CREATE POLICY "Super admins can read audit log"
ON public.admin_audit
FOR SELECT
TO authenticated
USING (private.is_super_admin());

-- 6. Seed initial Super Admin manually (recommended for production):
-- First create the user in Supabase Auth (Authentication -> Users -> Add user),
-- then insert their auth.users UUID into public.admins:
--
-- INSERT INTO public.admins (auth_user_id, full_name, email, role)
-- VALUES (
--     '00000000-0000-0000-0000-000000000000',
--     'Primary Super Admin',
--     'admin@yourdomain.com',
--     'super_admin'
-- );

-- Incremental audit hardening migration for existing Supabase deployments
-- Addresses DB-01 (duplicate index), DB-02 (admin_settings singleton + delete RBAC),
-- and DB-04 (normalized lowercase email constraint).

DROP INDEX IF EXISTS public.idx_admins_auth_user_id;

-- Ensure existing admin emails satisfy normalization before adding check constraint
UPDATE public.admins
SET email = lower(btrim(email))
WHERE email <> lower(btrim(email));

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'admins_email_normalized'
          AND conrelid = 'public.admins'::regclass
    ) THEN
        ALTER TABLE public.admins
            ADD CONSTRAINT admins_email_normalized
            CHECK (email = lower(btrim(email)));
    END IF;
END $$;

-- Enforce single global row on public.admin_settings cleanly
ALTER TABLE public.admin_settings
    ADD COLUMN IF NOT EXISTS singleton_key BOOLEAN NOT NULL DEFAULT TRUE;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'admin_settings_singleton_true'
          AND conrelid = 'public.admin_settings'::regclass
    ) THEN
        ALTER TABLE public.admin_settings
            ADD CONSTRAINT admin_settings_singleton_true
            CHECK (singleton_key);
    END IF;
END $$;

-- Keep only the latest settings row if concurrent writes created duplicates previously
DELETE FROM public.admin_settings older
USING public.admin_settings newer
WHERE older.ctid <> newer.ctid
  AND (older.updated_at < newer.updated_at
       OR (older.updated_at = newer.updated_at AND older.id < newer.id));

CREATE UNIQUE INDEX IF NOT EXISTS idx_admin_settings_singleton
    ON public.admin_settings (singleton_key);

-- Tighten DELETE permissions on global settings to super_admin only
DROP POLICY IF EXISTS "Admins can delete settings" ON public.admin_settings;
DROP POLICY IF EXISTS "Super admins can delete settings" ON public.admin_settings;
CREATE POLICY "Super admins can delete settings"
ON public.admin_settings
FOR DELETE
TO authenticated
USING (private.is_super_admin());

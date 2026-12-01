# Security and deployment

## Application controls

- The Streamlit dashboard uses only `SUPABASE_URL` and `SUPABASE_ANON_KEY` (public key). The
  `SUPABASE_SERVICE_ROLE_KEY` is read strictly by the FastAPI provisioning process
  (`backend/admin_api.py` via `create_admin_client()`); it is never placed in frontend
  code, session state, or browser data. Admin creation and revocation validate the signed-in
  `super_admin` JWT and execute `public.admins` mutations using the caller's JWT so RLS and
  PostgreSQL `admin_audit` triggers remain attributed to `auth.uid()`.
- Supabase access and refresh tokens are encrypted with Fernet before being stored in
  `backend/data/admin_sessions.sqlite3` (`NILM_SESSION_DB_PATH` overrides location). The
  browser receives only a random, `HttpOnly`, `SameSite=Strict` session ID cookie.
  Corrupted or rotated-key session rows are deleted cleanly and treated as signed-out (`401`)
  rather than blocking the UI. Idle sessions older than 30 days are purged automatically.
- `/auth/login` uses a double-submit `HttpOnly`, `SameSite=Strict` CSRF cookie and
  in-process sliding-window rate limiting per IP and normalized email (`429` on burst),
  alongside explicit `POST /auth/logout` CSRF verification and security headers
  (`X-Frame-Options: DENY`, `Content-Security-Policy`, `X-Content-Type-Options: nosniff`).
- Internal exception tracebacks are logged server-side (`backend/auth_service.py`,
  `backend/admin_api.py`) and never exposed as raw driver messages in HTML or UI alerts.
- `backend/nilm_engine.py` verifies `backend/models/nilm_model.sha256` (or
  `NILM_MODEL_SHA256`) before `joblib.load()` deserialization.
- Frontend appliance icons are inlined directly as SVG paths in `frontend/symbiote_toggle.py`
  with `@media (prefers-reduced-motion: reduce)` support and zero external CDN calls.

## Supabase setup

1. For a new project, apply `supabase/schema.sql`. For an existing project, apply
   `supabase/migrations/202612010001_security_hardening.sql` followed by
   `supabase/migrations/202612010002_audit_hardening.sql`.
2. Verify RLS is enabled on `public.admins`, `public.admin_settings`, and
   `public.admin_audit`. `public.admin_settings` enforces a singleton configuration row, and
   `DELETE` is restricted to `super_admin`.
3. Configure allowed password-reset redirect URLs in Supabase Auth to match your deployed
   HTTPS origin (`SUPABASE_REDIRECT_URL`).
4. Configure `.env` locally (gitignored) or environment variables on Render:
   `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`,
   `NILM_SESSION_API_KEY` (32+ chars), `NILM_SESSION_ENCRYPTION_KEY` (Fernet key),
   `NILM_ALLOWED_HOSTS`, `NILM_DASHBOARD_URL`, `NILM_AUTH_PUBLIC_URL`, and
   `NILM_AUTH_COOKIE_SECURE=true` in production HTTPS.

## Deployment modes

### Unified Render deployment (`render.yaml`)

- Start command: `python -m backend.gateway`
- `backend/gateway.py` runs `uvicorn backend.admin_api:app` and `streamlit run frontend/app.py`
  on internal loopback ports (`18000` and `18501`), exposes only `/` and `/auth/*` on
  `0.0.0.0:$PORT`, blocks `/internal/*` and `/admin-users` (`404`) from external traffic,
  validates WebSocket `Origin` headers, attaches security headers, and monitors child
  process health.
- Mount a Render persistent disk (e.g., `/var/data`) and set
  `NILM_SESSION_DB_PATH=/var/data/admin_sessions.sqlite3` so sessions survive restarts.

### Nginx + OAuth2 Proxy (`nginx/nilm-admin.conf`)

- Run `uvicorn backend.admin_api:app --host 127.0.0.1 --port 8000` and
  `streamlit run frontend/app.py` behind Nginx TLS + OAuth2 Proxy. Keep ports `8000` and
  `8501` unexposed externally.

## Secret scanning & CI

- Install dev tooling (`pip install -r requirements-dev.txt`) and `pre-commit install`.
- `scripts/check_secrets.py` checks `.streamlit/secrets.toml` (if present) and staged Git
  files (including `.env` if force-staged) for both quoted and unquoted sensitive settings
  plus `sb_secret_` / JWT literals without printing secret values.
- `.github/workflows/ci.yml` runs `python -m scripts.check_secrets`, `pytest -q`, and
  `pip-audit -r requirements.txt`.

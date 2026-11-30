# Security and deployment

## Application controls

- The Streamlit dashboard uses only the project URL and public anon key. The
  service-role key is read only by the separate FastAPI provisioning process from
  `SUPABASE_SERVICE_ROLE_KEY`; it is never placed in Streamlit secrets, session
  state, or browser data. Administrator creation validates the signed-in
  super-admin's JWT in that API and inserts the profile using the caller's JWT so
  database RLS and audit triggers remain in effect.
- Supabase access and refresh tokens are encrypted with Fernet before being stored
  in the server-side SQLite session store. The browser receives only a random,
  `HttpOnly`, `SameSite=Strict` session identifier. Streamlit reads that cookie
  server-side and retrieves the verified session through the loopback-only API;
  tokens are never returned to browser JavaScript or stored in `localStorage`.
  Sessions remain in the store until sign-out or Supabase invalidates them. The
  persistent browser cookie has a 400-day lifetime, subject to browser limits.
- Streamlit's built-in XSRF protection is enabled. No extra visible form-token
  widget is used; Streamlit forms do not provide a native hidden-field API, and
  request authorization is independently enforced by Supabase RLS and the
  super-admin provisioning endpoint.
- Admin directory rows are visible to super-admins and to an admin only for their
  own profile. Audit rows can only be read by super-admins and are written by
  PostgreSQL triggers, so the application cannot forge or omit mutation events.
- Numeric settings, role values, account identifiers, names, email addresses, and
  recovery callback inputs are validated again in server-side code. Supabase query
  values continue to use the client's parameterized PostgREST interface.
- There are no application-callable Supabase RPCs. The private RLS predicate
  helpers are intentionally `SECURITY DEFINER` to avoid recursive RLS evaluation;
  they use an empty search path and must remain outside Supabase's exposed API
  schemas. The audit trigger is also `SECURITY DEFINER`, with direct execution
  revoked, so it can write to the read-restricted audit table.

## Supabase setup

1. Apply `supabase/migrations/202612010001_security_hardening.sql` to an existing
   project. It enforces name/email/settings bounds and requires existing rows to
   satisfy those constraints. For a new project, use `supabase/schema.sql`.
2. Verify RLS is enabled on `public.admins`, `public.admin_settings`, and
   `public.admin_audit`. Only super-admins should be able to select the full admin
   directory or audit table.
3. Configure Supabase Auth rate limits for password sign-in and password-reset
   endpoints in the Supabase project. The dashboard relies on these provider-side
   limits rather than trusting client-supplied IP headers.
4. Configure allowed redirect URLs for password recovery to the deployed HTTPS
   origin. Keep `.streamlit/secrets.toml` untracked and configure `url`, `anon_key`,
   `admin_api_url`, `auth_url`, `session_api_key`, and `redirect_url`. The session
   API key must be at least 32 characters and must match the FastAPI environment.
5. Configure the FastAPI process with `SUPABASE_URL`, `SUPABASE_ANON_KEY`,
   `SUPABASE_SERVICE_ROLE_KEY`, `NILM_SESSION_API_KEY`,
   `NILM_SESSION_ENCRYPTION_KEY`, and `NILM_DASHBOARD_URL`. Generate the API key
   with `python -c "import secrets; print(secrets.token_urlsafe(32))"` and a
   Fernet key with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
   Store both securely; keep the API key identical to `session_api_key` in
   Streamlit secrets. The encryption key must remain stable across restarts or
   existing sessions cannot be decrypted. The SQLite database defaults to
   `backend/data/admin_sessions.sqlite3`; `NILM_SESSION_DB_PATH` can override it.
6. From the project root, run the dashboard with `streamlit run frontend/app.py`.
   Run FastAPI separately on loopback with
   `uvicorn backend.admin_api:app --host 127.0.0.1 --port 8000`. Set
   `NILM_AUTH_COOKIE_SECURE=true` when the browser uses HTTPS; local HTTP may use
   `false`. For local development, set `auth_url` to
   `http://127.0.0.1:8000` and `NILM_DASHBOARD_URL` to
   `http://127.0.0.1:8501`. In production, set `auth_url` and
   `NILM_DASHBOARD_URL` to the public HTTPS origin. Do not publish port 8000 or
   pass the service-role key to the Streamlit process. The provisioning endpoint
   revalidates the caller's Supabase JWT and role before calling Supabase Auth's
   admin API.

## Reverse proxy and network boundary

`nginx/nilm-admin.conf` is a deployment template for Nginx plus OAuth2 Proxy. Replace
the example host and certificate paths, configure OAuth2 Proxy with an approved
identity provider and secure cookies (`HttpOnly`, `Secure`, and `SameSite=Lax` or
stricter), and narrow the RFC1918 `allow` ranges to the actual trusted network.
If Nginx is behind a load balancer, configure real-IP handling only for that
load-balancer's trusted addresses; never trust arbitrary client-supplied forwarding
headers.

The template enforces HTTPS, proxy authentication, private-network-only access,
WebSocket forwarding, and a CSP without `unsafe-inline` or `unsafe-eval` for
scripts. Inline styles are permitted because Streamlit emits styles dynamically.
The appliance toggle loads pinned Lucide SVGs from `cdn.jsdelivr.net`, which is
explicitly allowed by `img-src`. Verify CSP reports and all Streamlit components
against the deployed version before enforcing the policy in production. Do not
expose ports 8501 or 8000 publicly; the supplied
`.streamlit/config.toml` binds Streamlit to loopback and enables CORS/XSRF checks.
If the proxy runs in another container, bind Streamlit only to that private
container network and firewall the port from all other networks.

Nginx forwards only `/auth/` to FastAPI. The internal session and provisioning
endpoints are not proxied and should remain reachable only over loopback. The
dashboard uses a separate opaque HttpOnly cookie for its Supabase session; the
OAuth2 Proxy cookie only protects the deployment boundary.

## Secret scanning

Install `pre-commit` in the development environment and run `pre-commit install`.
The local hook checks `.streamlit/secrets.toml` for populated sensitive settings
without printing their values. A populated Supabase service-role key is rejected.
The anonymous Supabase key is public by design, but should still be sourced from
the local secrets file or environment and never hard-coded into application code.

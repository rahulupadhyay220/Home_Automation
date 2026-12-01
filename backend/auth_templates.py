import html

_AUTH_SHARED_CSS = """
    :root {
      color-scheme: light dark;
      --page: #f6f5f1;
      --surface: #ffffff;
      --surface-muted: #f7f8f5;
      --text: #1c2421;
      --muted: #6e7370;
      --border: #e2e0d8;
      --primary: #2b5b4e;
      --primary-hover: #234a40;
      --primary-contrast: #ffffff;
      --focus-ring: rgba(43, 91, 78, 0.22);
      --glow: rgba(43, 91, 78, 0.09);
      --error: #6e2323;
      --error-bg: #f9ebeb;
      --error-border: #edceca;
      --shadow: 0 24px 70px rgba(28, 36, 33, 0.1);
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --page: #0e1614;
        --surface: #16231f;
        --surface-muted: #1b2a25;
        --text: #ecf2ef;
        --muted: #8da19a;
        --border: #283d36;
        --primary: #68b89e;
        --primary-hover: #7ec7af;
        --primary-contrast: #0a100f;
        --focus-ring: rgba(104, 184, 158, 0.28);
        --glow: rgba(104, 184, 158, 0.12);
        --error: #f2b1ac;
        --error-bg: #2c1918;
        --error-border: #6e2323;
        --shadow: 0 24px 70px rgba(0, 0, 0, 0.45);
      }
    }
    * { box-sizing: border-box; }
    body {
      display: grid;
      min-height: 100vh;
      margin: 0;
      padding: 24px;
      place-items: center;
      background: radial-gradient(ellipse at 12% 8%, var(--glow), transparent 38%), var(--page);
      color: var(--text);
      font: 16px/1.5 Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    main {
      width: min(100%, 456px);
      padding: clamp(26px, 6vw, 40px);
      border: 1px solid var(--border);
      border-radius: 20px;
      background: var(--surface);
      box-shadow: var(--shadow);
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 12px;
      margin-bottom: 32px;
    }
    .brand-mark {
      display: grid;
      width: 44px;
      height: 44px;
      flex: 0 0 44px;
      place-items: center;
      border-radius: 14px;
      background: var(--primary);
      color: var(--primary-contrast);
      font-size: 19px;
      font-weight: 700;
      letter-spacing: -0.04em;
    }
    .brand-name, .brand-caption { display: block; }
    .brand-name { font-size: 14px; font-weight: 700; letter-spacing: 0.01em; }
    .brand-caption { color: var(--muted); font-size: 12px; }
    h1 {
      margin: 0 0 6px;
      font-size: clamp(25px, 5vw, 30px);
      font-weight: 650;
      letter-spacing: -0.04em;
      line-height: 1.2;
    }
    .subtitle { margin: 0 0 26px; color: var(--muted); font-size: 14px; }
    .field { margin-top: 18px; }
    label {
      display: block;
      margin-bottom: 7px;
      font-size: 13px;
      font-weight: 600;
    }
    input {
      width: 100%;
      min-height: 48px;
      padding: 12px 14px;
      border: 1px solid var(--border);
      border-radius: 10px;
      background: var(--surface-muted);
      color: var(--text);
      font: inherit;
      font-size: 14px;
      transition: border-color 140ms ease, box-shadow 140ms ease;
    }
    input:hover { border-color: var(--primary); }
    input:focus-visible {
      border-color: var(--primary);
      outline: 0;
      box-shadow: 0 0 0 3px var(--focus-ring);
    }
    button {
      width: 100%;
      min-height: 48px;
      margin-top: 25px;
      padding: 12px 16px;
      border: 0;
      border-radius: 10px;
      background: var(--primary);
      color: var(--primary-contrast);
      font: inherit;
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      transition: background-color 140ms ease, box-shadow 140ms ease, transform 140ms ease;
    }
    button:hover {
      background: var(--primary-hover);
      box-shadow: 0 8px 18px rgba(43, 91, 78, 0.18);
      transform: translateY(-1px);
    }
    button:focus-visible {
      outline: 3px solid var(--focus-ring);
      outline-offset: 3px;
    }
    .secondary-link {
      display: inline-block;
      margin-top: 14px;
      color: var(--muted);
      font-size: 13px;
      text-decoration: none;
    }
    .secondary-link:hover { color: var(--text); text-decoration: underline; }
    .error {
      margin: 0 0 18px;
      padding: 11px 13px;
      border: 1px solid var(--error-border);
      border-radius: 10px;
      background: var(--error-bg);
      color: var(--error);
      font-size: 13px;
    }
    .secure-note {
      display: flex;
      align-items: center;
      gap: 8px;
      margin: 24px 0 0;
      padding-top: 18px;
      border-top: 1px solid var(--border);
      color: var(--muted);
      font-size: 12px;
    }
    .secure-dot {
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: var(--primary);
    }
    @media (max-width: 480px) {
      body { padding: 16px; }
      main { border-radius: 16px; }
      .brand { margin-bottom: 26px; }
    }
    @media (prefers-reduced-motion: reduce) {
      button, input { transition: none; }
      button:hover { transform: none; }
    }
"""


def render_login_html(*, csrf_token: str, error: str = "", email: str = "") -> str:
    error_html = f'<p class="error">{html.escape(error)}</p>' if error else ""
    escaped_email = html.escape(email)
    escaped_csrf = html.escape(csrf_token)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light dark">
  <title>NILM Admin Sign In</title>
  <style>{_AUTH_SHARED_CSS}</style>
</head>
<body>
  <main aria-labelledby="login-title">
    <div class="brand">
      <span class="brand-mark" aria-hidden="true">N</span>
      <div>
        <span class="brand-name">NILM Admin</span>
        <span class="brand-caption">Management dashboard</span>
      </div>
    </div>
    <h1 id="login-title">Welcome back</h1>
    <p class="subtitle">Sign in to securely access the administrator dashboard.</p>
    {error_html}
    <form method="post" action="/auth/login" autocomplete="on">
      <input type="hidden" name="csrf_token" value="{escaped_csrf}">
      <div class="field">
        <label for="email">Email address</label>
        <input id="email" type="email" name="email" maxlength="254" value="{escaped_email}" required autocomplete="username">
      </div>
      <div class="field">
        <label for="password">Password</label>
        <input id="password" type="password" name="password" maxlength="128" required autocomplete="current-password">
      </div>
      <button type="submit">Sign in</button>
    </form>
    <p class="secure-note"><span class="secure-dot" aria-hidden="true"></span>Protected administrator access</p>
  </main>
</body>
</html>"""


def render_logout_html(*, csrf_token: str, back_url: str) -> str:
    escaped_csrf = html.escape(csrf_token)
    escaped_back = html.escape(back_url)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light dark">
  <title>NILM Admin Sign Out</title>
  <style>{_AUTH_SHARED_CSS}</style>
</head>
<body>
  <main aria-labelledby="logout-title">
    <div class="brand">
      <span class="brand-mark" aria-hidden="true">N</span>
      <div>
        <span class="brand-name">NILM Admin</span>
        <span class="brand-caption">Management dashboard</span>
      </div>
    </div>
    <h1 id="logout-title">Sign out</h1>
    <p class="subtitle">Confirm signing out of your administrator session.</p>
    <form method="post" action="/auth/logout">
      <input type="hidden" name="csrf_token" value="{escaped_csrf}">
      <button type="submit">Confirm sign out</button>
    </form>
    <a class="secondary-link" href="{escaped_back}">Return to dashboard</a>
    <p class="secure-note"><span class="secure-dot" aria-hidden="true"></span>Protected administrator access</p>
  </main>
</body>
</html>"""

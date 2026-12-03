# Project Report: AI-Based Non-Intrusive Load Monitoring (NILM) & Protected Admin Dashboard

---

## 1. Cover Page

| Field | Details |
| :--- | :--- |
| **Report Title** | AI-Based Non-Intrusive Load Monitoring (NILM) System and Protected Admin Dashboard |
| **Name of Student / Author** | Rahul Upadhyay |
| **Roll Number** | |
| **Department / College Name** | |
| **Subject Name** | |
| **Submitted To (Teacher's Name)** | |
| **Submission Date** | |

---

## 2. Certificate

This is to certify that the project report titled **"AI-Based Non-Intrusive Load Monitoring (NILM) System and Protected Admin Dashboard"** is a bonafide record of work carried out by **Rahul Upadhyay** (Roll No.: \_\_\_\_\_\_\_\_\_\_\_\_) in partial fulfillment of the requirements for the subject **\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_** under the guidance of **\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_**, Department of **\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_**, **\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_**.

| | |
| :--- | :--- |
| **Signature of Guide / Faculty** | **Signature of Head of Department** |
| Name: | Name: |
| Date: | Date: |

---

## 3. Acknowledgement

I would like to express my sincere gratitude to **\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_** (Faculty Guide / Mentor) for their valuable guidance, encouragement, and constructive feedback throughout the development of this project.

I am also thankful to the **Department of \_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_** and **\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_** (College / Institution Name) for providing the academic environment and resources required to complete this work, as well as my peers and family for their continuous support.

---

## 4. Abstract

Non-Intrusive Load Monitoring (NILM) estimates individual appliance power consumption from a single aggregate household power measurement, avoiding the cost and wiring complexity of per-appliance smart plugs. This project implements an end-to-end **AI-Based NILM System and Protected Admin Dashboard** using Python, Scikit-learn, Streamlit, FastAPI, and PostgreSQL (Supabase). A synthetic 5,000-sample household dataset covering six appliances (Fan: 75 W, Light: 20 W, TV: 120 W, Refrigerator: 150 W, Washing Machine: 500 W, and AC: 1,200 W) is generated and used to train a multi-output Random Forest classifier (`MultiOutputClassifier(RandomForestClassifier)`). At inference time, predicted per-appliance activation probabilities are combined with a Gaussian aggregate-power likelihood over all 63 non-empty appliance state combinations to produce physically consistent disaggregation results.

The operational interface is built as a multipage Streamlit portal featuring real-time appliance simulation, energy cost estimation, load-switching timelines, and dataset analytics. Security and production readiness are enforced through Supabase Authentication, PostgreSQL Row-Level Security (RLS), trigger-based audit logging (`admin_audit`), Fernet-encrypted SQLite sessions behind `HttpOnly` `SameSite=Strict` cookies, CSRF protection, rate limiting, and a single-port ASGI gateway (`backend.gateway`) for cloud deployment on Render. Model optimization reduced the serialized model from 20.7 MB to ~401 KB (411,346 bytes) and single-sample inference latency from 211.36 ms to ~60 ms, with all 35 automated unit and security tests passing.

---

## 5. Table of Contents

| Section | Title | Page No. |
| :--- | :--- | :--- |
| 1 | Cover Page | |
| 2 | Certificate | |
| 3 | Acknowledgement | |
| 4 | Abstract | |
| 5 | Table of Contents | |
| 6 | Introduction | |
| 6.1 | Background of the Topic | |
| 6.2 | Problem Statement | |
| 6.3 | Objectives | |
| 6.4 | Scope | |
| 7 | Main Chapters / Methodology | |
| 7.1 | Theory & Literature Overview | |
| 7.2 | System Design & Architecture | |
| 7.3 | Materials, Tools, and Technologies | |
| 7.4 | Working Principle | |
| 7.5 | Implementation & Process | |
| 8 | Results and Discussion | |
| 8.1 | Model Evaluation Results | |
| 8.2 | Performance & Security Hardening Analysis | |
| 8.3 | Screenshots & Diagrams | |
| 9 | Conclusion | |
| 10 | Future Scope | |
| 11 | References / Bibliography | |
| 12 | Appendix | |

---

## 6. Introduction

### 6.1 Background of the Topic
Rising residential electricity demand requires transparent, appliance-level visibility so consumers and facility administrators can identify high-load devices and optimize energy usage. Traditional sub-metering requires installing dedicated current sensors on every circuit or appliance. **Non-Intrusive Load Monitoring (NILM)** solves this by measuring aggregate voltage, current, and total power at a single entry point and applying machine learning to disaggregate which appliances are active.

### 6.2 Problem Statement
Deploying NILM into an administrative portal introduces two core engineering challenges:
1. **Disaggregation Ambiguity & Latency:** Raw multi-label classifiers can predict appliance combinations whose summed wattage contradicts the observed aggregate power, and oversized models introduce UI lag.
2. **Administrative Security:** Energy management portals require strict authentication, role-based access control (`admin` vs `super_admin`), protection against CSRF/XSS/session hijacking, and immutable audit trails—without exposing privileged database keys to the browser.

### 6.3 Objectives
- Generate a reproducible 5,000-row household load dataset across six common appliances (`Fan`, `Light`, `TV`, `Refrigerator`, `Washing Machine`, `AC`).
- Train and optimize a compact multi-output ML model paired with aggregate-power likelihood scoring for accurate real-time disaggregation.
- Build an interactive Streamlit multipage Admin Dashboard with live appliance toggles, energy cost calculation, switching history, and dataset analytics.
- Implement defense-in-depth security: Supabase Auth, PostgreSQL RLS, trigger-driven audit logging, encrypted server-side session storage, CSRF tokens, rate limiting, and single-port cloud gateway routing.

### 6.4 Scope
- **Included:** Software-simulated household voltage/power inputs, ML training pipeline, real-time disaggregation UI, cost/threshold analytics, role-based administrator management (`admin` and `super_admin`), PostgreSQL schema/migrations, automated `pytest` suite, and Render cloud deployment.
- **Excluded:** Physical smart-meter hardware integration (CT clamps / ESP32 telemetry ingestion) and real-world sub-metered household datasets (e.g., UK-DALE/REDD).

---

## 7. Main Chapters / Methodology

### 7.1 Theory & Literature Overview
NILM decomposes an aggregate power signal $P_{\text{total}}(t)$ into individual appliance contributions:

$$P_{\text{total}}(t) = \sum_{i=1}^{N} s_i(t) \cdot P_i + \epsilon(t)$$

where $s_i(t) \in \{0, 1\}$ is the ON/OFF state of appliance $i$, $P_i$ is its rated power, and $\epsilon(t)$ represents measurement noise. Purely independent binary classifiers ignore the global sum constraint $\sum s_i P_i \approx P_{\text{total}}$. Combining classifier probabilities with a combinatorial energy-conservation likelihood enforces physical consistency.

### 7.2 System Design & Architecture

```mermaid
flowchart LR
    Browser["Browser (Desktop / Mobile)"] -->|HTTPS| Gateway["ASGI Gateway (backend/gateway.py) :$PORT"]
    Gateway -->|"/auth/* (CSRF, Login, Logout)"| FastAPI["FastAPI Auth & Admin API (backend/admin_api.py) :18000"]
    Gateway -->|"HTTP + WebSocket /_stcore/stream"| Streamlit["Streamlit UI (frontend/app.py) :18501"]
    Streamlit -->|"Loopback X-NILM-Session-API-Key"| FastAPI
    FastAPI -->|"Fernet Encrypted Sessions"| SQLite[("SQLite WAL (admin_sessions.sqlite3)")]
    FastAPI -->|"Auth + Service-Role Provisioning"| Supabase[("Supabase Auth & PostgreSQL (RLS + Audit)")]
    Streamlit -->|"Anon Key + Caller JWT"| Supabase
    Streamlit -->|"Disaggregation"| Engine["NILM Engine (backend/nilm_engine.py)"]
```

### 7.3 Materials, Tools, and Technologies

| Layer | Technology / Package | Version / Spec | Purpose |
| :--- | :--- | :--- | :--- |
| **Language** | Python | 3.11+ (tested on 3.13 / 3.14) | Core backend, ML, and UI |
| **Frontend UI** | Streamlit | `>=1.67,<2.0` | Multipage dashboard, `@st.fragment`, CCv2 custom toggles |
| **Visualization** | Plotly | `>=7.2,<8.0` | Interactive bar charts, histograms, step timelines |
| **ML & Data** | Scikit-learn, NumPy, Pandas, Joblib | `sklearn >=1.9`, `numpy >=2.5`, `pandas >=3.1`, `joblib >=1.6` | Dataset generation, Random Forest training, inference |
| **Backend API & Gateway** | FastAPI, Uvicorn, HTTPX, WebSockets | `fastapi >=0.165`, `uvicorn >=0.55`, `httpx >=0.28`, `websockets >=15.0` | Auth/session endpoints, super-admin provisioning, reverse proxy |
| **Security & Crypto** | Cryptography (Fernet), python-dotenv | `cryptography >=50.0`, `python-dotenv >=1.2` | Encrypted session storage, SHA-256 model check, env loading |
| **Database & Auth** | Supabase (PostgreSQL 17 + GoTrue) | Hosted Supabase | User auth, `public.admins`, `admin_settings`, `admin_audit` |
| **Testing & CI** | Pytest, Pre-commit, GitHub Actions | `pytest >=9.0` | Automated unit/security tests and secret scanning |

### 7.4 Working Principle
1. **Synthetic Data Generation (`backend/generate_data.py`):** Generates 5,000 samples (`seed=42`) with each appliance activating independently (`p = 0.20`, ensuring at least 1 active), Gaussian voltage ($\mu = 230\text{ V}, \sigma = 2\text{ V}$), Gaussian power noise ($\sigma = 15\text{ W}$), and derived current $I = P / V$.
2. **Model Training (`backend/train_model.py`):** Splits data 80/20 and trains a `MultiOutputClassifier(RandomForestClassifier(n_estimators=30, max_depth=8, min_samples_leaf=5, class_weight="balanced"))`, saving the compressed bundle (`compress=3`) and its SHA-256 digest (`nilm_model.sha256`).
3. **MAP Combinatorial Inference (`backend/nilm_engine.py`):**
   - Verifies the model's SHA-256 checksum before `joblib.load()`.
   - Computes per-appliance ON probability $p_i$ from the Random Forest.
   - Scores all $2^6 - 1 = 63$ non-empty bitvectors $\mathbf{b}$ using joint log-likelihood:
     $$\mathcal{L}(\mathbf{b}) = \sum_{i=1}^{6} \left[ b_i \log p_i + (1 - b_i)\log(1 - p_i) \right] - \frac{1}{2}\left(\frac{P_{\text{total}} - \mathbf{b}\cdot \mathbf{r}}{\sigma_P}\right)^2$$
   - Returns the highest-scoring appliance combination and estimated power.
4. **Authentication & Session Flow:**
   - Users click **Continue to secure sign in** → FastAPI `GET /auth/login` sets a double-submit `HttpOnly` CSRF cookie.
   - `POST /auth/login` validates CSRF and rate limits, authenticates against Supabase Auth, verifies the user's row in `public.admins`, encrypts tokens with Fernet into SQLite, and sets an `HttpOnly`, `SameSite=Strict` `nilm_admin_session` cookie.
   - Streamlit validates the session cookie over loopback `/internal/auth/session` (protected by `X-NILM-Session-API-Key`).

### 7.5 Implementation & Process
- **Database Schema (`supabase/schema.sql` & `supabase/migrations/`):** Defines `public.admins`, singleton `public.admin_settings`, and append-only `public.admin_audit`, protected by non-recursive `SECURITY DEFINER` helpers (`private.is_admin()`, `private.is_super_admin()`) and PostgreSQL `AFTER INSERT OR UPDATE OR DELETE` audit triggers.
- **Dashboard Pages (`frontend/app_pages/`):**
  - `login.py`: Secure sign-in redirect and password reset flow.
  - `dashboard.py`: Interactive `symbiote_toggle` cards (with inline Lucide SVGs), real-time disaggregation KPIs, `@st.fragment` energy cost calculator, threshold alert, CSV export, and 500-point ON/OFF load timeline.
  - `analytics.py`: Cached dataset KPIs, activation frequency bar chart, power histogram, and `@st.fragment` sample preview table.
  - `users.py`: Admin directory table; `super_admin` account provisioning (`POST /admin-users`), role updates, and full revocation (`DELETE /admin-users/{id}`).
  - `settings.py`: Persisted tariff (`₹/kWh`) and high-load threshold (`W`) settings with security control summary.

---

## 8. Results and Discussion

### 8.1 Model Evaluation Results
Evaluated on the 1,000-sample test split (20% of 5,000 synthetic rows) from `python -m backend.train_model`:

| Appliance | Rated Power (W) | Accuracy | Precision (ON) | Recall (ON) | F1-Score (ON) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Fan** | 75 | 0.89 | 0.74 | 0.81 | 0.77 |
| **Light** | 20 | 0.83 | 0.75 | 0.50 | 0.60 |
| **TV** | 120 | 0.82 | 0.58 | 0.89 | 0.70 |
| **Refrigerator** | 150 | 0.91 | 0.74 | 0.96 | 0.84 |
| **Washing Machine** | 500 | 1.00 | 1.00 | 1.00 | 1.00 |
| **AC** | 1,200 | 1.00 | 1.00 | 1.00 | 1.00 |

*Discussion:* High-wattage appliances (`Washing Machine` at 500 W and `AC` at 1,200 W) achieve 100% classification accuracy because their power signatures are cleanly separated from noise ($\sigma = 15\text{ W}$). Lower-wattage appliances (`Light` at 20 W, `Fan` at 75 W, `TV` at 120 W) overlap slightly under $\pm 15\text{ W}$ Gaussian noise, which is mitigated at runtime by the MAP combinatorial power-conservation likelihood.

### 8.2 Performance & Security Hardening Analysis

| Metric / Control | Before Optimization | After Optimization |
| :--- | :--- | :--- |
| **Model Pickle Size (`nilm_model.pkl`)** | 20,704,554 bytes (~20.7 MB) | 411,346 bytes (~401 KB, **-98%**) |
| **Single-Sample Inference Time** | 211.36 ms | ~59.93–61.44 ms (**~3.5x faster**) |
| **Automated Test Suite (`pytest -q`)** | 19 passed (parent-dir only) | **35 passed** from project root & parent |
| **Session Decryption Error Recovery** | `HTTP 503` UI lockout | Auto-cleans stale row → `401` re-auth |
| **Gateway Public Surface** | Streamlit only (port scan / auth issues) | Single-port ASGI proxy; `/internal/*` & `/admin-users` return `404` |
| **Browser Security Headers** | Nginx-only | `CSP`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `HSTS` |

### 8.3 Screenshots & Diagrams
*(Insert your captured application screenshots here before final submission/printing:)*

1. **Figure 8.1 — Secure Sign-In Page (`/auth/login`):** *(Insert screenshot)*
2. **Figure 8.2 — NILM Admin Dashboard & Appliance Disaggregation:** *(Insert screenshot)*
3. **Figure 8.3 — Dataset & Model Analytics View:** *(Insert screenshot)*
4. **Figure 8.4 — User Management & Audit-Protected Provisioning:** *(Insert screenshot)*

---

## 9. Conclusion

The **AI-Based Non-Intrusive Load Monitoring (NILM) System and Protected Admin Dashboard** was successfully designed, implemented, optimized, and deployed. Combining a compact multi-output Random Forest model with MAP combinatorial power scoring delivers accurate appliance-level disaggregation in ~60 ms per query using a ~401 KB model artifact. On the engineering and security side, isolating privileged Supabase service-role operations behind FastAPI, enforcing PostgreSQL RLS and trigger-driven auditing, encrypting sessions with Fernet behind `HttpOnly`/`SameSite=Strict` cookies, and unifying Streamlit and FastAPI behind a hardened ASGI gateway resulted in a production-ready system verified by 35 passing automated tests.

---

## 10. Future Scope

1. **Real Hardware Telemetry Integration:** Connect physical smart-meter sensors (ESP32 / PZEM-004T / MQTT or WebSockets) to replace simulated inputs with live household readings.
2. **Real-World NILM Datasets & Deep Learning:** Train Sequence-to-Point (Seq2Point) or Bi-LSTM models on public benchmarks (UK-DALE, REDD) to recognize variable-load and multi-state appliances (e.g., inverter ACs, microwaves, induction cooktops).
3. **Horizontal Session Scaling:** Replace local SQLite session storage with PostgreSQL or managed Redis when scaling beyond a single web container instance.
4. **Anomaly & Fault Detection:** Add automated alerts for abnormal standby power, motor stall currents, or unexpected appliance activity.

---

## 11. References / Bibliography

### Technical Documentation & Frameworks
1. **Streamlit Documentation** — Multipage apps, `@st.fragment`, `@st.cache_data`, and Custom Components v2: https://docs.streamlit.io
2. **Scikit-learn Documentation** — `RandomForestClassifier` and `MultiOutputClassifier`: https://scikit-learn.org/stable/
3. **FastAPI Documentation** — ASGI routing, form handling, and security dependencies: https://fastapi.tiangolo.com
4. **Supabase Documentation** — Authentication, PostgreSQL Row-Level Security (RLS), and PostgREST: https://supabase.com/docs
5. **Render Documentation** — Python Web Services and port binding: https://render.com/docs

### Books & Research Papers
*(Add any textbooks or academic NILM papers prescribed by your course, e.g., Hart, G. W. (1992), "Nonintrusive appliance load monitoring," Proceedings of the IEEE, if cited in your submission.)*

- 
- 

---

## 12. Appendix

### A. Project Directory Structure
```text
Home_Automation/
├── readme.md                              # This project report
└── NILM_Project/
    ├── pyproject.toml                     # Pytest & Python project metadata
    ├── requirements.txt                   # Bounded production dependencies
    ├── requirements-dev.txt               # Dev/test/audit dependencies
    ├── render.yaml                        # Render cloud deployment manifest
    ├── SECURITY.md                        # Security architecture & setup guide
    ├── .streamlit/config.toml             # Theme & loopback/XSRF settings
    ├── backend/
    │   ├── admin_api.py                   # FastAPI auth, sessions & provisioning
    │   ├── auth_service.py                # Supabase Auth & RBAC operations
    │   ├── auth_validators.py             # Input & origin allowlist validation
    │   ├── auth_templates.py              # Dark/light HTML login & logout views
    │   ├── env_loader.py                  # Local .env loader
    │   ├── gateway.py                     # Single-port ASGI proxy & supervisor
    │   ├── session_store.py               # Fernet-encrypted SQLite session store
    │   ├── appliances.py                  # Appliance wattage ratings
    │   ├── generate_data.py               # 5,000-row synthetic data generator
    │   ├── train_model.py                 # Model trainer + SHA-256 generator
    │   └── nilm_engine.py                 # Checksum-verified MAP inference
    ├── frontend/
    │   ├── app.py                         # Streamlit entrypoint & navigation
    │   ├── auth_guard.py                  # Server-side cookie/session guard
    │   ├── data_cache.py                  # TTL-cached Supabase reads
    │   ├── history.py                     # Bounded 500-point timeline helper
    │   ├── symbiote_toggle.py             # CCv2 toggle with inline SVGs
    │   ├── ui_theme.py                    # Plotly & appliance theme helpers
    │   └── app_pages/                     # login, dashboard, analytics, users, settings
    ├── supabase/
    │   ├── schema.sql                     # Full schema, RLS policies & triggers
    │   └── migrations/                    # Incremental hardening migrations
    ├── nginx/nilm-admin.conf              # Optional Nginx + OAuth2 Proxy template
    ├── scripts/check_secrets.py           # Pre-commit & CI credential scanner
    └── tests/                             # 35 unit, session & security tests
```

### B. Local Run & Test Commands
```bash
# 1. Run all unit & security tests (from NILM_Project/)
./venv/Scripts/python.exe -m pytest -q

# 2. Run secret scanner
./venv/Scripts/python.exe -m scripts.check_secrets

# 3. Start full application locally (from NILM_Project/ in Git Bash)
NILM_AUTH_PUBLIC_URL="http://127.0.0.1:8501" ./venv/Scripts/python.exe -m backend.gateway
```

### C. College Report Formatting Checklist (For Word / PDF Export)

| Element | Required Format |
| :--- | :--- |
| **Paper size** | A4 |
| **Font** | Times New Roman |
| **Body text** | 12 pt |
| **Main headings** | 16 pt, Bold |
| **Subheadings** | 14 pt, Bold |
| **Line spacing** | 1.5 |
| **Alignment** | Justified |
| **Margins** | 1 inch |
| **Page numbers** | Bottom centre or right |
| **Chapter headings** | Start on a new page |

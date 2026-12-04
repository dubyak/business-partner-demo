# Business Partner AI Demo

A demo AI business advisor for small business owners in Mexico. It pairs a single-file browser chat interface (`msme-assistant.html`) with a Python FastAPI/LangGraph multi-agent backend (`python-backend/`) and a lighter Node/Express API proxy (`backend/`).

![Chat screen](docs/images/chat.png)

## What You Can Do With It

- **Chat to onboard**: Walk through a conversational onboarding flow that captures business details and financials, or pick one of four demo personas (`pre_loan_tienda`, `active_loan_salon`, `past_due_food_cart`, `coaching_only_market`) to jump into a specific lifecycle stage.
- **Analyze business photos**: Drag and drop or attach storefront and inventory photos in chat for Claude vision analysis (cleanliness, organization, stock level, observations, and tips).
- **Get business coaching**: Receive tailored coaching suggestions based on business profile, photo insights, and goals, in English or Spanish, with optional browser voice input.
- **Walk through loan and servicing flows**: See risk scoring and demo loan offers, accept terms in the modal, and test post-disbursement servicing flows (disbursement status, payment schedules, repayments, and past-due recovery).
- **Parse financial documents**: Submit bank statements, payslips, utility bills, or tax forms to `/api/documents/upload` for KITA parsing and fraud signals.
- **View traces**: Inspect multi-agent spans, token usage, and prompts in Langfuse (both backends) or LangSmith (Node backend).

## Run It Locally

Clone the repository into a local folder:

```bash
git clone <repository-url>
cd business-partner-demo
```

`msme-assistant.html` defaults to `http://localhost:8080`, so run whichever backend you choose on port `8080`.

### Option A: Python Multi-Agent Backend (Full Features)

Requires Python 3.11+, an Anthropic API key, and a Supabase project (see [docs/database.md](docs/database.md) for applying `supabase/migrations/`).

```bash
cd python-backend
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `python-backend/.env` and set at minimum:

```bash
ANTHROPIC_API_KEY=YOUR_API_KEY
SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_SERVICE_ROLE_KEY=YOUR_SUPABASE_SERVICE_ROLE_KEY
PORT=8080
```

Start the server:

```bash
python main.py
```

### Option B: Node/Express Proxy Backend (No Database Required)

Requires Node.js 18+ and an Anthropic API key. Uses `system-instructions.md` as the local fallback prompt.

```bash
cd backend
npm install
cp env.example .env
```

Edit `backend/.env` to set `ANTHROPIC_API_KEY=YOUR_API_KEY` and `PORT=8080`, then start it:

```bash
npm start
```

### Open the Frontend

Open `msme-assistant.html` in your browser (or serve the root directory with `python3 -m http.server 8001` and visit `http://localhost:8001/msme-assistant.html`).

To point `msme-assistant.html` at a backend running on a different port or host, set `window.BACKEND_URL` before the main script runs:

```html
<script>
  window.BACKEND_URL = 'http://localhost:8000';
</script>
```

## Repository Layout

- `msme-assistant.html`: Single-file chat UI with photo upload, voice input, English/Spanish toggle, persona picker, and loan modal.
- `python-backend/`: FastAPI + LangGraph multi-agent backend (`onboarding`, `document`, `underwriting`, `servicing`, and `coaching` agents), Supabase persistence, demo personas, Langfuse tracing, and evaluation scripts.
- `backend/`: Node/Express proxy for Anthropic (and optional OpenAI) with Langfuse and LangSmith tracing.
- `system-instructions.md`: Fallback system prompt loaded by `backend/server.js`.
- `supabase/`: PostgreSQL migrations, storage policies, and local config for Supabase.
- `setup-supabase.sh`: Helper script to link a Supabase project and push migrations.
- `architecture-diagram.html`: Self-contained visual overview of the agent flow.
- `docs/`: Setup, architecture, database, observability, and deployment guides.

## Documentation

- [Local Setup](docs/setup.md)
- [Architecture and Agent Graph](docs/architecture.md)
- [Database (Supabase)](docs/database.md)
- [Observability (Langfuse and LangSmith)](docs/observability.md)
- [Deployment](docs/deployment.md)
- [Visual Architecture Diagram](architecture-diagram.html)

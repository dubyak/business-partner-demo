# Business Partner AI Demo

A prototype AI business advisor for small business owners in Mexico. It pairs a single-file browser chat interface (`msme-assistant.html`) with a FastAPI + LangGraph multi-agent backend (`python-backend/`) and a lighter Node/Express proxy (`backend/`) if you want to try the UI without setting up a database.

Everything in this repo uses synthetic personas, mock underwriting terms, and demo loan flows. Nothing here disburses real funds or connects to live customer data.

![Multi-agent architecture](docs/images/architecture.svg)

## What you can try

<table>
  <tr>
    <td width="300" valign="top">
      <img src="docs/images/chat.png" width="280" alt="Business Partner AI chat screen" />
    </td>
    <td valign="top">
      <ul>
        <li><strong>Conversational onboarding:</strong> Walk through a full business intake in English or Spanish, or jump into any lifecycle stage using four built-in demo personas.</li>
        <li><strong>Storefront photo analysis:</strong> Drag and drop or attach business photos in chat for Claude Vision review (cleanliness, organization, stock level, observations, and tips).</li>
        <li><strong>Tailored business coaching:</strong> Get practical coaching tied to the business profile, photo findings, and owner goals, with optional browser voice input.</li>
        <li><strong>Loan and servicing flows:</strong> Walk through risk scoring, a demo loan offer modal, disbursement status, payment schedules, and past-due recovery conversations.</li>
        <li><strong>Financial document parsing:</strong> Upload bank statements, payslips, utility bills, or tax forms to <code>/api/documents/upload</code> for KITA parsing and fraud signals.</li>
        <li><strong>Agent tracing:</strong> Inspect multi-agent spans, prompts, and token usage in Langfuse (both backends) or LangSmith (Node backend).</li>
      </ul>
    </td>
  </tr>
</table>

## How it works

Every chat turn enters the `business_partner` node in `python-backend/graph.py`. That node extracts profile details, runs Claude Vision on any attached photos, tracks onboarding tasks, and routes to one of four specialist agents when needed. Each specialist writes back into the shared `BusinessPartnerState` and returns to `business_partner`, so the owner always talks to one consistent advisor.

```mermaid
flowchart LR
  ui["Browser Chat UI<br/>msme-assistant.html"] <--> bp["business_partner<br/>Orchestrator &amp; Vision"]
  bp -->|documents| doc["document<br/>KITA parsing &amp; fraud"]
  bp -->|scoring &amp; offer| uw["underwriting<br/>Risk score &amp; demo offer"]
  bp -->|active / past due| srv["servicing<br/>Payments &amp; recovery"]
  bp -->|growth tips| coach["coaching<br/>Tailored advice"]
  doc --> bp
  uw --> bp
  srv --> bp
  coach --> bp
  bp -.-> store[("Supabase &amp; Langfuse<br/>State, persistence, traces")]
```

Four pre-configured personas in `python-backend/personas.py` let you test different stages without starting from scratch:

| Persona | Lifecycle stage | Demo scenario |
| --- | --- | --- |
| `pre_loan_tienda` | Onboarding | Corner shop in Mexico City exploring an inventory loan |
| `active_loan_salon` | Post-disbursement | Beauty salon in Guadalajara with an active loan and payment schedule |
| `past_due_food_cart` | Delinquent | Street food cart in Monterrey 10 days past due looking for recovery options |
| `coaching_only_market` | Coaching only | Market stall in Puebla looking for business advice without credit |

## Run it locally

Clone the repo:

```bash
git clone https://github.com/dubyak/business-partner-demo.git
cd business-partner-demo
```

`msme-assistant.html` defaults to `http://localhost:8080`, so run either backend on port `8080`.

### Option A: Python multi-agent backend (full features)

Requires Python 3.11+, an Anthropic API key, and a Supabase project (see [docs/database.md](docs/database.md) for applying `supabase/migrations/`).

```bash
cd python-backend
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Set the required values in `python-backend/.env`:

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

### Option B: Node/Express proxy backend (no database required)

Requires Node.js 18+ and an Anthropic API key. Uses `system-instructions.md` as the local fallback prompt.

```bash
cd backend
npm install
cp env.example .env
```

Set `ANTHROPIC_API_KEY=YOUR_API_KEY` and `PORT=8080` in `backend/.env`, then start it:

```bash
npm start
```

### Open the chat UI

Open `msme-assistant.html` directly in your browser, or serve the root directory locally:

```bash
python3 -m http.server 8001
```

Then visit `http://localhost:8001/msme-assistant.html`. To point the UI at a different backend URL, set `window.BACKEND_URL` before the main script runs:

```html
<script>
  window.BACKEND_URL = 'http://localhost:8000';
</script>
```

## Repository layout

- `msme-assistant.html`: Single-file chat UI with photo upload, voice input, EN/ES toggle, persona picker, and loan modal.
- `python-backend/`: FastAPI + LangGraph multi-agent backend (`onboarding`, `document`, `underwriting`, `servicing`, `coaching`), Supabase persistence, demo personas, Langfuse tracing, and eval scripts.
- `backend/`: Node/Express proxy for Anthropic (and optional OpenAI) with Langfuse and LangSmith tracing.
- `system-instructions.md`: Fallback system prompt for `backend/server.js`.
- `supabase/`: PostgreSQL migrations, storage policies, and local Supabase config.
- `architecture-diagram.html`: Interactive browser overview of the agent flow.
- `docs/`: Guides for [setup](docs/setup.md), [architecture](docs/architecture.md), [database](docs/database.md), [observability](docs/observability.md), and [deployment](docs/deployment.md).

Licensed under the [MIT license](LICENSE).

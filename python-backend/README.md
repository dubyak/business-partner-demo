# Python Multi-Agent Backend

FastAPI backend (`main.py`) that runs the LangGraph multi-agent workflow (`graph.py`) with Supabase persistence (`db.py`), KITA document parsing (`agents/document_agent.py`), demo personas (`personas.py`), and Langfuse tracing (`langfuse_config.py`).

## Endpoints

- `GET /health`: Health check.
- `GET /api/personas`: Lists the four demo personas (`pre_loan_tienda`, `active_loan_salon`, `past_due_food_cart`, `coaching_only_market`).
- `POST /api/chat`: Main chat endpoint accepting Anthropic-style text and multimodal image messages plus `session_id`, `user_id`, and optional `persona_id`.
- `POST /api/documents/upload`: Uploads a document file or `file_url` for KITA parsing and fraud checks (`bank_statement`, `payslip`, `utility_bill`, `credit_report`, `tax_form`, `generic`).
- `GET /api/documents/{document_id}/summary`: Returns parsed financial summary metrics for a processed bank statement.

## Local Setup

```bash
cd python-backend
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `python-backend/.env` with your keys:

```bash
ANTHROPIC_API_KEY=YOUR_API_KEY
SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_SERVICE_ROLE_KEY=YOUR_SUPABASE_SERVICE_ROLE_KEY
PORT=8080
ENVIRONMENT=development

# Optional
LANGFUSE_SECRET_KEY=YOUR_LANGFUSE_SECRET_KEY
LANGFUSE_PUBLIC_KEY=YOUR_LANGFUSE_PUBLIC_KEY
LANGFUSE_BASE_URL=https://cloud.langfuse.com
KITA_API_KEY=YOUR_KITA_API_KEY
```

Start the server:

```bash
python main.py
```

If `PORT` is unset, `main.py` defaults to `8000`. Set `PORT=8080` to match the default `BACKEND_URL` in `../msme-assistant.html`, or set `window.BACKEND_URL` in the frontend.

## Layout

- `main.py`: FastAPI routes and request tracing.
- `graph.py`: LangGraph `StateGraph` definition (`business_partner`, `document`, `underwriting`, `servicing`, `coaching`) and checkpointer (`SqliteSaver` or `MemorySaver`).
- `state.py`: Shared `BusinessPartnerState`, `PhotoInsight`, and `LoanOffer` TypedDicts.
- `agents/`: Active agents (`onboarding_agent.py`, `document_agent.py`, `underwriting_agent.py`, `servicing_agent.py`, `coaching_agent.py`) plus legacy reference modules (`conversation_agent.py`, `vision_agent.py`).
- `db.py`: Supabase persistence helpers.
- `personas.py` and `api/personas.py`: Demo persona state presets.
- `langfuse_config.py` and `langfuse_callbacks.py`: Langfuse client setup and LangChain callback handler.
- `setup-langfuse-prompts.py`, `update-langfuse-prompts.py`, `archive-unused-prompts.py`: Langfuse prompt scripts.
- `eval_datasets.py`, `evaluators.py`, `run_evals.py`: Multi-turn evaluation suite.

## Scripts and Tests

```bash
# Verify Supabase connectivity and tables
python test-supabase-connection.py

# Run smoke tests (update API_URL in scripts if running on port 8080)
./test-chat.sh
./test-full-flow.sh
./test-db-integration.sh

# Run evaluations
python run_evals.py --quick
```

## More Documentation

- [Local Setup](../docs/setup.md)
- [Architecture and Agent Graph](../docs/architecture.md)
- [Database (Supabase)](../docs/database.md)
- [Observability (Langfuse and LangSmith)](../docs/observability.md)
- [Deployment](../docs/deployment.md)

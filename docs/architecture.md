# Architecture

The repository contains a browser chat client and two backend implementations of an AI business advisor for small business owners in Mexico. An interactive visual overview is also available in [architecture-diagram.html](../architecture-diagram.html).

## High-Level Components

1. **Frontend (`msme-assistant.html`)**
   - Single-file HTML/CSS/JS chat interface.
   - Supports text chat, English/Spanish language switching, drag-and-drop or file-picker photo uploads (sent as base64 image blocks), browser speech recognition (`SpeechRecognition` / `webkitSpeechRecognition`), demo persona selection (`GET /api/personas`), and an interactive loan offer modal.
   - Persists a browser `session_id` in `localStorage`.

2. **Python Multi-Agent Backend (`python-backend/`)**
   - FastAPI server (`main.py`) exposing:
     - `GET /health`
     - `GET /api/personas` (via `api/personas.py`)
     - `POST /api/chat`
     - `POST /api/documents/upload`
     - `GET /api/documents/{document_id}/summary`
   - Runs a compiled LangGraph `StateGraph` (`graph.py`) with shared typed state (`state.py`), Supabase persistence (`db.py`), and Langfuse tracing (`langfuse_config.py`, `langfuse_callbacks.py`).

3. **Node/Express Proxy Backend (`backend/`)**
   - Lightweight single-turn/multi-turn proxy (`backend/server.js`) exposing `GET /health` and `POST /api/chat`.
   - Fetches the `business-partner-system` prompt from Langfuse (cached for 60 seconds) and falls back to `system-instructions.md` at the repo root.
   - Supports Anthropic (`claude-sonnet-4-20250514` by default) or OpenAI (when `provider: "openai"` or a `gpt` model name is passed).
   - Logs traces to Langfuse and optionally LangSmith.

## LangGraph Workflow (`python-backend/graph.py`)

Every turn enters at the `business_partner` node, conditionally routes to a specialist node, and loops back to `business_partner` to integrate specialist outputs into the customer-facing reply:

```text
START
  |
  v
business_partner (OnboardingAgent)
  |
  +-- pending documents / next_agent == "document"     --> document (DocumentAgent) ----+
  +-- next_agent == "underwriting"                     --> underwriting ----------------+
  +-- next_agent == "servicing"                        --> servicing -------------------+
  +-- next_agent == "coaching"                         --> coaching --------------------+
  +-- otherwise                                        --> END                          |
                                                                                        |
  <-------------------------------------------------------------------------------------+
```

### Active Agents

All active agents live under `python-backend/agents/`:

- **Business Partner / Onboarding (`onboarding_agent.py`, graph node `business_partner`)**: The customer-facing orchestrator. Extracts structured business profile and financial details from conversation history, analyzes uploaded business photos using Claude Sonnet 4 vision, tracks onboarding tasks, sets `next_agent` for routing, and writes the final response.
- **Document (`document_agent.py`, graph node `document`)**: Integrates with the KITA SDK (when `KITA_API_KEY` is configured) to parse uploaded financial documents (`bank_statement`, `payslip`, `bill`/`utility_bill`, `credit_report`, `bir_2303`, `generic`), extract transaction/balance metrics, run fraud checks, and generate risk signals for underwriting.
- **Underwriting (`underwriting_agent.py`, graph node `underwriting`)**: Background agent that scores business profile, photo insights, and document risk signals (0-100 risk score and `low`/`medium`/`high` tier), generates a demo loan offer (5,000 pesos, 45 days, 3 installments of 1,850 pesos, 11% flat rate), and saves the application to Supabase when configured.
- **Servicing (`servicing_agent.py`, graph node `servicing`)**: Handles post-acceptance loan servicing flows (mocked disbursement, payment schedules, repayment methods, repayment impact explanations, and past-due recovery conversations).
- **Coaching (`coaching_agent.py`, graph node `coaching`)**: Background agent that generates specific business coaching tips based on business profile, photo insights, and goals, returning advice in state for `business_partner` to deliver.

`conversation_agent.py` and `vision_agent.py` remain in `python-backend/agents/` as legacy reference modules; their responsibilities were merged into `onboarding_agent.py`.

## Shared State (`python-backend/state.py`)

`BusinessPartnerState` is a `TypedDict` shared across all graph nodes:

- **Conversation and session**: `messages` (merged via LangGraph `add_messages`), `session_id`, `user_id`, `conversation_id`, `persona_id`.
- **Business profile**: `business_name`, `business_type`, `location`, `years_operating`, `num_employees`, `monthly_revenue`, `monthly_expenses`, `loan_purpose`.
- **Photos**: `photos` (base64 strings) and `photo_insights` (`PhotoInsight` records with cleanliness/organization scores, stock level, layout type, authenticity/duplicate flags, observations, and tips).
- **Underwriting**: `risk_score`, `risk_tier`, `key_risk_factors`, `key_strengths`, `loan_offer`.
- **Lifecycle and task tracking**:
  - `phase`: `"onboarding"`, `"offer"`, `"post_disbursement"`, or `"delinquent"`.
  - `required_tasks`: `confirm_eligibility`, `capture_business_profile`, `capture_business_financials`, `capture_business_photos`, `photo_analysis_complete`.
  - `completed_tasks`, `info_complete`, `photos_received`, `loan_offered`, `loan_accepted`, `next_agent`.
- **Servicing**: `servicing_type`, `disbursement_status`, `disbursement_info`, `repayment_status`, `repayment_info`, `repayment_method`, `payment_schedule`, `repayment_impact_explanation`, `recovery_status`, `recovery_info`, `recovery_response`, `bank_account`.
- **Coaching and documents**: `coaching_advice`, `pending_documents`, `document_results`, `document_risk_signals`, `documents_processed`.

## Checkpointing and Memory

`graph.py` compiles the workflow with a LangGraph checkpointer keyed by `thread_id = session_id`:

- Uses `SqliteSaver` (configured via `LANGRAPH_CHECKPOINT_DB`, default `checkpoints.db`) if `langgraph.checkpoint.sqlite` is installed.
- Falls back to `MemorySaver` (in-memory only, cleared on server restart) otherwise.

In `onboarding_agent.py`, the model output limit is set to `max_tokens=4096`, and conversation history sent to Claude is capped at the last 500 messages.

## Demo Personas (`python-backend/personas.py`)

Four pre-configured personas let you jump directly into different lifecycle phases from the frontend modal:

| Persona ID | Phase | Scenario |
|---|---|---|
| `pre_loan_tienda` | `onboarding` | Corner shop in Mexico City exploring a loan for inventory |
| `active_loan_salon` | `post_disbursement` | Beauty salon in Guadalajara with an active loan and payment schedule |
| `past_due_food_cart` | `delinquent` | Street food cart in Monterrey 10 days past due needing recovery options |
| `coaching_only_market` | `post_disbursement` | Market stall in Puebla looking for business coaching without credit |

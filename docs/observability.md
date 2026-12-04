# Observability and Prompt Management

Both backends integrate with Langfuse for tracing and versioned prompt management. The Node/Express backend also supports LangSmith tracing in parallel.

## Langfuse Setup

1. Create a project in Langfuse (cloud or self-hosted) and copy your public key and secret key from **Settings > API Keys**.
2. Add the variables to `python-backend/.env` or `backend/.env`:

   ```bash
   LANGFUSE_SECRET_KEY=YOUR_LANGFUSE_SECRET_KEY
   LANGFUSE_PUBLIC_KEY=YOUR_LANGFUSE_PUBLIC_KEY
   LANGFUSE_BASE_URL=https://cloud.langfuse.com
   ```

   Optional Python backend controls (`python-backend/langfuse_config.py`):

   ```bash
   LANGFUSE_ENABLED=true
   LANGFUSE_SAMPLE_RATE=1.0
   ENVIRONMENT=development
   APP_VERSION=2.0.0
   ```

If `LANGFUSE_SECRET_KEY` or `LANGFUSE_PUBLIC_KEY` is omitted, tracing is disabled and the agents use their built-in fallback prompts.

### What Gets Traced

**Python backend (`python-backend/`)**:
- Uses `@observe` decorators and `propagate_attributes` (`user_id`, `session_id`, `tags`, `metadata`) so every nested span inherits session context.
- Base64 image payloads are redacted by `_sanitize_messages_for_langfuse()` in `main.py` before being logged, keeping only the `media_type` metadata.
- Trace hierarchy per chat turn:
  - `business-partner-chat` (root)
    - `process-chat-request`
      - `get-or-create-conversation` / `db-get-or-create-conversation`
      - `load-existing-state`
      - `invoke-graph`
        - `graph-node-business-partner` (and LLM callback `onboarding-llm-call`)
        - `graph-routing`
        - `graph-node-document` (when documents are queued)
        - `graph-node-underwriting` (when underwriting runs)
        - `graph-node-servicing` (when servicing runs)
        - `graph-node-coaching` (when coaching runs)
      - `save-messages` / `db-save-messages`
- Document endpoints also emit `document-upload` and `document-summary` observations.

**Node backend (`backend/server.js`)**:
- Creates a `business-partner-chat` trace per `/api/chat` call with a nested `anthropic-api-call` generation recording model, token usage, latency, stop reason, and prompt source (`langfuse` or `file`).

## Prompt Management in Langfuse

Agents fetch published prompts from Langfuse and cache them in memory for 60 seconds. If a prompt is missing or Langfuse is unreachable, each agent falls back to its local prompt (`system-instructions.md` in Node, hardcoded fallback strings in Python).

### Prompt Names Read by the Code

| Component | Default Prompt Name | Override Env Var |
|---|---|---|
| Python `OnboardingAgent` (`business_partner` node) | `business-partner-agent-system` | `LANGFUSE_BUSINESS_PARTNER_PROMPT_NAME` |
| Python `UnderwritingAgent` | `underwriting-agent-system` | `LANGFUSE_UNDERWRITING_PROMPT_NAME` |
| Python `ServicingAgent` | `servicing-agent-system` | `LANGFUSE_SERVICING_PROMPT_NAME` |
| Python `CoachingAgent` | `coaching-agent-system` | `LANGFUSE_COACHING_PROMPT_NAME` |
| Node proxy (`backend/server.js`) | `business-partner-system` | `LANGFUSE_PROMPT_NAME` |

Prompts must be **Published** (not Draft) in Langfuse to be fetched at runtime.

### Helper Scripts (`python-backend/`)

- `python setup-langfuse-prompts.py`: Creates the four active Python agent prompts in Langfuse.
- `python update-langfuse-prompts.py`: Pushes updated versions of prompts to Langfuse.
- `python archive-unused-prompts.py`: Archives legacy prompt names (`business-partner-system`, `vision-agent-system`, `onboarding-agent-system`) if you only use the Python multi-agent setup.
- `python check_langfuse_traces.py` / `python check_langfuse_traces_cli.py`: Inspect recent traces from the terminal.

For the Node backend:

```bash
cd backend
node test-langfuse.js
```

## Evaluations (`python-backend/`)

The Python backend includes evaluation datasets (`eval_datasets.py`), scoring helpers (`evaluators.py`), and a runner (`run_evals.py`) for checking state extraction, avoiding repeated questions, and routing accuracy:

```bash
cd python-backend
python run_evals.py --quick
python run_evals.py --dataset looping
python run_evals.py
```

## LangSmith Setup (Node Backend)

`backend/server.js` logs runs to LangSmith whenever `LANGSMITH_API_KEY` is set. LangSmith runs alongside Langfuse and is completely optional.

1. Create an API key at [smith.langchain.com](https://smith.langchain.com) (**Settings > API Keys**) and create a project (default name: `business-partner-demo`).
2. Add the variables to `backend/.env`:

   ```bash
   LANGSMITH_API_KEY=YOUR_LANGSMITH_API_KEY
   LANGSMITH_PROJECT=business-partner-demo
   # LANGSMITH_ENDPOINT=https://api.smith.langchain.com
   ```

3. Verify connectivity:

   ```bash
   cd backend
   node test-langsmith.js
   ```

When enabled, each `/api/chat` request creates a `chain` run tagged with `anthropic`, `claude`, and `business-partner`, recording inputs, outputs, token usage, latency, and errors. Remove or unset `LANGSMITH_API_KEY` to disable it.

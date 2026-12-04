# Local Setup

This project has a single-file browser frontend (`msme-assistant.html`) and two interchangeable backends:

- `python-backend/`: FastAPI server running the LangGraph multi-agent workflow, demo personas, Supabase persistence, KITA document parsing, and Langfuse tracing.
- `backend/`: Node/Express proxy that forwards chat requests to Anthropic (or OpenAI when using a `gpt` model name), loads `system-instructions.md` as a fallback prompt, and traces calls to Langfuse and LangSmith.

`msme-assistant.html` defaults to `http://localhost:8080`. Run whichever backend you choose on port `8080`, or override the frontend URL with `window.BACKEND_URL`.

## Prerequisites

- Python 3.11+ (for `python-backend/`)
- Node.js 18+ (for `backend/`)
- An Anthropic API key (`ANTHROPIC_API_KEY`)
- A Supabase project (`SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`) when running `python-backend/`
- Optional: Langfuse keys (either backend), LangSmith API key (`backend/`), KITA API key (`python-backend/` document upload)

## Option 1: Run the Python Multi-Agent Backend

1. Create a virtual environment and install dependencies:

   ```bash
   cd python-backend
   python3 -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. Create `.env` from `.env.example` and fill in your credentials:

   ```bash
   cp .env.example .env
   ```

   Key variables in `python-backend/.env`:

   ```bash
   ANTHROPIC_API_KEY=YOUR_ANTHROPIC_API_KEY
   SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
   SUPABASE_SERVICE_ROLE_KEY=YOUR_SUPABASE_SERVICE_ROLE_KEY

   # Set to 8080 to match msme-assistant.html defaults (main.py defaults to 8000 if unset)
   PORT=8080
   ENVIRONMENT=development

   # Optional: Langfuse tracing and prompt management
   LANGFUSE_SECRET_KEY=YOUR_LANGFUSE_SECRET_KEY
   LANGFUSE_PUBLIC_KEY=YOUR_LANGFUSE_PUBLIC_KEY
   LANGFUSE_BASE_URL=https://cloud.langfuse.com

   # Optional: KITA document parsing (/api/documents/upload)
   KITA_API_KEY=YOUR_KITA_API_KEY
   ```

   If you have not applied the Supabase schema yet, see [database.md](database.md).

3. Start the server:

   ```bash
   python main.py
   ```

4. Verify it responds:

   ```bash
   curl http://localhost:8080/health
   ```

   Expected response:

   ```json
   {"status":"ok","message":"Business Partner AI (Python/LangGraph) is running","version":"2.0.0"}
   ```

## Option 2: Run the Node/Express Proxy Backend

1. Install dependencies:

   ```bash
   cd backend
   npm install
   ```

2. Copy `env.example` (or `.env.example`) to `.env` and set your keys:

   ```bash
   cp env.example .env
   ```

   Minimum variables in `backend/.env`:

   ```bash
   ANTHROPIC_API_KEY=YOUR_ANTHROPIC_API_KEY
   PORT=8080
   ```

   Optional variables for `backend/.env`:

   ```bash
   OPENAI_API_KEY=YOUR_OPENAI_API_KEY
   LANGFUSE_SECRET_KEY=YOUR_LANGFUSE_SECRET_KEY
   LANGFUSE_PUBLIC_KEY=YOUR_LANGFUSE_PUBLIC_KEY
   LANGFUSE_BASE_URL=https://cloud.langfuse.com
   LANGFUSE_PROMPT_NAME=business-partner-system
   LANGSMITH_API_KEY=YOUR_LANGSMITH_API_KEY
   LANGSMITH_PROJECT=business-partner-demo
   ```

3. Start the server:

   ```bash
   npm start
   ```

   Or with auto-reload:

   ```bash
   npm run dev
   ```

   The Node backend also serves a static copy of the chat UI from `backend/public/index.html` at `http://localhost:8080/` (using a relative `/api/chat` path). Note that `backend/` does not implement `/api/personas`, so the persona picker in `msme-assistant.html` will automatically close and start a fresh chat when pointed at the Node proxy.

## Open the Frontend

Open `msme-assistant.html` directly in a browser, or serve the repository root with a static HTTP server:

```bash
python3 -m http.server 8001
```

Then open `http://localhost:8001/msme-assistant.html`.

### Pointing the Frontend at Another Backend URL

`msme-assistant.html` reads `window.BACKEND_URL` before falling back to `http://localhost:8080`:

```javascript
const BACKEND_URL = (window.BACKEND_URL || 'http://localhost:8080').replace(/\/+$/, '');
```

To point it at a backend running on port `8000` or on a remote host, set `window.BACKEND_URL` in a script tag before the main script runs, or edit that line directly.

## Smoke Tests

With the Python backend running on port `8000` (or after updating the URL in the script):

```bash
cd python-backend
./test-chat.sh
./test-full-flow.sh
./test-db-integration.sh
```

For Node observability checks:

```bash
cd backend
node test-langfuse.js
node test-langsmith.js
```

## Troubleshooting

- **`SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set`**: `python-backend/db.py` validates both variables at import time. Make sure `python-backend/.env` contains valid Supabase credentials.
- **Persona modal disappears on load**: `msme-assistant.html` calls `GET {BACKEND_URL}/api/personas` on page load. If the backend is not reachable on port `8080` or you are running the Node proxy (which has no `/api/personas` route), the modal closes and lets you chat directly.
- **401 from Anthropic**: Confirm `ANTHROPIC_API_KEY` is set in the active backend's `.env` file and restart the server.
- **Voice input unavailable**: Browser speech recognition uses `window.SpeechRecognition` or `window.webkitSpeechRecognition`. Use Chrome, Edge, or Safari and allow microphone access.

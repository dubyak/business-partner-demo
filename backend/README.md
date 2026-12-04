# Node/Express Backend Proxy

Lightweight Express server (`server.js`) that proxies chat requests from `msme-assistant.html` to the Anthropic Messages API (or OpenAI Chat Completions when a `gpt` model name or `provider: "openai"` is passed), keeping API keys off the client.

## Endpoints

- `GET /health`: Returns `{ "status": "ok", "message": "Business Partner API is running" }`.
- `POST /api/chat`: Accepts `{ model, max_tokens, system, messages, sessionId, userId, provider }` and returns a normalized Anthropic-style response.
- `GET *`: Serves `public/index.html` for non-API routes.

## Local Setup

```bash
cd backend
npm install
cp env.example .env
```

Set your credentials in `backend/.env`:

```bash
ANTHROPIC_API_KEY=YOUR_API_KEY
PORT=8080

# Optional
OPENAI_API_KEY=YOUR_OPENAI_API_KEY
LANGFUSE_SECRET_KEY=YOUR_LANGFUSE_SECRET_KEY
LANGFUSE_PUBLIC_KEY=YOUR_LANGFUSE_PUBLIC_KEY
LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGFUSE_PROMPT_NAME=business-partner-system
LANGSMITH_API_KEY=YOUR_LANGSMITH_API_KEY
LANGSMITH_PROJECT=business-partner-demo
```

Start the server:

```bash
npm start
# or with auto-reload:
npm run dev
```

`server.js` defaults to port `3000` if `PORT` is unset. Set `PORT=8080` to match the default `BACKEND_URL` in `../msme-assistant.html`, or open `http://localhost:3000/` to use the bundled copy in `public/index.html`.

## System Prompt Resolution

When a request does not pass an explicit `system` prompt, `server.js` attempts to fetch `LANGFUSE_PROMPT_NAME` (default `business-partner-system`) from Langfuse with a 60-second cache. If Langfuse is not configured or unreachable, it falls back to `../system-instructions.md`.

## Observability Verification

```bash
node test-langfuse.js
node test-langsmith.js
```

## More Documentation

- [Local Setup](../docs/setup.md)
- [Observability (Langfuse and LangSmith)](../docs/observability.md)
- [Deployment](../docs/deployment.md)

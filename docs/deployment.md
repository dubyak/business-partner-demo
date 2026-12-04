# Deployment

The repository includes deployment configs for running the Python multi-agent backend as a persistent web service (recommended for stateful LangGraph checkpointing) and for deploying the Node/Express proxy.

## Required Environment Variables

For `python-backend/`:

```bash
ANTHROPIC_API_KEY=YOUR_ANTHROPIC_API_KEY
SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_SERVICE_ROLE_KEY=YOUR_SUPABASE_SERVICE_ROLE_KEY
PORT=8000

# Optional
LANGFUSE_SECRET_KEY=YOUR_LANGFUSE_SECRET_KEY
LANGFUSE_PUBLIC_KEY=YOUR_LANGFUSE_PUBLIC_KEY
LANGFUSE_BASE_URL=https://cloud.langfuse.com
KITA_API_KEY=YOUR_KITA_API_KEY
ENVIRONMENT=production
```

For `backend/` (Node proxy):

```bash
ANTHROPIC_API_KEY=YOUR_ANTHROPIC_API_KEY
PORT=3000

# Optional
OPENAI_API_KEY=YOUR_OPENAI_API_KEY
LANGFUSE_SECRET_KEY=YOUR_LANGFUSE_SECRET_KEY
LANGFUSE_PUBLIC_KEY=YOUR_LANGFUSE_PUBLIC_KEY
LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGSMITH_API_KEY=YOUR_LANGSMITH_API_KEY
LANGSMITH_PROJECT=business-partner-demo
```

## Deploying the Python Backend

Stateful LangGraph workflows work best on long-running container or VM hosts rather than short-lived serverless functions.

### Railway

Root configs `railway.toml` and `nixpacks.toml` are set up to install `python-backend/requirements.txt` and run `python main.py`:

```bash
railway login
railway init
railway up
```

Set the required environment variables in the Railway dashboard (or via `railway variables set`), generate a public domain under **Settings > Networking**, and verify:

```bash
curl https://YOUR_BACKEND_HOST/health
```

### Render

`python-backend/render.yaml` defines a Python web service:

- **Root Directory**: `python-backend`
- **Build Command**: `pip install -r requirements.txt`
- **Start Command**: `python main.py`

Create a new Web Service in Render connected to your repository, add the required environment variables (`ANTHROPIC_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, plus optional Langfuse/KITA keys), and deploy.

### Fly.io

`python-backend/fly.toml` and `python-backend/Dockerfile` target port `8000`:

```bash
cd python-backend
fly launch --no-deploy
fly secrets set \
  ANTHROPIC_API_KEY=YOUR_ANTHROPIC_API_KEY \
  SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co \
  SUPABASE_SERVICE_ROLE_KEY=YOUR_SUPABASE_SERVICE_ROLE_KEY
fly deploy
```

### Docker

Build and run `python-backend/Dockerfile` on any container platform:

```bash
cd python-backend
docker build -t business-partner-ai .
docker run -p 8000:8000 \
  -e ANTHROPIC_API_KEY=YOUR_ANTHROPIC_API_KEY \
  -e SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co \
  -e SUPABASE_SERVICE_ROLE_KEY=YOUR_SUPABASE_SERVICE_ROLE_KEY \
  business-partner-ai
```

## Deploying the Node/Express Backend

`backend/railway.toml` runs `npm start` inside `backend/`. You can deploy `backend/` to Railway or any Node 18+ host by setting the root directory to `backend`, adding `ANTHROPIC_API_KEY` (and optional Langfuse/LangSmith keys), and running `npm start`.

Because `backend/server.js` also serves `backend/public/index.html` on `/` and calls `/api/chat` on the same origin, deploying `backend/` alone gives you both the proxy and a basic frontend.

## Hosting the Frontend (`msme-assistant.html`)

`msme-assistant.html` is a standalone static HTML file that can be hosted on any static host (GitHub Pages, Cloudflare Pages, Netlify, or S3).

Point it at your deployed backend by setting `window.BACKEND_URL` before the main script runs (or updating the default `BACKEND_URL` line in `msme-assistant.html`):

```html
<script>
  window.BACKEND_URL = 'https://YOUR_BACKEND_HOST';
</script>
```

Before deploying to production, restrict `allow_origins` in `python-backend/main.py` (currently `"*"`) to your frontend domain.

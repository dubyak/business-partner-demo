# Database (Supabase)

The Python backend (`python-backend/db.py`) persists conversations, messages, loan applications, and servicing records to Supabase (PostgreSQL). Both `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` must be set in `python-backend/.env` before starting `python main.py`.

## Schema and Migrations

All database migrations live under `supabase/migrations/`:

1. `20241117000000_initial_schema.sql`
   - Tables: `user_profiles`, `conversations`, `messages`, `business_profiles`, `loan_applications`, `photo_analyses`.
   - Enables Row Level Security (RLS) with per-user policies, indexes, and timestamp triggers (`update_updated_at_column`, `update_conversation_last_message`).
2. `20241117000001_storage_policies.sql`
   - Configures the photo storage bucket and RLS policies for uploads.
3. `20241118000000_servicing_tables.sql`
   - Tables: `loans`, `disbursements`, `repayments`, `recovery_conversations`.
4. `20241126000000_demo_user_helper.sql`
   - Creates the `create_demo_user(user_uuid UUID)` RPC function (granted to `service_role`) so demo sessions with non-auth user IDs (such as `"demo-user"`) can satisfy foreign-key constraints against `auth.users`.

## Provisioning a Supabase Project

### Automated Setup

Run the helper script from the repository root:

```bash
./setup-supabase.sh
```

The script checks for the Supabase CLI, logs you in, creates or links a project, pushes `supabase/migrations/`, and prints where to fetch your API keys.

### Manual CLI Setup

```bash
# Install Supabase CLI (macOS or npm)
brew install supabase/tap/supabase
# or: npm install -g supabase

# Authenticate and link your project
supabase login
supabase link --project-ref YOUR_PROJECT_REF

# Push all migrations
supabase db push

# Fetch project API keys
supabase projects api-keys --project-ref YOUR_PROJECT_REF
```

Add the credentials to `python-backend/.env`:

```bash
SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_SERVICE_ROLE_KEY=YOUR_SUPABASE_SERVICE_ROLE_KEY
```

### Applying the Demo User Migration Directly

If you already applied the initial tables and only need `create_demo_user()` via direct Postgres connection:

```bash
cd python-backend
export SUPABASE_PROJECT_REF=YOUR_PROJECT_REF
export SUPABASE_DB_PASSWORD=YOUR_DB_PASSWORD
python apply_demo_user_migration.py
```

Alternatively, copy the SQL from `supabase/migrations/20241126000000_demo_user_helper.sql` into the Supabase SQL Editor and run it.

## Local Development with Supabase CLI

You can run Supabase locally with Docker:

```bash
supabase start
supabase db reset
```

Local services default to:
- API: `http://localhost:54321`
- Studio: `http://localhost:54323`
- Inbucket (email testing): `http://localhost:54324`

An optional `supabase/seed.sql` is included for local test data.

## How `python-backend/db.py` Uses Supabase

- **Active on every chat turn (`main.py`)**:
  - `get_or_create_conversation(user_id, session_id)`: Maps string user IDs to deterministic UUIDv5 values, calls `create_demo_user` via RPC, and creates or fetches a `conversations` row.
  - `save_messages(conversation_id, messages)`: Appends new user and assistant messages to `messages`.
- **Active during underwriting and servicing**:
  - `save_loan_application(conversation_id, state)` (called by `underwriting_agent.py`).
  - `update_loan_status(conversation_id, status)` (called by `servicing_agent.py`).
- **Additional helpers available in `db.py`**:
  - `get_conversation_history`, `save_business_profile`, `save_photo_analysis`, `create_loan_from_application`, `save_disbursement`, `save_repayment`, `get_or_create_recovery_conversation`, `update_recovery_conversation`.

## Verification

Check database connectivity and table presence:

```bash
cd python-backend
python test-supabase-connection.py
```

With the Python backend running, test end-to-end persistence:

```bash
cd python-backend
./test-db-integration.sh
```

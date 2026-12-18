# Natural-language MySQL database assistant

A React chat workspace backed by FastAPI. Database operations are requested
through natural-language chat; the frontend only displays conversational
answers and non-sensitive connection context.

## Requirements

- Python 3.12
- Node.js and npm
- MySQL 8 for connecting to a target database (optional for local UI/API
  development)

The application metadata database defaults to SQLite. The LLM defaults to a
local mock; real multilingual embeddings are used by default and downloaded
when not already cached. Set `USE_MOCK_EMBEDDINGS=true` for offline tests or
development.

## Run locally on Windows

For one-click startup from the project root, run `start-system.bat`. It applies
backend migrations, opens the backend and frontend in separate command windows,
and opens the frontend URL in your browser. Install project dependencies first.

### Backend

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8077
```

The API is available at `http://127.0.0.1:8077`; interactive API documentation
is at `http://127.0.0.1:8077/docs`. The frontend's Vite development server
proxies `/api` requests to this backend.

On startup, the backend discovers accessible databases for each active saved
MySQL connection (MySQL system schemas are excluded; the account must be able
to run `SHOW DATABASES`). In the frontend, a single saved connection is selected
automatically and the user is prompted to choose a database before starting a
data conversation. The backend indexes tables and columns for discovered
databases at startup; databases added later are indexed when first used.
“How many tables” questions are answered from schema metadata without asking
the language model to query MySQL system schemas.

### Frontend

In another terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open the URL Vite prints (normally `http://localhost:5173`). If dependencies
are already installed, `npm ci` can be skipped.

## Configuration

Copy `backend/.env.example` to `backend/.env` and replace placeholders only
with values for services you operate. Never commit `.env` files.

- `SECRET_KEY` and `ENCRYPTION_KEY`: generate unique local values before
  storing real connection credentials. Generate an encryption key with:
  `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- `DATABASE_URL`: SQLAlchemy URL for application metadata. SQLite is the local
  default; run Alembic migrations from `backend` with
  `alembic upgrade head`. Run migrations after upgrading before
  using the confirmation flow for chat-generated record updates.
- `MYSQL_*`: optional default target connection. Additional connections can be
  registered through supported chat requests.
- `USE_MOCK_LLM=true`: use the deterministic local model provider. For the
  Kaggle-hosted Qwen service, set `USE_MOCK_LLM=false`, `QWEN_API_BASE_URL`,
  and (if required by the endpoint) `QWEN_API_KEY`. The configured endpoint
  must expose an OpenAI-compatible chat-completions API; Kaggle does not
  automatically provide a stable public endpoint. The endpoint URL and
  credentials must come from the deployment you configure.
- `EMBEDDING_MODEL` and `EMBEDDING_DIMENSION`: default to
  `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` and `384`.
  The model must be downloadable or already cached in the runtime.
- `USE_MOCK_EMBEDDINGS=true`: use deterministic local embeddings for offline
  development. The active encoder is reported by `GET /embeddings/status`.
  FAISS indexes are stored under `FAISS_INDEX_DIR` and are rebuilt when the
  embedding model or vector dimension changes.

The mock integrations are for development and tests, not substitutes for live
Qwen or sentence-transformer inference. The project has no application authentication yet;
keep it on a trusted local network and do not expose it directly to the
internet.

## Tests and build

Run backend tests from `backend`:

```powershell
python -m pytest -q
```

Run frontend tests and a production build from `frontend`:

```powershell
npm test
npm run build
```

## Architecture

- `frontend/`: React, TypeScript, and Vite chat workspace.
- `backend/app/api/`: FastAPI health, chat, connection-context, and conversation
  routes.
- `backend/app/services/chat/`: intent routing and chat orchestration.
- `backend/app/services/database/`: MySQL execution, schema handling, and SQL
  validation.
- `backend/app/services/llm/`: Kaggle Qwen provider and local mock.
- `backend/app/services/embeddings/` and `backend/app/services/retrieval/`:
  multilingual sentence-transformer embeddings and per-database FAISS schema
  retrieval.
- `backend/alembic/`: application-metadata migrations.

Generated SQL is an internal backend detail and is not part of the chat
response contract or rendered in the frontend. Destructive database actions
require a short-lived confirmation. The local MySQL connection and multilingual
sentence-transformer embeddings were verified; the external Qwen endpoint
remains dependent on its configured availability and credentials.

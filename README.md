# AI-Powered CI/CD Pipeline Analyzer

Ingests GitHub Actions / GitLab CI pipeline history, engineers features from commit and timing metadata, predicts build failure probability with a gradient-boosted classifier, clusters recurring failure log patterns, and uses an LLM to suggest root causes and fixes -- with a real-time React dashboard on top.

## Architecture

```
GitHub/GitLab API ──▶ ingestion/ ──▶ Postgres ──▶ features/ ──▶ ml/failure_predictor.py
                                         │                            │
                                         ▼                            ▼
                                   ml/log_clustering.py ──▶ ml/root_cause_llm.py
                                         │
                                         ▼
                              FastAPI (REST + WebSocket) ──▶ React dashboard
                                         ▲
                              Celery worker + beat (periodic sync/recluster, via Redis)
```

- **Ingestion** (`backend/app/ingestion/`): real REST clients for GitHub Actions and GitLab CI, normalized to a common shape.
- **Feature engineering** (`backend/app/features/`): commit diff size, test count, time-of-day, rolling author/branch failure rates, consecutive-failure streaks -- computed without ever looking at future data relative to the build in question.
- **ML** (`backend/app/ml/`): `failure_predictor.py` (GradientBoostingClassifier), `log_clustering.py` (TF-IDF or sentence-transformers embeddings + KMeans), `root_cause_llm.py` (Anthropic/OpenAI).
- **API** (`backend/app/api/`): REST endpoints + a WebSocket channel for real-time build updates.
- **Tasks** (`backend/app/tasks/`): Celery worker + beat schedule for periodic polling and reclustering.
- **Frontend** (`frontend/`): React + TypeScript + D3, dark ops-dashboard styling with build-status color coding.

## What's real vs. what needs your credentials

Everything here is real, working code -- there's no mocked data path baked into the core logic. What you need to supply:

- **GITHUB_TOKEN / GITLAB_TOKEN**: required to actually pull pipeline history. Without one of these, ingestion calls raise immediately rather than returning fake data.
- **ANTHROPIC_API_KEY or OPENAI_API_KEY**: required for root-cause analysis. Without one, `root_cause_llm.py` raises `RuntimeError` and the clustering service logs "skipping" rather than fabricating a diagnosis.
- **SLACK_WEBHOOK_URL**: optional; without it, notifications silently no-op (logged at info level).
- **Postgres + Redis**: `docker-compose.yml` provisions both. SQLite works for the DB if you just want to poke at the ML pieces locally without Docker.

If you don't have GitHub/GitLab tokens handy yet, run `python scripts/generate_synthetic_data.py` to populate the DB with a structured synthetic history (correlated failure patterns, not random noise) so you can try training, prediction, and clustering end to end immediately.

## Validated during development

The ML modules were tested against synthetic data with deliberately structured (not random) failure patterns:

- **Failure predictor**: trained on 500 synthetic builds (~25% failure rate), achieved accuracy 0.88 / ROC-AUC 0.87 / F1 0.74. A synthetic high-risk build (large diff, failing-author streak, few tests) scored 0.949 failure probability; a low-risk build scored 0.001. Feature importances were sensible (commit diff size, author failure rate, and test count were the top three).
- **Log clustering**: 8 synthetic CI logs (3 identical connection-refused errors, 2 identical npm peer-dependency conflicts, 2 identical auth-test failures, 1 different billing-test failure) clustered into exactly 4 groups matching the real underlying error types, with a silhouette score of 0.875.

Both are in `backend/tests/`, runnable with `pytest` once dependencies are installed. The FastAPI/SQLAlchemy/Celery layers are syntax-checked but not runtime-tested in this repo's build environment (no network access to install those packages there) -- they're standard, idiomatic usage of well-documented libraries, but give them a real run-through (`uvicorn app.main:app --reload` against the Docker Postgres/Redis) before trusting them in anything resembling production.

The frontend's TypeScript could not be type-checked in the same environment (npm registry was unreachable there) -- bracket/syntax balance was verified and every file was manually reviewed, but run `npm install && npm run build` yourself as a first step.

## Setup

```bash
cp .env.example .env   # fill in at least one of GITHUB_TOKEN/GITLAB_TOKEN and an LLM key

docker compose up -d postgres redis
cd backend
pip install -r requirements.txt
python scripts/init_db.py

# Option A: try it immediately with synthetic data
python scripts/generate_synthetic_data.py --num-builds 300
python -m app.ml.train --repository-id 1

# Option B: ingest a real repository
uvicorn app.main:app --reload &
curl -X POST localhost:8000/repositories -d '{"provider":"github","owner":"your-org","name":"your-repo"}' -H 'Content-Type: application/json'
curl -X POST localhost:8000/repositories/1/sync -d '{"max_runs": 200}' -H 'Content-Type: application/json'
python -m app.ml.train --repository-id 1
curl -X POST localhost:8000/predict/reload-model
```

Full stack (Postgres + Redis + API + Celery worker + Celery beat):

```bash
docker compose up --build
```

Frontend:

```bash
cd frontend
npm install
npm run dev   # proxies /api and /ws to localhost:8000, see vite.config.ts
```

## Pre-merge risk scoring

The `/predict` endpoint takes engineered features directly (no DB lookup), so a CI pipeline step can call it with the diff stats it already has and get a risk score before running the full test suite:

```bash
curl -X POST localhost:8000/predict -H 'Content-Type: application/json' -d '{
  "commit_diff_lines_added": 340,
  "files_changed": 12,
  "test_count": 8,
  "author_recent_failure_rate": 0.6,
  "consecutive_prior_failures": 2
}'
```

## Known limitations / honest caveats

- `_estimate_test_count` is a crude heuristic (counts log lines matching common pass/fail patterns) -- swap in a real per-framework parser (pytest's JUnit XML, Jest's JSON reporter, etc.) if you need this precise.
- Cross-run cluster matching (`clustering_service.py::_match_or_create_cluster`) uses a simple token-overlap heuristic, not persisted embedding centroids -- works reasonably for clearly-distinct error types, less reliably for subtly-different ones. A production version would store and compare actual centroid vectors.
- The WebSocket connection manager is in-process; if you scale the FastAPI app to multiple replicas, broadcasts from one replica won't reach clients connected to another without additional Redis pub/sub wiring on the relay side (the publish side, from Celery, already goes through Redis).
- CORS is wide open (`allow_origins=["*"]`) for local development convenience -- tighten this before deploying anywhere reachable from the internet.

## Roadmap

- Per-framework test result parsing (replace the log-line heuristic)
- Persist cluster centroids for proper cross-run matching instead of token overlap
- SHAP-based per-prediction explanations instead of the importance-magnitude proxy in `explain()`
- Multi-repo dashboards with cross-repo failure-rate comparison
- GitHub/GitLab webhook ingestion (push-based) as an alternative to polling

# Free-first deployment

_Free-tier facts were checked on 2026-11-19 from public sources. Several came from third-party summaries rather than
the providers' own pricing pages, and providers change these terms often, so **re-verify on the official pages before
you rely on them.**_

## Live deployment (2026-12-02): Google Cloud Run + Cloud SQL + Vertex AI

**URL: https://samanvaya-348635731675.asia-south1.run.app** · project `samanvaya-navapur-6659` · region `asia-south1` (Mumbai),
on the owner's billing account (Google Cloud credits). Deleting the project stops all charges.

| Part | Resource | Notes |
|---|---|---|
| App | Cloud Run service `samanvaya` | One container (`Dockerfile.cloudrun`): FastAPI serves the built React app (`WEB_DIR`), so API, `/api/ws` and `/api/voice/live` share one origin. 1 vCPU, 1 GiB, min 0 / **max 1** instance (the real-time hub is in-process), concurrency 250, timeout 3600 s (voice calls), gen2 |
| AI | Vertex AI | `GEMINI_VERTEX=true`: the service account signs in (no API key). Text `gemini-3.8-flash` (+ fallbacks) on `global`; Live `gemini-3.8-live` in `asia-south1`, fallback `gemini-live-2.5-flash-native-audio` in `us-central1` (`gemini-3.1-flash-live-preview` is API-key only) |
| Database | Cloud SQL `samanvaya-db` | PostgreSQL 16, `db-f1-micro`, 10 GB SSD, no backups (demo); DB + user `samanvaya`; reached over the Cloud SQL unix socket |
| Photos | Bucket `samanvaya-navapur-6659-evidence` | Private; mounted at `/srv/backend/uploads` with Cloud Storage FUSE (uid 1000) |
| Secrets | Secret Manager | `samanvaya-database-url`, `samanvaya-jwt-secret` |
| Identity | `samanvaya-run@…` | Vertex AI user, Cloud SQL client, log writer, object user on the bucket, accessor on the two secrets |
| Images | Artifact Registry `samanvaya` | Built by Cloud Build (`cloudbuild.yaml`) |

Rough cost: Cloud SQL about $10–12/month is the main fixed cost; Cloud Run scales to zero; Gemini a few dollars at demo
volume. Set a budget alert on the billing account.

### Reproduce it
```powershell
gcloud auth login
gcloud projects create <id>; gcloud billing projects link <id> --billing-account <account>
gcloud services enable run.googleapis.com sqladmin.googleapis.com aiplatform.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com secretmanager.googleapis.com storage.googleapis.com iam.googleapis.com --project <id>
gcloud sql instances create samanvaya-db --project <id> --database-version=POSTGRES_16 --edition=ENTERPRISE --tier=db-f1-micro --region=asia-south1 --storage-size=10 --no-backup --root-password <pw>
gcloud sql databases create samanvaya --instance samanvaya-db --project <id>
gcloud sql users create samanvaya --instance samanvaya-db --project <id> --password <pw>
# put <pw> in $env:TEMP\samanvaya-dbpw.txt, then:
.\scripts\gcp\01-setup-project.ps1 -Project <id>     # registry, bucket, service account, secrets
.\scripts\gcp\02-deploy.ps1 -Project <id> -Tag v1    # Cloud Build + Cloud Run deploy; re-run with a new tag to release
```
The container migrates on start, seeds the fictional city into an empty database, and otherwise only syncs reference data.
Check it with `GET /api/health` (expects `"ai_provider":"gemini","database":"postgresql"`) and
`SAMANVAYA_HOST=<host> python scripts/voice_test/live_roles_location_test.py` (live chat + voice over `wss`).

Navapur is fictional but placed on Hyderabad coordinates: callers elsewhere share a location that is (correctly)
outside the service area, so in demos they name a landmark instead of saying "here".

## Other paths

### A. Fully local (no account, no card), the judge-safe default
`scripts\setup.ps1` + `scripts\start.ps1` (SQLite), or `docker compose up --build` (PostgreSQL + PostGIS).

### B. No-card public demo
| Part | Service | Free-tier notes found | Card |
|---|---|---|---|
| Frontend | **Cloudflare Pages** | 500 builds/month, 1 concurrent build, 20-min build limit; static bandwidth reported as unlimited (confirm in docs) | No |
| Backend | **Render free web service** (Docker) | Spins down after 15 min without traffic, takes about a minute to wake; 750 instance-hours/month; **ephemeral filesystem**, so uploads are lost on restart | No |
| Database | **Supabase free** Postgres | 500 MB database, 1 GB storage, 5 GB egress; **pauses after ~7 days inactive** | No |

Render free Postgres expires 30 days after creation, so use Supabase (or Neon) for the database instead.

Steps:
1. Supabase: create a project and copy the connection string → `DATABASE_URL=postgresql+psycopg://...`
   (use the session pooler URL).
2. Render: New Web Service → this repo, Docker, Dockerfile `backend/Dockerfile`, root context. Env vars: `DATABASE_URL`,
   `JWT_SECRET`, `DEMO_MODE=true`, `CORS_ORIGINS=https://<your-pages>.pages.dev`, optionally `GEMINI_API_KEY`.
   The container migrates and seeds on start.
3. Cloudflare Pages: root `frontend`, build `npm ci && npx vite build`, output `dist`, env
   `VITE_API_BASE=https://<render-app>.onrender.com` and `VITE_WS_BASE=wss://<render-app>.onrender.com`.
   Add `frontend/public/_redirects` with `/* /index.html 200` for client-side routes.
4. Open the backend URL once before judging, so it is awake.

Limitation: evidence photos live on the container disk. On Render free they disappear when the instance restarts.
Persistent storage (Supabase Storage or Cloudflare R2) is a documented next step and has not been implemented.

### C. Google Cloud Run (needs a billing account): see "Live deployment" above for the setup actually used
Free allowance per billing account per month, us-central1 pricing (sources disagree on exact numbers):
about 2 million requests, 180k–240k vCPU-seconds and 360k–450k GiB-seconds. Requests beyond the free allowance are
$0.40 per million. **There is no hard cap**, so overage becomes billable.

If you use it: set `--max-instances=1 --min-instances=0`, create a **budget alert** (for example $1) on the billing
account, and keep the database on Supabase. Do not enable it without the account owner's approval.

## Gemini API
Model availability changes: on 2026-11-19 `gemini-2.5-flash` was closed to new users and the 3.x Flash models were
intermittently overloaded (503/504). Configure `GEMINI_MODEL` and `GEMINI_FALLBACK_MODELS`; run
`client.models.list()` to see what your key can use. Free-tier quotas are now project-specific and shown in Google AI Studio. Public reports for gemini-2.5-flash range from
20 to 1,500 requests per day, with 250/day and 10/minute the most commonly reported recent figures. The backend
rate-limits the assistant (`ASSISTANT_RATE_LIMIT_PER_MINUTE`) and falls back to demo mode, with a visible note, when
Gemini returns errors such as quota exhaustion. The key stays on the server.

## Production hardening checklist
`DEMO_MODE=false` · strong `JWT_SECRET` · HTTPS-only CORS origins · object storage for uploads · Redis-backed rate
limiting · PostGIS geography columns · database backups · a separate Gemini key per environment with quota alerts.

## Sources
[Cloudflare Pages limits](https://developers.cloudflare.com:8443/pages/platform/limits) ·
[Cloudflare Pages free tier summary](https://temps.sh/blog/cloudflare-pages-free-tier-limits-2026) ·
[Cloud Run pricing](https://cloud.google.com/run/pricing/?authuser=2) ·
[Cloud Run pricing guide](https://cloudchipr.com/blog/cloud-run-pricing) ·
[Render free tier docs](https://render.com/docs/free) ·
[Supabase free tier limits](https://automationatlas.io/answers/supabase-free-tier-limits-2026/) ·
[Supabase pricing guide](https://www.jetadmin.io/blog/supabase-pricing-2026-guide-to-plans-limits-and-real-world-costs/) ·
[Gemini free tier guide](https://yingtu.ai/en/blog/google-gemini-api-free-tier) ·
[Gemini free quota reduction report](https://www.technobezz.com/news/google-slashes-free-gemini-api-requests-to-20-per-day-2025-12-20-gl06)

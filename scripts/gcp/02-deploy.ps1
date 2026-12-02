# Build the image in Cloud Build and deploy SAMANVAYA to Cloud Run (re-run for every release).
#   .\scripts\gcp\02-deploy.ps1 -Project samanvaya-navapur-6659 -Tag v2
param(
  [Parameter(Mandatory)] [string]$Project,
  [string]$Tag = "v1",
  [string]$Region = "asia-south1",
  [string]$DbInstance = "samanvaya-db",
  [switch]$SkipBuild
)
$ErrorActionPreference = "Continue"
$image = "$Region-docker.pkg.dev/$Project/samanvaya/app:$Tag"
$sa = "samanvaya-run@$Project.iam.gserviceaccount.com"

if (-not $SkipBuild) {
  gcloud builds submit --config cloudbuild.yaml --substitutions=_IMAGE=$image --project $Project --region $Region
}

# Why these flags:
#  --max-instances 1   real-time updates and spoken call updates are fanned out inside one process
#  --timeout 3600      live voice calls are long-lived WebSockets
#  --concurrency 250   each open browser holds a WebSocket
#  GEMINI_VERTEX       Gemini through Vertex AI with the service account: no API key, billed to this project
$envs = @(
  "ENVIRONMENT=production", "DEMO_MODE=true", "AI_PROVIDER=gemini", "GEMINI_VERTEX=true",
  "GOOGLE_CLOUD_PROJECT=$Project", "GOOGLE_CLOUD_LOCATION=global", "GEMINI_LIVE_LOCATION=$Region",
  "GEMINI_LIVE_FALLBACK_MODEL=gemini-live-2.5-flash-native-audio", "GEMINI_LIVE_FALLBACK_LOCATION=us-central1",
  "UPLOAD_DIR=/srv/backend/uploads"
) -join ","
gcloud run deploy samanvaya --image $image --project $Project --region $Region `
  --service-account $sa --allow-unauthenticated --execution-environment gen2 `
  --cpu 1 --memory 1Gi --min-instances 0 --max-instances 1 --concurrency 250 --timeout 3600 `
  --add-cloudsql-instances "${Project}:${Region}:${DbInstance}" `
  --set-secrets "DATABASE_URL=samanvaya-database-url:latest,JWT_SECRET=samanvaya-jwt-secret:latest" `
  --set-env-vars $envs `
  --add-volume "name=evidence,type=cloud-storage,bucket=$Project-evidence,mount-options=uid=1000;gid=1000" `
  --add-volume-mount "volume=evidence,mount-path=/srv/backend/uploads"

$url = gcloud run services describe samanvaya --project $Project --region $Region --format "value(status.url)"
# Browsers only call the API from the same origin, but keep CORS tight anyway.
gcloud run services update samanvaya --project $Project --region $Region --update-env-vars "CORS_ORIGINS=$url" | Out-Null
"Live at $url"

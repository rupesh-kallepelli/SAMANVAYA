# One-time Google Cloud setup for SAMANVAYA (run from the repo root after `gcloud auth login`).
#   .\scripts\gcp\01-setup-project.ps1 -Project samanvaya-navapur-6659
# Creates: Artifact Registry repo, evidence bucket, a least-privilege service account, and secrets.
# The Cloud SQL instance is created separately (it takes ~10 minutes): see docs/DEPLOYMENT.md.
param(
  [Parameter(Mandatory)] [string]$Project,
  [string]$Region = "asia-south1",
  [string]$DbInstance = "samanvaya-db"
)
$ErrorActionPreference = "Continue"  # gcloud writes progress to stderr; "already exists" on a re-run is fine
$sa = "samanvaya-run@$Project.iam.gserviceaccount.com"
$bucket = "$Project-evidence"

gcloud artifacts repositories create samanvaya --repository-format=docker --location=$Region --project $Project --quiet
gcloud storage buckets create "gs://$bucket" --location=$Region --uniform-bucket-level-access --public-access-prevention --project $Project
gcloud iam service-accounts create samanvaya-run --display-name "SAMANVAYA Cloud Run" --project $Project
foreach ($role in "roles/aiplatform.user", "roles/cloudsql.client", "roles/logging.logWriter") {
  gcloud projects add-iam-policy-binding $Project --member "serviceAccount:$sa" --role $role --condition=None --quiet | Out-Null
}
gcloud storage buckets add-iam-policy-binding "gs://$bucket" --member "serviceAccount:$sa" --role roles/storage.objectUser | Out-Null

# Secrets: never echoed. The DB password is read from a local file you create (or generated).
$pwFile = Join-Path $env:TEMP "samanvaya-dbpw.txt"
if (-not (Test-Path $pwFile)) { throw "Put the Cloud SQL 'samanvaya' user password in $pwFile first." }
$pw = (Get-Content $pwFile -Raw).Trim()
$url = "postgresql+psycopg://samanvaya:$pw@/samanvaya?host=/cloudsql/${Project}:${Region}:${DbInstance}"
$tmp = New-TemporaryFile
[IO.File]::WriteAllText($tmp, $url); gcloud secrets create samanvaya-database-url --data-file=$tmp --project $Project
$jwt = -join ((48..57)+(65..90)+(97..122) | Get-Random -Count 62 | ForEach-Object {[char]$_})
[IO.File]::WriteAllText($tmp, $jwt); gcloud secrets create samanvaya-jwt-secret --data-file=$tmp --project $Project
Remove-Item $tmp
foreach ($s in "samanvaya-database-url", "samanvaya-jwt-secret") {
  gcloud secrets add-iam-policy-binding $s --member "serviceAccount:$sa" --role roles/secretmanager.secretAccessor --project $Project | Out-Null
}
"Setup done: repo, bucket gs://$bucket, service account $sa, 2 secrets."

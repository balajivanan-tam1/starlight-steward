# Starlight Steward Terraform Infrastructure (`terraform/`)

Modular Terraform (>= 1.6) configuration provisioning least-privilege Google Cloud infrastructure for **Starlight Steward**:

| File | Responsibility |
|---|---|
| `versions.tf` | Terraform `>= 1.6.0` and `hashicorp/google ~> 6.14` provider configuration |
| `variables.tf` | Input variables (`project_id`, `region`, `environment`, `github_repo`, `enable_cloud_dlp`, `enable_model_armor`) |
| `main.tf` | Required GCP API enablement (`aiplatform`, `run`, `secretmanager`, `dlp`, `cloudtrace`, `logging`, `sqladmin`, `artifactregistry`) |
| `iam.tf` | Least-privilege runtime Service Account + keyless GitHub Actions Workload Identity Federation (WIF) |
| `secrets.tf` | Secret Manager containers ONLY (`gemini-api-key`, `session-db-url`, `observatory-webhook-token`) + scoped `secretAccessor` bindings |
| `storage.tf` | Artifact Registry Docker repo, Cloud SQL PostgreSQL 16 (`observatory_sessions`), and GCS evaluation artifacts bucket |
| `runtime.tf` | Cloud Run v2 service mounting Cloud SQL, referencing Secret Manager secrets, OTel Cloud Trace, and `/healthz` probes |
| `outputs.tf` | Service URL, WIF provider name, SA emails, Cloud SQL connection name, and secret IDs |

## 1. Local Formatting & Validation (No GCP Credentials Required)

```bash
terraform fmt -check -recursive terraform/
terraform -chdir=terraform init -backend=false
terraform -chdir=terraform validate
```

## 2. Configure Variables

```bash
cp terraform/terraform.tfvars.example terraform/terraform.tfvars
# Edit terraform/terraform.tfvars with your project_id and github_repo (file is gitignored)
```

## 3. Plan & Apply Infrastructure

> **Order note:** Provision the Secret Manager containers first (or apply in two targeted passes), seed secret versions out-of-band, and build/push your container image before Cloud Run pulls `latest`.

```bash
terraform -chdir=terraform init
terraform -chdir=terraform plan -out=tfplan
terraform -chdir=terraform apply tfplan
```

## 4. Seed Secret Manager Versions Out-of-Band (Zero Secrets in HCL or State)

NEVER add `google_secret_manager_secret_version` with hardcoded `secret_data` to Terraform. Seed versions directly from your shell:

```bash
export PROJECT_ID="your-gcp-project-id"
export PREFIX="starlight-steward-dev"

# 1. Gemini API key
read -rsp "Enter GOOGLE_API_KEY: " GEMINI_KEY && echo
printf '%s' "$GEMINI_KEY" | gcloud secrets versions add "${PREFIX}-gemini-api-key" \
  --project="$PROJECT_ID" --data-file=-

# 2. Async PostgreSQL session database URL for ADK DatabaseSessionService
read -rsp "Enter SESSION_DB_URL: " DB_URL && echo
printf '%s' "$DB_URL" | gcloud secrets versions add "${PREFIX}-session-db-url" \
  --project="$PROJECT_ID" --data-file=-

# 3. Synthetic Observatory webhook token
read -rsp "Enter OBSERVATORY_WEBHOOK_TOKEN: " WEBHOOK_TOKEN && echo
printf '%s' "$WEBHOOK_TOKEN" | gcloud secrets versions add "${PREFIX}-observatory-webhook-token" \
  --project="$PROJECT_ID" --data-file=-
```

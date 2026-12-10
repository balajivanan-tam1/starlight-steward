# Starlight Steward — Production Deployment Guide

Starlight Steward supports two clean, production-grade Google Cloud deployment paths—both enforcing **zero committed secrets**, **least-privilege IAM**, **keyless Workload Identity Federation (WIF)**, and **OpenTelemetry Cloud Trace / Cloud Logging**.

---

## Path A: Vertex AI Agent Engine (Agent Runtime) via `google-agents-cli`

`google-agents-cli` (`uvx google-agents-cli`) wraps the canonical Google Cloud agent deployment pipeline for managed Agent Runtime (Vertex AI Agent Engine), Cloud Run, and GKE.

### 1. Pre-Flight Verification & Hermetic Eval Gate

```bash
# Verify hygiene, schemas, linting, typing, and all 8 golden eval invariants locally
make verify-all

# Optional: Run live ADK evaluation against Gemini using eval/golden_dataset.evalset.json
make eval-adk

# Dry-run preflight checks against your target Google Cloud project
uvx google-agents-cli deploy --project "$GOOGLE_CLOUD_PROJECT" --region us-central1 --dry-run
```

### 2. Deploy to Vertex AI Agent Engine

```bash
# Deploy Starlight Steward (canonical flat package: starlight_steward/agent.py)
uvx google-agents-cli deploy \
  --project "$GOOGLE_CLOUD_PROJECT" \
  --region us-central1
```

### 3. Enable Managed Vertex AI Memory Bank & Vertex AI Search Grounding

Once deployed, bind the Agent Engine ID and optional Vertex AI Search runbook datastore via environment configuration or Secret Manager:

```bash
USE_VERTEX_MEMORY_BANK=true
VERTEX_AGENT_ENGINE_ID=<your-agent-engine-id>
VERTEX_SEARCH_DATASTORE_ID=projects/<project>/locations/global/collections/default_collection/dataStores/<datastore-id>
ENABLE_CLOUD_SECRET_MANAGER=true
ENABLE_CLOUD_DLP=true
ENABLE_CLOUD_TRACE=true
ENABLE_MODEL_ARMOR=true
```

---

## Path B: Modular Terraform + Cloud Run v2 + Cloud SQL PostgreSQL

For organizations managing infrastructure directly via Terraform, `terraform/` provisions every required resource cleanly with zero secrets in HCL or state.

### 1. Validate & Provision Infrastructure

```bash
# Validate formatting and module syntax (no GCP credentials required)
terraform fmt -check -recursive terraform/
terraform -chdir=terraform init -backend=false
terraform -chdir=terraform validate

# Configure project variables (terraform.tfvars is gitignored)
cp terraform/terraform.tfvars.example terraform/terraform.tfvars

# Plan and apply
terraform -chdir=terraform init
terraform -chdir=terraform plan -out=tfplan
terraform -chdir=terraform apply tfplan
```

### 2. Populate Secret Manager Versions Out-of-Band

`terraform/secrets.tf` creates Secret Manager **containers only** and grants `roles/secretmanager.secretAccessor` exclusively to the runtime Service Account. Populate secret values out-of-band:

```bash
export PROJECT_ID="your-gcp-project-id"
export PREFIX="starlight-steward-dev"

read -rsp "Enter GOOGLE_API_KEY: " GEMINI_KEY && echo
printf '%s' "$GEMINI_KEY" | gcloud secrets versions add "${PREFIX}-gemini-api-key" \
  --project="$PROJECT_ID" --data-file=-

read -rsp "Enter SESSION_DB_URL: " DB_URL && echo
printf '%s' "$DB_URL" | gcloud secrets versions add "${PREFIX}-session-db-url" \
  --project="$PROJECT_ID" --data-file=-

read -rsp "Enter OBSERVATORY_WEBHOOK_TOKEN: " WEBHOOK_TOKEN && echo
printf '%s' "$WEBHOOK_TOKEN" | gcloud secrets versions add "${PREFIX}-observatory-webhook-token" \
  --project="$PROJECT_ID" --data-file=-
```

### 3. Build & Push Multi-Stage Non-Root Container Image

```bash
REPO_URL=$(terraform -chdir=terraform output -raw artifact_registry_repository)
gcloud auth configure-docker "$(echo "$REPO_URL" | cut -d/ -f1)"

docker build -t "${REPO_URL}/starlight-steward:latest" .
docker push "${REPO_URL}/starlight-steward:latest"
```

### 4. Verify Deployed Endpoints (A2A Card & Health)

```bash
SERVICE_URL=$(terraform -chdir=terraform output -raw cloud_run_url)
curl -fsSL "${SERVICE_URL}/healthz" | jq .
curl -fsSL "${SERVICE_URL}/.well-known/agent.json" | jq .
```

### 5. Keyless GitHub Actions CD (Workload Identity Federation)

After `terraform apply`, set these non-sensitive repository variables in GitHub Actions (**Settings -> Secrets and variables -> Actions -> Variables**):

| GitHub Variable | Terraform Output |
|---|---|
| `GCP_PROJECT_ID` | Your GCP project ID |
| `GCP_REGION` | `us-central1` |
| `GCP_WORKLOAD_IDENTITY_PROVIDER` | `terraform -chdir=terraform output -raw workload_identity_provider` |
| `GCP_CICD_SERVICE_ACCOUNT` | `terraform -chdir=terraform output -raw cicd_service_account_email` |

Trigger the manual `workflow_dispatch` job in `.github/workflows/ci.yml` to deploy after all five CI quality gates pass.

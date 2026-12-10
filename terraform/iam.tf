# ---------------------------------------------------------------------------
# Least-Privilege Runtime Service Account
# ---------------------------------------------------------------------------

resource "google_service_account" "runtime" {
  account_id   = "${var.service_name}-run-${var.environment}"
  display_name = "Starlight Steward Runtime (${var.environment})"
  description  = "Least-privilege runtime identity for Starlight Steward on Cloud Run."
  project      = var.project_id

  depends_on = [google_project_service.enabled]
}

locals {
  runtime_project_roles = toset(compact([
    "roles/aiplatform.user",
    "roles/cloudsql.client",
    "roles/cloudtrace.agent",
    "roles/logging.logWriter",
    var.enable_cloud_dlp ? "roles/dlp.user" : "",
  ]))
}

resource "google_project_iam_member" "runtime_roles" {
  for_each = local.runtime_project_roles

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.runtime.email}"
}

# ---------------------------------------------------------------------------
# Keyless GitHub Actions CD via Workload Identity Federation (WIF)
# ---------------------------------------------------------------------------

resource "google_service_account" "cicd_deployer" {
  account_id   = "${var.service_name}-cd-${var.environment}"
  display_name = "Starlight Steward GitHub Actions CD (${var.environment})"
  description  = "Keyless Workload Identity Federation deployer for GitHub Actions."
  project      = var.project_id

  depends_on = [google_project_service.enabled]
}

locals {
  cicd_roles = toset([
    "roles/aiplatform.user",
    "roles/artifactregistry.writer",
    "roles/iam.serviceAccountUser",
    "roles/run.developer",
  ])
}

resource "google_project_iam_member" "cicd_roles" {
  for_each = local.cicd_roles

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.cicd_deployer.email}"
}

resource "google_iam_workload_identity_pool" "github" {
  project                   = var.project_id
  workload_identity_pool_id = "${var.service_name}-gh-${var.environment}"
  display_name              = "Starlight Steward GitHub Actions Pool"
  description               = "OIDC Workload Identity Pool for keyless GitHub Actions CD."

  depends_on = [google_project_service.enabled]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  project                            = var.project_id
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-oidc"
  display_name                       = "GitHub Actions OIDC Provider"

  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.actor"      = "assertion.actor"
    "attribute.repository" = "assertion.repository"
    "attribute.ref"        = "assertion.ref"
  }

  attribute_condition = "assertion.repository == '${var.github_repo}'"

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account_iam_member" "github_wif_binding" {
  service_account_id = google_service_account.cicd_deployer.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repo}"
}

# ---------------------------------------------------------------------------
# Google Cloud Secret Manager Containers ONLY
#
# SECURITY RULE: Secret versions are NEVER managed in Terraform state or HCL.
# Populate secret payloads out-of-band after `terraform apply` using:
#   printf '%s' "$VALUE" | gcloud secrets versions add <secret-id> --data-file=-
# ---------------------------------------------------------------------------

locals {
  secret_ids = toset([
    "gemini-api-key",
    "session-db-url",
    "observatory-webhook-token",
  ])
}

resource "google_secret_manager_secret" "observatory_secrets" {
  for_each = local.secret_ids

  project   = var.project_id
  secret_id = "${local.name_prefix}-${each.value}"
  labels    = local.common_labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.enabled]
}

resource "google_secret_manager_secret_iam_member" "runtime_secret_accessor" {
  for_each = google_secret_manager_secret.observatory_secrets

  project   = var.project_id
  secret_id = each.value.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.runtime.email}"
}

# ---------------------------------------------------------------------------
# Artifact Registry, Cloud SQL (PostgreSQL Sessions), and GCS Eval Bucket
# ---------------------------------------------------------------------------

resource "google_artifact_registry_repository" "containers" {
  project       = var.project_id
  location      = var.region
  repository_id = local.name_prefix
  description   = "Container registry for Starlight Steward (${var.environment})."
  format        = "DOCKER"
  labels        = local.common_labels

  depends_on = [google_project_service.enabled]
}

resource "google_sql_database_instance" "sessions" {
  project             = var.project_id
  name                = "${local.name_prefix}-pg"
  region              = var.region
  database_version    = "POSTGRES_16"
  deletion_protection = var.environment == "prod"

  settings {
    tier              = var.environment == "prod" ? "db-custom-2-7680" : "db-f1-micro"
    availability_type = var.environment == "prod" ? "REGIONAL" : "ZONAL"
    disk_autoresize   = true

    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = var.environment == "prod"
    }

    user_labels = local.common_labels
  }

  depends_on = [google_project_service.enabled]
}

resource "google_sql_database" "observatory_sessions" {
  project  = var.project_id
  instance = google_sql_database_instance.sessions.name
  name     = "observatory_sessions"
}

resource "google_storage_bucket" "eval_artifacts" {
  project                     = var.project_id
  name                        = "${var.project_id}-${local.name_prefix}-evals"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = var.environment != "prod"
  labels                      = local.common_labels

  versioning {
    enabled = true
  }

  lifecycle_rule {
    condition {
      age = 90
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.enabled]
}

resource "google_storage_bucket_iam_member" "runtime_eval_bucket_admin" {
  bucket = google_storage_bucket.eval_artifacts.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.runtime.email}"
}

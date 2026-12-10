# ---------------------------------------------------------------------------
# Cloud Run v2 Service — Starlight Steward Runtime & A2A Discovery Gateway
# ---------------------------------------------------------------------------

resource "google_cloud_run_v2_service" "observatory" {
  project  = var.project_id
  name     = local.name_prefix
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"
  labels   = local.common_labels

  template {
    service_account = google_service_account.runtime.email

    scaling {
      min_instance_count = var.environment == "prod" ? 1 : 0
      max_instance_count = 5
    }

    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = [google_sql_database_instance.sessions.connection_name]
      }
    }

    containers {
      image = local.resolved_image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "2"
          memory = "2Gi"
        }
      }

      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }

      env {
        name  = "STARLIGHT_ENV"
        value = var.environment == "prod" ? "production" : "staging"
      }

      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }

      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = var.region
      }

      env {
        name  = "ENABLE_CLOUD_SECRET_MANAGER"
        value = "true"
      }

      env {
        name  = "ENABLE_CLOUD_TRACE"
        value = "true"
      }

      env {
        name  = "ENABLE_CLOUD_DLP"
        value = tostring(var.enable_cloud_dlp)
      }

      env {
        name  = "ENABLE_MODEL_ARMOR"
        value = tostring(var.enable_model_armor)
      }

      env {
        name  = "FAST_MODEL"
        value = "gemini-3.8-flash"
      }

      env {
        name  = "EXECUTION_MODEL"
        value = "gemini-4-hydrogen"
      }

      env {
        name  = "REASONING_MODEL"
        value = "gemini-4-carbon"
      }

      env {
        name  = "STARLIGHT_OTEL_SERVICE_NAME"
        value = var.service_name
      }

      env {
        name = "GOOGLE_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.observatory_secrets["gemini-api-key"].secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "SESSION_DB_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.observatory_secrets["session-db-url"].secret_id
            version = "latest"
          }
        }
      }

      startup_probe {
        http_get {
          path = "/healthz"
          port = 8080
        }
        initial_delay_seconds = 5
        period_seconds        = 10
        failure_threshold     = 3
      }

      liveness_probe {
        http_get {
          path = "/healthz"
          port = 8080
        }
        period_seconds    = 30
        failure_threshold = 3
      }
    }
  }

  depends_on = [
    google_project_service.enabled,
    google_secret_manager_secret_iam_member.runtime_secret_accessor,
    google_project_iam_member.runtime_roles,
  ]
}

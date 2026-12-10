output "cloud_run_url" {
  description = "HTTPS endpoint for the deployed Starlight Steward Cloud Run service."
  value       = google_cloud_run_v2_service.observatory.uri
}

output "runtime_service_account_email" {
  description = "Least-privilege runtime Service Account attached to Cloud Run."
  value       = google_service_account.runtime.email
}

output "cicd_service_account_email" {
  description = "Keyless GitHub Actions CD Service Account bound via Workload Identity Federation."
  value       = google_service_account.cicd_deployer.email
}

output "workload_identity_provider" {
  description = "Full Workload Identity Provider resource name for google-github-actions/auth."
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "artifact_registry_repository" {
  description = "Artifact Registry Docker repository path for Starlight Steward images."
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.containers.repository_id}"
}

output "cloud_sql_connection_name" {
  description = "Cloud SQL PostgreSQL instance connection name for ADK DatabaseSessionService."
  value       = google_sql_database_instance.sessions.connection_name
}

output "eval_artifacts_bucket" {
  description = "GCS bucket storing ADK evaluation reports and Observatory audit snapshots."
  value       = google_storage_bucket.eval_artifacts.name
}

output "secret_ids" {
  description = "Secret Manager container IDs to populate out-of-band via gcloud secrets versions add."
  value       = { for k, s in google_secret_manager_secret.observatory_secrets : k => s.secret_id }
}

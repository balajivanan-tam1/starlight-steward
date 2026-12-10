variable "project_id" {
  description = "Google Cloud project ID hosting Starlight Steward."
  type        = string
}

variable "region" {
  description = "Primary Google Cloud region for Cloud Run, Cloud SQL, and Artifact Registry."
  type        = string
  default     = "us-central1"
}

variable "environment" {
  description = "Deployment environment tier (dev, staging, prod)."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be one of: dev, staging, prod."
  }
}

variable "github_repo" {
  description = "GitHub repository in 'owner/repo' format authorized via Workload Identity Federation."
  type        = string
}

variable "enable_cloud_dlp" {
  description = "Enable Google Cloud Sensitive Data Protection (Cloud DLP) active PII scrubbing."
  type        = bool
  default     = false
}

variable "enable_model_armor" {
  description = "Enable Google Cloud Model Armor prompt and response safety screening."
  type        = bool
  default     = false
}

variable "service_name" {
  description = "Logical Cloud Run service name."
  type        = string
  default     = "starlight-steward"
}

variable "container_image" {
  description = "Optional override container image URI (defaults to Artifact Registry latest tag)."
  type        = string
  default     = ""
}

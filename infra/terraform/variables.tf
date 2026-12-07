terraform {
  required_version = ">= 1.6.0"
  required_providers {
    docker = {
      source  = "kreuzwerker/docker"
      version = "~> 3.0"
    }
  }
}

# Cloud-agnostic containerized deployment pattern (portable to AWS ECS Fargate,
# GCP Cloud Run, or Azure Container Apps using standard container image & env config).
variable "environment" {
  type        = string
  default     = "production"
  description = "Deployment environment name"
}

variable "cloud_target" {
  type        = string
  default     = "gcp-cloud-run"
  description = "Target cloud runtime: gcp-cloud-run | aws-ecs-fargate | azure-container-apps"
}

variable "gateway_port" {
  type    = number
  default = 8000
}

variable "min_replicas" {
  type    = number
  default = 1
}

variable "max_replicas" {
  type    = number
  default = 10
}

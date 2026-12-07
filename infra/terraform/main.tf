# KisanVaani Multi-Cloud Deployment Specification (No deployment required per brief)
# Uses container-first microservices architecture so switching between AWS ECS,
# GCP Cloud Run, or local Docker requires only swapping the runtime block.

locals {
  services = {
    gateway = {
      name   = "kisanvaani-gateway-${var.environment}"
      port   = var.gateway_port
      cpu    = "1000m"
      memory = "1Gi"
      cmd    = ["uvicorn", "gateway.app:app", "--host", "0.0.0.0", "--port", "8000"]
    }
    data_service = {
      name   = "kisanvaani-data-${var.environment}"
      port   = 8001
      cpu    = "500m"
      memory = "512Mi"
      cmd    = ["uvicorn", "gateway.microservices_entrypoints.data_api:app", "--host", "0.0.0.0", "--port", "8001"]
    }
    knowledge_service = {
      name   = "kisanvaani-knowledge-${var.environment}"
      port   = 8002
      cpu    = "1000m"
      memory = "1Gi"
      cmd    = ["uvicorn", "gateway.microservices_entrypoints.knowledge_api:app", "--host", "0.0.0.0", "--port", "8002"]
    }
    safety_vision_service = {
      name   = "kisanvaani-safety-vision-${var.environment}"
      port   = 8003
      cpu    = "500m"
      memory = "512Mi"
      cmd    = ["uvicorn", "gateway.microservices_entrypoints.safety_api:app", "--host", "0.0.0.0", "--port", "8003"]
    }
  }
}

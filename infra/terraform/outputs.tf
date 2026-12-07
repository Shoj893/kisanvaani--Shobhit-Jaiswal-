output "cloud_target" {
  value = var.cloud_target
}

output "microservices_topology" {
  value = local.services
}

output "estimated_monthly_cost_usd_10k_queries" {
  value       = "Compute ($18/mo Cloud Run/Fargate min-1) + Storage ($1/mo) + Optional Whisper/LLM ($24/mo @ $0.0024/query) = ~$43/mo (~$0.0043/query at 10k queries/mo)"
  description = "Estimated operating cost per 10,000 monthly farmer queries"
}

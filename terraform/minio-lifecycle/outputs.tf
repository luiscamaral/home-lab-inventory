output "lifecycle_buckets" {
  description = "Buckets with a lifecycle policy, and the days an old version is kept"
  value       = local.noncurrent_days
}

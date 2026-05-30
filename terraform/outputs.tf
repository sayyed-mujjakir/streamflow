output "vpc_id" {
  description = "VPC ID"
  value       = module.vpc.vpc_id
}

output "eks_cluster_name" {
  description = "EKS cluster name — use with: aws eks update-kubeconfig --name <name>"
  value       = module.eks.cluster_name
}

output "eks_cluster_endpoint" {
  description = "EKS API server endpoint"
  value       = module.eks.cluster_endpoint
  sensitive   = true
}

output "rds_endpoint" {
  description = "RDS instance endpoint"
  value       = module.rds.endpoint
  sensitive   = true
}

output "elasticache_endpoint" {
  description = "ElastiCache primary endpoint"
  value       = module.elasticache.primary_endpoint
  sensitive   = true
}

output "kinesis_stream_arn" {
  description = "Kinesis events stream ARN"
  value       = aws_kinesis_stream.events.arn
}

output "s3_raw_bucket" {
  description = "S3 bucket for raw events"
  value       = module.s3.raw_bucket_name
}

output "s3_processed_bucket" {
  description = "S3 bucket for processed events"
  value       = module.s3.processed_bucket_name
}

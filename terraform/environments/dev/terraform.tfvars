environment  = "dev"
aws_region   = "us-east-1"
owner        = "your-name"

vpc_cidr        = "10.0.0.0/16"
private_subnets = ["10.0.1.0/24", "10.0.2.0/24"]
public_subnets  = ["10.0.101.0/24", "10.0.102.0/24"]

eks_cluster_version = "1.29"
eks_node_groups = {
  general = {
    instance_types = ["t3.medium"]
    min_size       = 1
    max_size       = 3
    desired_size   = 2
    disk_size      = 20
  }
}

rds_instance_class    = "db.t3.micro"
rds_allocated_storage = 20

elasticache_node_type = "cache.t3.micro"
kinesis_shard_count   = 1

variable "project_name"       { type = string }
variable "environment"        { type = string }
variable "vpc_cidr"           { type = string }
variable "availability_zones" { type = list(string) }
variable "private_subnets"    { type = list(string) }
variable "public_subnets"     { type = list(string) }

output "vpc_id"             { value = aws_vpc.main.id }
output "private_subnet_ids" { value = aws_subnet.private[*].id }
output "public_subnet_ids"  { value = aws_subnet.public[*].id }

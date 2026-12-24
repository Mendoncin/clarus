output "environment" {
  value = module.stack.environment
}

output "vpc_cidr" {
  value = module.stack.vpc_cidr
}

output "domain" {
  value = module.stack.domain
}

output "acme_directory" {
  value = module.stack.acme_directory
}

output "public_ip" {
  value = module.stack.public_ip
}

output "host_instance_id" {
  value = module.stack.host_instance_id
}

output "database_master_secret_arn" {
  value = module.stack.database_master_secret_arn
}

output "postgresql" {
  value = module.stack.postgresql
}

output "runtime" {
  value = module.stack.runtime
}

output "runtime_parameter_prefix" {
  value = module.stack.runtime_parameter_prefix
}

output "recovery_bucket" {
  value = module.stack.recovery_bucket
}

output "backup_role_arn" {
  value = module.stack.backup_role_arn
}

output "data_volume_id" {
  value = module.stack.data_volume_id
}

output "notification_topic_arn" {
  value = module.stack.notification_topic_arn
}

output "environment" {
  value = var.environment
}

output "vpc_cidr" {
  value = local.vpc_cidr
}

output "domain" {
  value = aws_route53_record.host.name
}

output "acme_directory" {
  value = local.acme_directory
}

output "public_ip" {
  value = module.host.public_ip
}

output "host_instance_id" {
  value = module.host.instance_id
}

output "database_master_secret_arn" {
  value = module.database.master_secret_arn
}

output "postgresql" {
  value = module.database.postgresql
}

output "runtime" {
  value = {
    DB_HOST                    = module.database.endpoint
    DB_PORT                    = tostring(module.database.port)
    DB_NAME                    = module.database.postgresql.database
    DB_USER                    = module.database.postgresql.runtime
    PGSSLMODE                  = "verify-full"
    CLARUS_DOCUMENT_STORAGE    = "s3"
    CLARUS_S3_BUCKET           = module.storage.documents_name
    CLARUS_S3_REGION           = var.region
    CLARUS_S3_ENDPOINT         = "https://s3.${var.region}.amazonaws.com"
    CLARUS_S3_CREDENTIALS      = "identity"
    CLARUS_S3_ADDRESSING_STYLE = "path"
  }
}

output "runtime_parameter_prefix" {
  value = "${module.host.ssm_prefix}/runtime"
}

output "recovery_bucket" {
  value = module.storage.recovery_name
}

output "backup_role_arn" {
  value = module.storage.backup_role_arn
}

output "data_volume_id" {
  value = module.host.data_volume_id
}

output "notification_topic_arn" {
  value = aws_sns_topic.alarms.arn
}

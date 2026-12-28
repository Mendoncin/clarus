locals {
  environment = "staging"
}

provider "aws" {
  region              = var.region
  allowed_account_ids = [var.account_id]
  default_tags {
    tags = {
      Project     = "Clarus"
      Environment = local.environment
    }
  }
}

module "stack" {
  source                          = "../../modules/stack"
  environment                     = local.environment
  region                          = var.region
  account_id                      = var.account_id
  bucket_suffix                   = var.bucket_suffix
  domain                          = var.domain
  zone_id                         = var.zone_id
  availability_zones              = var.availability_zones
  ami_id                          = var.ami_id
  docker_package_version          = var.docker_package_version
  instance_type                   = var.instance_type
  root_volume_gib                 = var.root_volume_gib
  data_volume_gib                 = var.data_volume_gib
  engine_version                  = var.engine_version
  db_instance_class               = var.db_instance_class
  db_allocated_storage            = var.db_allocated_storage
  db_max_allocated_storage        = var.db_max_allocated_storage
  smtp_egress                     = var.smtp_egress
  recovery_retention_days         = var.recovery_retention_days
  database_connections_alarm      = var.database_connections_alarm
  database_backup_days            = var.database_backup_days
  database_backup_hour_utc        = var.database_backup_hour_utc
  database_maintenance_hour_utc   = var.database_maintenance_hour_utc
  snapshot_hour_utc               = var.snapshot_hour_utc
  staging_snapshot_retention_days = var.staging_snapshot_retention_days
  detailed_monitoring             = var.detailed_monitoring
  compose_package_version         = var.compose_package_version
}

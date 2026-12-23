locals {
  name           = "clarus-${var.environment}"
  production     = var.environment == "production"
  vpc_cidr       = local.production ? "10.40.0.0/16" : "10.41.0.0/16"
  log_retention  = 30
  snapshot_days  = local.production ? 30 : var.staging_snapshot_retention_days
  acme_directory = local.production ? "https://acme-v02.api.letsencrypt.org/directory" : "https://acme-staging-v02.api.letsencrypt.org/directory"
}

module "network" {
  source             = "../network"
  name               = local.name
  region             = var.region
  vpc_cidr           = local.vpc_cidr
  availability_zones = var.availability_zones
  smtp_egress        = var.smtp_egress
}

module "storage" {
  source                  = "../storage"
  name                    = "${local.name}-${var.bucket_suffix}"
  environment             = var.environment
  account_id              = var.account_id
  recovery_retention_days = var.recovery_retention_days
}

module "database" {
  source                = "../database"
  name                  = local.name
  environment           = var.environment
  subnet_ids            = module.network.database_subnet_ids
  security_group_id     = module.network.database_security_group_id
  engine_version        = var.engine_version
  instance_class        = var.db_instance_class
  allocated_storage     = var.db_allocated_storage
  max_allocated_storage = var.db_max_allocated_storage
  backup_retention_days = var.database_backup_days
  log_retention_days    = local.log_retention
  backup_hour_utc       = var.database_backup_hour_utc
  maintenance_hour_utc  = var.database_maintenance_hour_utc
}

module "host" {
  source                  = "../host"
  name                    = local.name
  environment             = var.environment
  region                  = var.region
  account_id              = var.account_id
  ami_id                  = var.ami_id
  instance_type           = var.instance_type
  subnet_id               = module.network.host_subnet_id
  security_group_id       = module.network.host_security_group_id
  availability_zone       = var.availability_zones[0]
  root_volume_gib         = var.root_volume_gib
  data_volume_gib         = var.data_volume_gib
  document_access         = module.storage.document_access
  docker_package_version  = var.docker_package_version
  snapshot_retention_days = local.snapshot_days
  snapshot_hour_utc       = var.snapshot_hour_utc
  detailed_monitoring     = var.detailed_monitoring
  compose_package_version = var.compose_package_version
}

mock_provider "aws" {}

run "database_policy" {
  command = plan
  module {
    source = "../../modules/database"
  }
  variables {
    name                  = "clarus-production"
    environment           = "production"
    subnet_ids            = ["subnet-00000000000000001", "subnet-00000000000000002"]
    security_group_id     = "sg-00000000000000002"
    backup_retention_days = 7
  }

  assert {
    condition     = !aws_db_instance.this.publicly_accessible && toset(aws_db_instance.this.vpc_security_group_ids) == toset([var.security_group_id]) && toset(aws_db_subnet_group.this.subnet_ids) == toset(var.subnet_ids) && !aws_db_instance.this.multi_az
    error_message = "DATABASE_PRIVATE: private single-AZ RDS in authorized network required."
  }
  assert {
    condition     = aws_db_instance.this.storage_encrypted && aws_db_instance.this.storage_type == "gp3" && aws_db_instance.this.allocated_storage == 20 && aws_db_instance.this.max_allocated_storage == 100
    error_message = "DATABASE_ENCRYPTION: encrypted gp3 and growth required."
  }
  assert {
    condition     = aws_db_instance.this.engine == "postgres" && aws_db_instance.this.engine_version == "18.7" && aws_db_instance.this.instance_class == "db.t4g.small" && aws_db_parameter_group.this.family == "postgres18" && !aws_db_instance.this.auto_minor_version_upgrade && !aws_db_instance.this.allow_major_version_upgrade && output.postgresql.pgvector == "0.8.6"
    error_message = "DATABASE_VERSION: approved PostgreSQL, pgvector reference and class required."
  }
  assert {
    condition     = anytrue([for parameter in aws_db_parameter_group.this.parameter : parameter.name == "rds.force_ssl" && parameter.value == "1"]) && aws_db_instance.this.parameter_group_name == aws_db_parameter_group.this.name
    error_message = "DATABASE_TLS: rds.force_ssl must be configured and attached."
  }
  assert {
    condition     = aws_db_instance.this.manage_master_user_password && aws_db_instance.this.db_name == "clarus_local" && aws_db_instance.this.username == "clarus_admin" && output.postgresql.owner == "clarus_owner" && output.postgresql.runtime == "clarus_app"
    error_message = "DATABASE_IDENTITY: service-managed master password and existing PostgreSQL role names required."
  }
  assert {
    condition     = aws_db_instance.this.deletion_protection && !aws_db_instance.this.skip_final_snapshot && aws_db_instance.this.final_snapshot_identifier == "clarus-production-final" && aws_db_instance.this.backup_retention_period >= 7 && !aws_db_instance.this.delete_automated_backups
    error_message = "DATABASE_PROTECTION: deletion, final snapshot and backups must match environment."
  }
  assert {
    condition     = aws_db_instance.this.backup_window == "04:00-04:30" && aws_db_instance.this.maintenance_window == "sun:06:00-sun:07:00"
    error_message = "DATABASE_WINDOWS: approved backup and initial maintenance windows required."
  }
  assert {
    condition     = toset(aws_db_instance.this.enabled_cloudwatch_logs_exports) == toset(["postgresql", "upgrade"]) && alltrue([for group in aws_cloudwatch_log_group.database : group.retention_in_days == 30])
    error_message = "DATABASE_LOGS: PostgreSQL logs and retention required."
  }
}

run "invalid_engine" {
  command = plan
  module {
    source = "../../modules/database"
  }
  variables {
    name                  = "clarus-production"
    environment           = "production"
    subnet_ids            = ["subnet-00000000000000001", "subnet-00000000000000002"]
    security_group_id     = "sg-00000000000000002"
    backup_retention_days = 7
    engine_version        = "17.1"
  }
  expect_failures = [var.engine_version]
}

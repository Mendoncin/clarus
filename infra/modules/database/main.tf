locals {
  production         = var.environment == "production"
  logs               = toset(["postgresql", "upgrade"])
  pgvector_reference = "0.8.6"
}

resource "aws_db_subnet_group" "this" {
  name       = var.name
  subnet_ids = var.subnet_ids
}

resource "aws_db_parameter_group" "this" {
  name   = "${var.name}-postgres18"
  family = "postgres18"
  parameter {
    name         = "rds.force_ssl"
    value        = "1"
    apply_method = "pending-reboot"
  }
}

resource "aws_cloudwatch_log_group" "database" {
  for_each          = local.logs
  name              = "/aws/rds/instance/${var.name}/${each.key}"
  retention_in_days = var.log_retention_days
}

resource "aws_db_instance" "this" {
  identifier                  = var.name
  engine                      = "postgres"
  engine_version              = var.engine_version
  instance_class              = var.instance_class
  db_name                     = "clarus_local"
  username                    = "clarus_admin"
  manage_master_user_password = true
  port                        = 5432

  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [var.security_group_id]
  parameter_group_name   = aws_db_parameter_group.this.name
  publicly_accessible    = false
  multi_az               = false

  storage_type          = "gp3"
  storage_encrypted     = true
  allocated_storage     = var.allocated_storage
  max_allocated_storage = var.max_allocated_storage

  auto_minor_version_upgrade  = false
  allow_major_version_upgrade = false
  apply_immediately           = false
  backup_retention_period     = var.backup_retention_days
  backup_window               = format("%02d:00-%02d:30", var.backup_hour_utc, var.backup_hour_utc)
  maintenance_window          = format("sun:%02d:00-sun:%02d:00", var.maintenance_hour_utc, var.maintenance_hour_utc + 1)
  deletion_protection         = local.production
  skip_final_snapshot         = !local.production
  final_snapshot_identifier   = local.production ? "${var.name}-final" : null
  delete_automated_backups    = !local.production
  copy_tags_to_snapshot       = true

  enabled_cloudwatch_logs_exports = local.logs
  depends_on                      = [aws_cloudwatch_log_group.database]

  lifecycle {
    precondition {
      condition     = var.backup_hour_utc != var.maintenance_hour_utc
      error_message = "RDS backup and maintenance windows must not overlap."
    }
    precondition {
      condition     = !local.production || var.backup_retention_days >= 7
      error_message = "Production requires at least seven days of automated RDS backups."
    }
    precondition {
      condition     = var.max_allocated_storage >= ceil(var.allocated_storage * 1.1)
      error_message = "RDS auto-scaling ceiling must be at least 10% above allocated storage."
    }
    precondition {
      condition     = var.name == "clarus-${var.environment}"
      error_message = "RDS identifier must match the environment."
    }
  }
}

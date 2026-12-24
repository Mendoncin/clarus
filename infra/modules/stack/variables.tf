variable "environment" {
  type = string
  validation {
    condition     = contains(["production", "staging"], var.environment)
    error_message = "Environment must be production or staging."
  }
}

variable "region" {
  type = string
}

variable "account_id" {
  type = string
}

variable "bucket_suffix" {
  type = string
}

variable "domain" {
  type = string
}

variable "zone_id" {
  type = string
}

variable "availability_zones" {
  type = list(string)
}

variable "ami_id" {
  type = string
}

variable "docker_package_version" {
  type = string
}

variable "instance_type" {
  type = string
}

variable "root_volume_gib" {
  type = number
}

variable "data_volume_gib" {
  type = number
}

variable "engine_version" {
  type = string
}

variable "db_instance_class" {
  type = string
}

variable "db_allocated_storage" {
  type = number
}

variable "db_max_allocated_storage" {
  type = number
}

variable "smtp_egress" {
  type = object({
    port              = number
    destination_cidrs = set(string)
  })
  default = null
}

variable "recovery_retention_days" {
  type = number
}

variable "database_connections_alarm" {
  type = number
  validation {
    condition     = var.database_connections_alarm > 0 && floor(var.database_connections_alarm) == var.database_connections_alarm
    error_message = "Provide a positive whole-number connections threshold."
  }
}

variable "database_backup_days" {
  type = number
}

variable "compose_package_version" {
  type = string
  validation {
    condition     = can(regex("^[0-9][0-9A-Za-z.+:~_-]+$", var.compose_package_version))
    error_message = "Supply an exact Ubuntu docker-compose-v2 package version."
  }
}

variable "detailed_monitoring" {
  type    = bool
  default = true
}

variable "database_backup_hour_utc" {
  type    = number
  default = 4
  validation {
    condition     = var.database_backup_hour_utc >= 0 && var.database_backup_hour_utc <= 23 && floor(var.database_backup_hour_utc) == var.database_backup_hour_utc
    error_message = "Supply a UTC hour from 0 to 23."
  }
}

variable "database_maintenance_hour_utc" {
  type    = number
  default = 6
  validation {
    condition     = var.database_maintenance_hour_utc >= 0 && var.database_maintenance_hour_utc <= 22 && floor(var.database_maintenance_hour_utc) == var.database_maintenance_hour_utc
    error_message = "Supply a UTC hour from 0 to 22."
  }
}

variable "snapshot_hour_utc" {
  type    = number
  default = 5
  validation {
    condition     = var.snapshot_hour_utc >= 0 && var.snapshot_hour_utc <= 23 && floor(var.snapshot_hour_utc) == var.snapshot_hour_utc && var.snapshot_hour_utc != var.database_backup_hour_utc && var.snapshot_hour_utc != var.database_maintenance_hour_utc
    error_message = "Supply a whole UTC snapshot hour distinct from backup and maintenance."
  }
}

variable "staging_snapshot_retention_days" {
  type    = number
  default = 7
  validation {
    condition     = var.staging_snapshot_retention_days >= 1 && var.staging_snapshot_retention_days <= 365 && floor(var.staging_snapshot_retention_days) == var.staging_snapshot_retention_days
    error_message = "Staging snapshot retention must be 1–365 whole days."
  }
}

variable "account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Provide the intended twelve-digit AWS account ID."
  }
}

variable "region" {
  type    = string
  default = "sa-east-1"
  validation {
    condition     = can(regex("^[a-z]{2}-[a-z]+-[0-9]+$", var.region))
    error_message = "Supply a regional AWS identifier."
  }
}

variable "availability_zones" {
  type    = list(string)
  default = ["sa-east-1a", "sa-east-1b"]
  validation {
    condition     = length(var.availability_zones) == 2 && length(distinct(var.availability_zones)) == 2 && alltrue([for zone in var.availability_zones : startswith(zone, var.region)])
    error_message = "Provide two distinct availability zones within the selected region."
  }
}

variable "bucket_suffix" {
  type = string
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{2,28}[a-z0-9]$", var.bucket_suffix))
    error_message = "Provide a globally unique lowercase bucket suffix of 4–30 characters."
  }
}

variable "domain" {
  type = string
  validation {
    condition     = can(regex("^([a-z0-9][a-z0-9-]*\\.)+[a-z]{2,}$", var.domain)) && startswith(var.domain, "staging.")
    error_message = "Supply an environment-appropriate fully qualified domain."
  }
}

variable "zone_id" {
  type = string
  validation {
    condition     = can(regex("^Z[A-Z0-9]+$", var.zone_id))
    error_message = "Supply an explicit existing Route 53 hosted zone ID."
  }
}

variable "ami_id" {
  type = string
  validation {
    condition     = can(regex("^ami-[0-9a-f]{17}$", var.ami_id))
    error_message = "Supply an explicit AMD64 Ubuntu 24.04 AMI ID."
  }
}

variable "docker_package_version" {
  type = string
  validation {
    condition     = can(regex("^[0-9][0-9A-Za-z.+:~_-]+$", var.docker_package_version))
    error_message = "Supply an exact Ubuntu docker.io package version."
  }
}

variable "instance_type" {
  type    = string
  default = "t3a.medium"
}

variable "root_volume_gib" {
  type    = number
  default = 30
}

variable "data_volume_gib" {
  type    = number
  default = 30
}

variable "engine_version" {
  type    = string
  default = "18.7"
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.small"
}

variable "db_allocated_storage" {
  type    = number
  default = 20
}

variable "db_max_allocated_storage" {
  type    = number
  default = 100
}

variable "smtp_egress" {
  description = "Outbound SMTP submission. Null keeps it closed. Opening it requires an approved destination (D-F3B-R03)."
  type = object({
    port              = number
    destination_cidrs = set(string)
  })
  default = null
}

variable "recovery_retention_days" {
  type    = number
  default = 30
}

variable "database_connections_alarm" {
  type    = number
  default = 80
}

variable "database_backup_days" {
  type    = number
  default = 1
  validation {
    condition     = var.database_backup_days >= 1 && var.database_backup_days <= 35 && floor(var.database_backup_days) == var.database_backup_days && var.recovery_retention_days > var.database_backup_days
    error_message = "Backup retention must be 1–35 whole days and shorter than document recovery retention."
  }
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

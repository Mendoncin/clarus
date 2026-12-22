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

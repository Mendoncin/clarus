variable "name" {
  type = string
}

variable "environment" {
  type = string
  validation {
    condition     = contains(["production", "staging"], var.environment)
    error_message = "Environment must be production or staging."
  }
}

variable "subnet_ids" {
  type = list(string)
  validation {
    condition     = length(var.subnet_ids) == 2
    error_message = "RDS requires two private subnets."
  }
}

variable "security_group_id" {
  type = string
}

variable "engine_version" {
  type    = string
  default = "18.7"
  validation {
    condition     = can(regex("^18\\.[0-9]+$", var.engine_version))
    error_message = "Use an explicit PostgreSQL 18 minor version with the postgres18 family."
  }
}

variable "instance_class" {
  type    = string
  default = "db.t4g.small"
  validation {
    condition     = can(regex("^db\\.[a-z0-9]+\\.[a-z0-9]+$", var.instance_class))
    error_message = "Supply an explicit RDS instance class."
  }
}

variable "allocated_storage" {
  type    = number
  default = 20
  validation {
    condition     = var.allocated_storage >= 20 && floor(var.allocated_storage) == var.allocated_storage
    error_message = "Allocated storage must be at least 20 GiB."
  }
}

variable "max_allocated_storage" {
  type    = number
  default = 100
  validation {
    condition     = var.max_allocated_storage >= 22 && floor(var.max_allocated_storage) == var.max_allocated_storage
    error_message = "Provide a whole-number storage growth ceiling of at least 22 GiB."
  }
}

variable "backup_retention_days" {
  type = number
  validation {
    condition     = var.backup_retention_days >= 1 && var.backup_retention_days <= 35 && floor(var.backup_retention_days) == var.backup_retention_days
    error_message = "RDS backup retention must be 1–35 whole days."
  }
}

variable "log_retention_days" {
  type    = number
  default = 30
}

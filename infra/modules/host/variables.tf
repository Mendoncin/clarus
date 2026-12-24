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

variable "region" {
  type = string
}

variable "account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Provide a twelve-digit AWS account ID."
  }
}

variable "ami_id" {
  type = string
  validation {
    condition     = can(regex("^ami-[0-9a-f]{17}$", var.ami_id))
    error_message = "Select an explicit 17-digit hexadecimal AMI ID."
  }
}

variable "instance_type" {
  type    = string
  default = "t3a.medium"
  validation {
    condition     = can(regex("^t3a\\.(nano|micro|small|medium|large|xlarge|2xlarge)$", var.instance_type))
    error_message = "Select an amd64 t3a instance size."
  }
}

variable "subnet_id" {
  type = string
}

variable "security_group_id" {
  type = string
}

variable "availability_zone" {
  type = string
}

variable "root_volume_gib" {
  type    = number
  default = 30
  validation {
    condition     = var.root_volume_gib >= 20 && floor(var.root_volume_gib) == var.root_volume_gib
    error_message = "Root volume must be at least 20 GiB."
  }
}

variable "data_volume_gib" {
  type    = number
  default = 30
  validation {
    condition     = var.data_volume_gib >= 10 && floor(var.data_volume_gib) == var.data_volume_gib
    error_message = "Data volume must be at least 10 GiB."
  }
}

variable "document_access" {
  type = list(object({
    Sid      = string
    Effect   = string
    Action   = list(string)
    Resource = list(string)
  }))
}

variable "docker_package_version" {
  type = string
  validation {
    condition     = can(regex("^[0-9][0-9A-Za-z.+:~_-]+$", var.docker_package_version))
    error_message = "Supply an exact Ubuntu docker.io package version."
  }
}

variable "snapshot_retention_days" {
  type = number
  validation {
    condition     = var.snapshot_retention_days >= 1 && var.snapshot_retention_days <= 365 && floor(var.snapshot_retention_days) == var.snapshot_retention_days
    error_message = "Snapshot retention must be 1–365 whole days."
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

variable "snapshot_hour_utc" {
  type    = number
  default = 5
  validation {
    condition     = var.snapshot_hour_utc >= 0 && var.snapshot_hour_utc <= 23 && floor(var.snapshot_hour_utc) == var.snapshot_hour_utc
    error_message = "Supply a UTC hour from 0 to 23."
  }
}

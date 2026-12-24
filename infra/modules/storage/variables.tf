variable "name" {
  type = string
  validation {
    condition     = can(regex("^clarus-(production|staging)-[a-z0-9-]{3,30}[a-z0-9]$", var.name))
    error_message = "Use an environment-qualified, globally unique bucket prefix."
  }
}

variable "environment" {
  type = string
  validation {
    condition     = contains(["production", "staging"], var.environment)
    error_message = "Environment must be production or staging."
  }
}

variable "recovery_retention_days" {
  type    = number
  default = 30
  validation {
    condition     = var.recovery_retention_days >= 1 && var.recovery_retention_days == floor(var.recovery_retention_days)
    error_message = "Recovery retention must be a positive whole number of days."
  }
}

variable "account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Provide an AWS account ID of twelve digits."
  }
}

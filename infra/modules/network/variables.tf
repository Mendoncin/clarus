variable "name" {
  type = string
}

variable "region" {
  type = string
}

variable "vpc_cidr" {
  type = string
  validation {
    condition     = can(cidrsubnet(var.vpc_cidr, 4, 2)) && can(cidrnetmask(var.vpc_cidr))
    error_message = "Provide an IPv4 VPC CIDR with room for sixteen subnets."
  }
}

variable "availability_zones" {
  type = list(string)
  validation {
    condition     = length(var.availability_zones) == 2 && length(distinct(var.availability_zones)) == 2
    error_message = "Provide two distinct availability zones."
  }
}

variable "smtp_egress" {
  description = "Outbound SMTP submission. Null keeps it closed. Opening it requires an approved destination (D-F3B-R03)."
  type = object({
    port              = number
    destination_cidrs = set(string)
  })
  default = null
  validation {
    condition     = var.smtp_egress == null ? true : contains([465, 587], var.smtp_egress.port)
    error_message = "SMTP must use authenticated submission on port 465 or 587."
  }
  validation {
    condition = var.smtp_egress == null ? true : length(var.smtp_egress.destination_cidrs) > 0 && alltrue([
      for cidr in var.smtp_egress.destination_cidrs : can(cidrnetmask(cidr)) && try(tonumber(split("/", cidr)[1]) >= 16, false)
    ])
    error_message = "SMTP destinations must be explicit IPv4 ranges of the approved provider, /16 or narrower."
  }
}

mock_provider "aws" {}

run "network_policy" {
  command = plan
  module {
    source = "../../modules/network"
  }
  variables {
    name               = "clarus-production"
    region             = "sa-east-1"
    vpc_cidr           = "10.40.0.0/16"
    availability_zones = ["sa-east-1a", "sa-east-1b"]
  }

  override_resource {
    target = aws_security_group.host
    values = { id = "sg-00000000000000001" }
  }
  override_resource {
    target = aws_security_group.database
    values = { id = "sg-00000000000000002" }
  }
  override_resource {
    target = aws_route_table.public
    values = { id = "rtb-00000000000000001" }
  }
  override_resource {
    target = aws_route_table.private
    values = { id = "rtb-00000000000000002" }
  }
  assert {
    condition     = aws_vpc.this.cidr_block == "10.40.0.0/16" && aws_vpc.this.enable_dns_support && aws_vpc.this.enable_dns_hostnames
    error_message = "NETWORK_VPC: dedicated VPC and DNS required."
  }
  assert {
    condition     = length(aws_default_security_group.closed.ingress) == 0 && length(aws_default_security_group.closed.egress) == 0
    error_message = "NETWORK_DEFAULT_SG: unused default security group must have no rules."
  }
  assert {
    condition     = length(aws_subnet.database) == 2 && length(distinct(aws_subnet.database[*].availability_zone)) == 2 && alltrue([for subnet in aws_subnet.database : !subnet.map_public_ip_on_launch])
    error_message = "NETWORK_PRIVATE_SUBNETS: two private database zones required."
  }
  assert {
    condition     = aws_route_table.public.id != aws_route_table.private.id && aws_route.internet.destination_cidr_block == "0.0.0.0/0" && aws_route_table_association.host.route_table_id == aws_route_table.public.id && alltrue([for association in aws_route_table_association.database : association.route_table_id == aws_route_table.private.id])
    error_message = "NETWORK_ROUTES: only the host uses the public route table."
  }
  assert {
    condition     = toset([for rule in aws_vpc_security_group_ingress_rule.web : rule.from_port]) == toset([80, 443]) && alltrue([for rule in aws_vpc_security_group_ingress_rule.web : rule.cidr_ipv4 == "0.0.0.0/0" && rule.ip_protocol == "tcp" && rule.from_port == rule.to_port && rule.cidr_ipv6 == null && rule.prefix_list_id == null && rule.referenced_security_group_id == null && rule.security_group_id == aws_security_group.host.id])
    error_message = "NETWORK_WEB: exactly HTTP and HTTPS may enter publicly."
  }
  assert {
    condition     = aws_vpc_security_group_ingress_rule.postgres.from_port == 5432 && aws_vpc_security_group_ingress_rule.postgres.to_port == 5432 && aws_vpc_security_group_ingress_rule.postgres.ip_protocol == "tcp" && aws_vpc_security_group_ingress_rule.postgres.cidr_ipv4 == null && aws_vpc_security_group_ingress_rule.postgres.referenced_security_group_id == aws_security_group.host.id && aws_vpc_security_group_ingress_rule.postgres.security_group_id == aws_security_group.database.id && aws_security_group.host.id != aws_security_group.database.id
    error_message = "NETWORK_POSTGRES: PostgreSQL ingress must be from the host security group."
  }
  assert {
    condition = alltrue([for rule in [aws_vpc_security_group_egress_rule.https] :
      rule.cidr_ipv4 == "0.0.0.0/0" && rule.cidr_ipv6 == null && rule.prefix_list_id == null && rule.referenced_security_group_id == null &&
      rule.ip_protocol == "tcp" && rule.from_port == 443 && rule.to_port == 443 && rule.security_group_id == aws_security_group.host.id
      ]) && alltrue([for rule in [aws_vpc_security_group_egress_rule.postgres] :
      rule.cidr_ipv4 == null && rule.cidr_ipv6 == null && rule.prefix_list_id == null && rule.referenced_security_group_id == aws_security_group.database.id &&
      rule.ip_protocol == "tcp" && rule.from_port == 5432 && rule.to_port == 5432 && rule.security_group_id == aws_security_group.host.id
    ])
    error_message = "NETWORK_EGRESS: outbound access is exactly HTTPS and PostgreSQL to the database group."
  }
  assert {
    condition     = length(aws_vpc_security_group_egress_rule.smtp) == 0
    error_message = "NETWORK_SMTP: SMTP egress must be disabled by default."
  }
  assert {
    condition     = alltrue([for group in [aws_security_group.host, aws_security_group.database] : length(group.ingress) == 0 && length(group.egress) == 0])
    error_message = "NETWORK_INLINE: security groups must not carry inline rules."
  }
  assert {
    condition     = aws_vpc_endpoint.s3.vpc_endpoint_type == "Gateway" && aws_vpc_endpoint.s3.service_name == "com.amazonaws.sa-east-1.s3" && toset(aws_vpc_endpoint.s3.route_table_ids) == toset([aws_route_table.public.id])
    error_message = "NETWORK_S3: gateway endpoint must serve the host route table."
  }
}

run "invalid_zones" {
  command = plan
  module {
    source = "../../modules/network"
  }
  variables {
    name               = "clarus-production"
    region             = "sa-east-1"
    vpc_cidr           = "10.40.0.0/16"
    availability_zones = ["sa-east-1a", "sa-east-1a"]
  }
  expect_failures = [var.availability_zones]
}

run "smtp_restricted_when_enabled" {
  command = plan
  module {
    source = "../../modules/network"
  }
  variables {
    name               = "clarus-production"
    region             = "sa-east-1"
    vpc_cidr           = "10.40.0.0/16"
    availability_zones = ["sa-east-1a", "sa-east-1b"]
    smtp_egress        = { port = 587, destination_cidrs = ["192.0.2.0/24"] }
  }
  assert {
    condition = length(aws_vpc_security_group_egress_rule.smtp) == 1 && alltrue([for rule in aws_vpc_security_group_egress_rule.smtp :
      rule.cidr_ipv4 == "192.0.2.0/24" && rule.cidr_ipv6 == null && rule.ip_protocol == "tcp" && rule.from_port == 587 && rule.to_port == 587
    ])
    error_message = "NETWORK_SMTP_SCOPE: SMTP must reach only the approved destination and port."
  }
}

run "smtp_any_destination" {
  command = plan
  module {
    source = "../../modules/network"
  }
  variables {
    name               = "clarus-production"
    region             = "sa-east-1"
    vpc_cidr           = "10.40.0.0/16"
    availability_zones = ["sa-east-1a", "sa-east-1b"]
    smtp_egress        = { port = 587, destination_cidrs = ["0.0.0.0/0"] }
  }
  expect_failures = [var.smtp_egress]
}

run "smtp_broad_destination" {
  command = plan
  module {
    source = "../../modules/network"
  }
  variables {
    name               = "clarus-production"
    region             = "sa-east-1"
    vpc_cidr           = "10.40.0.0/16"
    availability_zones = ["sa-east-1a", "sa-east-1b"]
    smtp_egress        = { port = 587, destination_cidrs = ["192.0.2.0/24", "0.0.0.0/1"] }
  }
  expect_failures = [var.smtp_egress]
}

run "smtp_no_destination" {
  command = plan
  module {
    source = "../../modules/network"
  }
  variables {
    name               = "clarus-production"
    region             = "sa-east-1"
    vpc_cidr           = "10.40.0.0/16"
    availability_zones = ["sa-east-1a", "sa-east-1b"]
    smtp_egress        = { port = 587, destination_cidrs = [] }
  }
  expect_failures = [var.smtp_egress]
}

run "smtp_unauthenticated_port" {
  command = plan
  module {
    source = "../../modules/network"
  }
  variables {
    name               = "clarus-production"
    region             = "sa-east-1"
    vpc_cidr           = "10.40.0.0/16"
    availability_zones = ["sa-east-1a", "sa-east-1b"]
    smtp_egress        = { port = 25, destination_cidrs = ["192.0.2.0/24"] }
  }
  expect_failures = [var.smtp_egress]
}

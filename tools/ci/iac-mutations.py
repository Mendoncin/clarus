"""Prove policy assertions fail on valid, isolated configuration mutations."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Each worker may run a provider process of several hundred megabytes.
WORKERS = min(3, os.cpu_count() or 1)


@dataclass(frozen=True)
class Mutation:
    name: str
    path: str
    before: str
    after: str
    test: str
    reasons: tuple[str, ...]
    environment: str = "production"
    # New files of the mutated tree, as (path, content).
    files: tuple[tuple[str, str], ...] = ()


HTTPS = """resource "aws_vpc_security_group_egress_rule" "https" {
  security_group_id = aws_security_group.host.id
  description       = "Outbound HTTPS"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}
"""
ALL_EGRESS = """
resource "aws_vpc_security_group_egress_rule" "all" {
  security_group_id = aws_security_group.host.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}
"""
HTTP_EGRESS = """
resource "aws_vpc_security_group_egress_rule" "http" {
  security_group_id = aws_security_group.host.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
}
"""
LEGACY_SSH = """
resource "aws_security_group_rule" "ssh" {
  type              = "ingress"
  security_group_id = aws_security_group.host.id
  cidr_blocks       = ["0.0.0.0/0"]
  protocol          = "tcp"
  from_port         = 22
  to_port           = 22
}
"""
HOST_GROUP = """  description = "Public HTTP/S ingress, restricted egress"
"""
INLINE_SSH = """  ingress {
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
"""
ADMINISTRATOR = """resource "aws_iam_role_policy_attachment" "extra" {
  role       = aws_iam_role.host.name
  policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess"
}

"""
# A module that the architecture does not have, called from the stack.
STACK_HOST = 'module "host" {\n'


def shadow(meta):
    return f'module "shadow" {{\n  source   = "../shadow"\n  {meta}\n}}\n\n{STACK_HOST}'


SHADOW_ADMINISTRATOR = """resource "aws_iam_role_policy_attachment" "extra" {
  role       = "clarus-production-host"
  policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess"
}
"""
SHADOW_ROLE = """resource "aws_iam_role" "extra" {
  name = "extra"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { AWS = "*" } }]
  })
}
"""
SHADOW_NESTED = """terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

module "inner" {
  source   = "./inner"
  for_each = toset(["a"])
}
"""
SECOND_VM = """resource "aws_spot_instance_request" "extra" {
  ami                    = var.ami_id
  instance_type          = "t3a.medium"
  subnet_id              = var.subnet_id
  vpc_security_group_ids = [var.security_group_id]
  iam_instance_profile   = aws_iam_instance_profile.this.name
}

"""
CONNECT_ENDPOINT = """
resource "aws_ec2_instance_connect_endpoint" "extra" {
  subnet_id          = aws_subnet.host.id
  security_group_ids = [aws_security_group.host.id]
}
"""
PRIVATE_TABLE = """resource "aws_route_table" "private" {
  vpc_id = aws_vpc.this.id
"""
INTERNET_ROUTE = """  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.this.id
  }
"""
DYNAMIC_ROUTE = """  dynamic "route" {
    for_each = toset(["0.0.0.0/0"])
    content {
      cidr_block = route.value
      gateway_id = aws_internet_gateway.this.id
    }
  }
"""
EXECUTOR = 'role/${local.identity_prefix}-backup-executor" } }\n'
# Closes the only statement of a trust policy and opens the role to any account.
OPEN_STATEMENT = """    }, {
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { AWS = "*" }
    }]"""
ANY_ACTION = """      }, {
        Effect   = "Allow"
        Action   = ["*"]
        Resource = ["*"]
      }
"""

MUTATIONS = (
    Mutation(
        "bucket-public",
        "modules/storage/main.tf",
        """block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true""",
        """block_public_acls       = false
  block_public_policy     = false
  ignore_public_acls      = false
  restrict_public_buckets = false""",
        "storage",
        ("STORAGE_PUBLIC", "STORAGE_PUBLIC_POLICY"),
    ),
    Mutation(
        "document-versioning",
        "modules/storage/main.tf",
        'bucket = local.bucket_ids["documents"]\n  versioning_configuration {\n    status = "Disabled"',
        'bucket = local.bucket_ids["documents"]\n  versioning_configuration {\n    status = "Enabled"',
        "storage",
        ("STORAGE_VERSIONING",),
    ),
    Mutation(
        "rds-public",
        "modules/database/main.tf",
        "publicly_accessible    = false",
        "publicly_accessible    = true",
        "database",
        ("DATABASE_PRIVATE",),
    ),
    Mutation(
        "rds-unencrypted",
        "modules/database/main.tf",
        "storage_encrypted     = true",
        "storage_encrypted     = false",
        "database",
        ("DATABASE_ENCRYPTION",),
    ),
    Mutation(
        "postgres-public",
        "modules/network/main.tf",
        "referenced_security_group_id = aws_security_group.host.id",
        'cidr_ipv4 = "0.0.0.0/0"',
        "network",
        ("NETWORK_POSTGRES",),
    ),
    Mutation(
        "ssh-public",
        "modules/network/main.tf",
        'toset(["80", "443"])',
        'toset(["22", "80", "443"])',
        "network",
        ("NETWORK_WEB",),
    ),
    Mutation(
        "imdsv1",
        "modules/host/main.tf",
        'http_tokens                 = "required"',
        'http_tokens                 = "optional"',
        "host",
        ("HOST_IMDS",),
    ),
    Mutation(
        "iam-admin",
        "modules/host/iam.tf",
        'Action   = ["ssm:UpdateInstanceInformation"]',
        'Action   = ["*"]',
        "host",
        ("HOST_IAM_SCOPE",),
    ),
    Mutation(
        "secret-variable",
        "envs/production/variables.tf",
        'variable "account_id" {',
        'variable "runtime_password" {\n  type = string\n  default = "synthetic-mutation-value"\n}\n\nvariable "account_id" {',
        "static",
        ("SECRET_VARIABLE",),
    ),
    Mutation(
        "production-deletion",
        "modules/database/main.tf",
        "deletion_protection         = local.production",
        "deletion_protection         = false",
        "database",
        ("DATABASE_PROTECTION",),
    ),
    Mutation(
        "document-expiration",
        "modules/storage/main.tf",
        'id     = "abort-incomplete-uploads"\n    status = "Enabled"\n    filter {}',
        'id     = "abort-incomplete-uploads"\n    status = "Enabled"\n    filter {}\n    expiration {\n      days = 1\n    }',
        "storage",
        ("STORAGE_EXPIRATION",),
    ),
    Mutation(
        "application-recovery",
        "modules/storage/iam.tf",
        'Resource = ["${local.bucket_arns.documents}/d/s3/*"]',
        'Resource = ["${local.bucket_arns.documents}/d/s3/*", "${local.bucket_arns.recovery}/*"]',
        "storage",
        ("STORAGE_DOCUMENT_IAM",),
    ),
    Mutation(
        "s3-no-tls",
        "modules/storage/main.tf",
        '"aws:SecureTransport" = "false"',
        '"aws:SecureTransport" = "true"',
        "storage",
        ("STORAGE_TLS",),
    ),
    Mutation(
        "rds-no-tls",
        "modules/database/main.tf",
        'value        = "1"',
        'value        = "0"',
        "database",
        ("DATABASE_TLS",),
    ),
    Mutation(
        "mixed-environment",
        "modules/stack/main.tf",
        'local.production ? "10.40.0.0/16" : "10.41.0.0/16"',
        '"10.41.0.0/16"',
        "stack",
        ("STACK_ENVIRONMENT",),
    ),
    # Regressions the independent review proved undetected (R-02 to R-06) and the
    # boundaries of decisions D-F3B-R01 to D-F3B-R04.
    Mutation(
        "egress-port-range",
        "modules/network/main.tf",
        HTTPS,
        HTTPS.replace("to_port           = 443", "to_port           = 65535"),
        "network",
        ("NETWORK_EGRESS",),
    ),
    Mutation(
        "egress-udp",
        "modules/network/main.tf",
        HTTPS,
        HTTPS.replace('"tcp"', '"udp"'),
        "network",
        ("NETWORK_EGRESS",),
    ),
    Mutation(
        "ssh-inline",
        "modules/network/main.tf",
        HOST_GROUP,
        HOST_GROUP + INLINE_SSH,
        "network",
        ("NETWORK_INLINE",),
    ),
    Mutation(
        "ssh-inline-effective",
        "modules/network/main.tf",
        HOST_GROUP,
        HOST_GROUP + INLINE_SSH,
        "effective",
        ("INLINE_RULE",),
    ),
    Mutation(
        "egress-all-added",
        "modules/network/main.tf",
        HTTPS,
        HTTPS + ALL_EGRESS,
        "effective",
        ("UNAPPROVED_RESOURCE",),
    ),
    Mutation(
        "egress-http-restored",
        "modules/network/main.tf",
        HTTPS,
        HTTPS + HTTP_EGRESS,
        "effective",
        ("UNAPPROVED_RESOURCE",),
        "staging",
    ),
    Mutation(
        "ssh-legacy-rule",
        "modules/network/main.tf",
        HTTPS,
        HTTPS + LEGACY_SSH,
        "effective",
        ("UNAPPROVED_RESOURCE",),
    ),
    Mutation(
        "rule-wrong-group",
        "modules/network/main.tf",
        HTTPS,
        HTTPS.replace("aws_security_group.host.id", "aws_security_group.database.id"),
        "effective",
        ("RULE_MISMATCH",),
    ),
    Mutation(
        "smtp-default-enabled",
        "envs/staging/variables.tf",
        "    destination_cidrs = set(string)\n  })\n  default = null",
        '    destination_cidrs = set(string)\n  })\n  default = { port = 587, destination_cidrs = ["192.0.2.0/24"] }',
        "effective",
        ("UNAPPROVED_RESOURCE",),
        "staging",
    ),
    Mutation(
        "iam-managed-policy",
        "modules/host/iam.tf",
        'resource "aws_iam_role" "snapshots" {',
        ADMINISTRATOR + 'resource "aws_iam_role" "snapshots" {',
        "effective",
        ("UNAPPROVED_RESOURCE",),
    ),
    Mutation(
        "bootstrap-http",
        "modules/host/main.tf",
        "https://security.ubuntu.com",
        "http://security.ubuntu.com",
        "host",
        ("HOST_PACKAGES",),
    ),
    Mutation(
        "ami-any-owner",
        "modules/host/main.tf",
        '  owners = ["099720109477"] # Canonical\n',
        "",
        "host",
        ("HOST_ARCHITECTURE",),
    ),
    Mutation(
        "imds-unwired",
        "modules/host/main.tf",
        "ExecStartPre=/usr/local/sbin/clarus-imds-filter\\n",
        "",
        "host",
        ("HOST_BOOTSTRAP",),
    ),
    Mutation(
        "imds-neutralized",
        "modules/host/imds-filter.sh",
        """iptables -w -C CLARUS_IMDS -j DROP 2>/dev/null ||
  iptables -w -A CLARUS_IMDS -j DROP""",
        """iptables -w -C CLARUS_IMDS -j RETURN 2>/dev/null ||
  iptables -w -A CLARUS_IMDS -j RETURN""",
        "imds",
        ("IMDS_EXPOSED",),
    ),
    Mutation(
        "imds-any-bridge",
        "modules/host/imds-filter.sh",
        "iptables -w -I CLARUS_IMDS 1 -i br-clarus-aws -j RETURN",
        "iptables -w -I CLARUS_IMDS 1 -i br-clarus+ -j RETURN",
        "imds",
        ("IMDS_DUPLICATED", "IMDS_EXPOSED"),
    ),
    Mutation(
        "imds-not-attached",
        "modules/host/imds-filter.sh",
        "iptables -w -I DOCKER-USER 1 -d 169.254.169.254/32 -j CLARUS_IMDS",
        "true",
        "imds",
        ("IMDS_EXPOSED",),
    ),
    Mutation(
        "imds-too-broad",
        "modules/host/imds-filter.sh",
        "iptables -w -I DOCKER-USER 1 -d 169.254.169.254/32 -j CLARUS_IMDS",
        "iptables -w -I DOCKER-USER 1 -j CLARUS_IMDS",
        "imds",
        ("IMDS_BLOCKED", "IMDS_DUPLICATED", "IMDS_OVERREACH"),
    ),
    Mutation(
        "recovery-not-expiring",
        "modules/storage/main.tf",
        'id     = "expire-recovery-copies"\n    status = "Enabled"',
        'id     = "expire-recovery-copies"\n    status = "Disabled"',
        "storage",
        ("STORAGE_RECOVERY",),
    ),
    Mutation(
        "recovery-versioned",
        "modules/storage/main.tf",
        'bucket = local.bucket_ids["recovery"]\n  versioning_configuration {\n    status = "Disabled"',
        'bucket = local.bucket_ids["recovery"]\n  versioning_configuration {\n    status = "Enabled"',
        "storage",
        ("STORAGE_RECOVERY",),
    ),
    Mutation(
        "snapshot-role-wildcard",
        "modules/host/iam.tf",
        'Action   = ["ec2:CreateSnapshot"]',
        'Action   = ["ec2:*"]',
        "host",
        ("HOST_SNAPSHOT_IAM",),
    ),
    Mutation(
        "snapshot-role-all-volumes",
        "modules/host/iam.tf",
        "volume/${local.data_volume_id}",
        "volume/*",
        "host",
        ("HOST_SNAPSHOT_IAM",),
    ),
    Mutation(
        "kms-policy-public",
        "modules/stack/observability.tf",
        'Principal = { Service = "cloudwatch.amazonaws.com" }',
        'Principal = "*"',
        "stack",
        ("STACK_KMS",),
    ),
    Mutation(
        "kms-without-rotation",
        "modules/stack/observability.tf",
        "enable_key_rotation     = true",
        "enable_key_rotation     = false",
        "stack",
        ("STACK_KMS",),
    ),
    Mutation(
        "suppression-inline",
        "modules/network/main.tf",
        HTTPS,
        "#trivy:ignore:AWS-0104\n" + HTTPS,
        "static",
        ("SUPPRESSION",),
    ),
    Mutation(
        "override-file",
        "modules/network/zz_override.tf",
        "",
        'resource "aws_security_group" "host" {}\n',
        "static",
        ("UNEXPECTED_FILE",),
    ),
    Mutation(
        "gate-inline-suppression",
        "modules/network/main.tf",
        HTTPS,
        "#trivy:ignore:AWS-0104\n" + HTTPS,
        "scanner",
        ("STALE_EXCEPTION",),
    ),
    Mutation(
        "gate-half-internet",
        "modules/network/main.tf",
        HTTPS,
        HTTPS.replace("0.0.0.0/0", "0.0.0.0/1"),
        "scanner",
        ("STALE_EXCEPTION",),
    ),
    Mutation(
        "gate-https-widened",
        "modules/network/main.tf",
        HTTPS,
        HTTPS.replace("to_port           = 443", "to_port           = 65535"),
        "scanner",
        ("CHANGED_EXCEPTION",),
    ),
    Mutation(
        "gate-second-open-rule",
        "modules/network/main.tf",
        HTTPS,
        HTTPS + ALL_EGRESS,
        "scanner",
        ("UNAUTHORIZED_FINDING",),
    ),
    Mutation(
        "gate-kms-changed",
        "modules/storage/main.tf",
        'sse_algorithm = "AES256"',
        'sse_algorithm = "aws:kms"',
        "scanner",
        ("CHANGED_EXCEPTION",),
    ),
    Mutation(
        "gate-rds-unencrypted",
        "modules/database/main.tf",
        "storage_encrypted     = true",
        "storage_encrypted     = false",
        "scanner",
        ("UNAUTHORIZED_FINDING",),
    ),
    Mutation(
        "gate-ebs-unencrypted",
        "modules/host/main.tf",
        "  encrypted         = true",
        "  encrypted         = false",
        "scanner",
        ("UNAUTHORIZED_FINDING",),
    ),
    Mutation(
        "gate-environment-not-covered",
        "scanner-exceptions.json",
        '"environment": "staging",\n      "rule": "AWS-0104"',
        '"environment": "production",\n      "rule": "AWS-0104"',
        "scanner",
        ("INVALID_EXCEPTION", "UNAUTHORIZED_FINDING"),
        "staging",
    ),
    Mutation(
        "gate-rule-wide-exception",
        "scanner-exceptions.json",
        '"resource": "module.stack.module.network.aws_vpc_security_group_egress_rule.https"',
        '"resource": "*"',
        "scanner",
        ("INVALID_EXCEPTION", "UNAUTHORIZED_FINDING"),
    ),
    # Regressions of the second review (RV-01 to RV-04): the inventory must cover every
    # module and type, and every statement of every policy.
    Mutation(
        "admin-module-count",
        "modules/stack/main.tf",
        STACK_HOST,
        shadow("count = 1"),
        "effective",
        ("UNAPPROVED_RESOURCE",),
        "production",
        (("modules/shadow/main.tf", SHADOW_ADMINISTRATOR),),
    ),
    Mutation(
        "admin-module-for-each",
        "modules/stack/main.tf",
        STACK_HOST,
        shadow('for_each = toset(["a"])'),
        "effective",
        ("UNAPPROVED_RESOURCE",),
        "staging",
        (("modules/shadow/main.tf", SHADOW_ADMINISTRATOR),),
    ),
    Mutation(
        "open-role-module-count",
        "modules/stack/main.tf",
        STACK_HOST,
        shadow("count = 1"),
        "effective",
        ("UNAPPROVED_RESOURCE",),
        "production",
        (("modules/shadow/main.tf", SHADOW_ROLE),),
    ),
    Mutation(
        "admin-module-nested",
        "modules/stack/main.tf",
        STACK_HOST,
        shadow("count = 1"),
        "effective",
        ("UNAPPROVED_RESOURCE",),
        "production",
        (
            ("modules/shadow/main.tf", SHADOW_NESTED),
            ("modules/shadow/inner/main.tf", SHADOW_ADMINISTRATOR),
        ),
    ),
    Mutation(
        "admin-module-dormant",
        "modules/stack/main.tf",
        STACK_HOST,
        shadow("count = 0"),
        "effective",
        ("UNAPPROVED_BLOCK",),
        "staging",
        (("modules/shadow/main.tf", SHADOW_ADMINISTRATOR),),
    ),
    Mutation(
        "second-vm-spot",
        "modules/host/main.tf",
        'resource "aws_eip" "this" {',
        SECOND_VM + 'resource "aws_eip" "this" {',
        "effective",
        ("UNAPPROVED_RESOURCE",),
        "production",
    ),
    Mutation(
        "instance-connect-endpoint",
        "modules/network/main.tf",
        HTTPS,
        HTTPS + CONNECT_ENDPOINT,
        "effective",
        ("UNAPPROVED_RESOURCE",),
        "staging",
    ),
    Mutation(
        "third-bucket",
        "modules/storage/main.tf",
        '    recovery  = "${var.name}-recovery"\n',
        '    recovery  = "${var.name}-recovery"\n    extra     = "${var.name}-extra"\n',
        "effective",
        ("UNAPPROVED_RESOURCE",),
        "production",
    ),
    Mutation(
        "internet-route-missing",
        "modules/network/main.tf",
        'resource "aws_route" "internet" {\n',
        'resource "aws_route" "internet" {\n  count                  = 0\n',
        "effective",
        ("MISSING_RESOURCE",),
        "production",
    ),
    Mutation(
        "data-source-added",
        "modules/network/main.tf",
        HTTPS,
        'data "aws_caller_identity" "extra" {}\n\n' + HTTPS,
        "effective",
        ("UNAPPROVED_DATA",),
        "production",
    ),
    Mutation(
        "account-guard-removed",
        "envs/staging/main.tf",
        "  allowed_account_ids = [var.account_id]\n",
        "",
        "effective",
        ("UNAPPROVED_PROVIDER",),
        "staging",
    ),
    Mutation(
        "https-ipv6",
        "modules/network/main.tf",
        HTTPS,
        HTTPS.replace('cidr_ipv4         = "0.0.0.0/0"', 'cidr_ipv6         = "::/0"'),
        "effective",
        ("RULE_MISMATCH",),
        "production",
    ),
    Mutation(
        "private-route-inline",
        "modules/network/main.tf",
        PRIVATE_TABLE,
        PRIVATE_TABLE + INTERNET_ROUTE,
        "effective",
        ("ATTRIBUTE_MISMATCH",),
        "production",
    ),
    Mutation(
        "private-route-dynamic",
        "modules/network/main.tf",
        PRIVATE_TABLE,
        PRIVATE_TABLE + DYNAMIC_ROUTE,
        "effective",
        ("UNDECLARED_VALUE",),
        "staging",
    ),
    Mutation(
        "rds-host-group",
        "modules/stack/main.tf",
        "module.network.database_security_group_id",
        "module.network.host_security_group_id",
        "effective",
        ("ATTRIBUTE_MISMATCH",),
        "production",
    ),
    Mutation(
        "encryption-same-bucket",
        "modules/storage/main.tf",
        'resource "aws_s3_bucket_server_side_encryption_configuration" "private" {\n  for_each = local.bucket_ids\n  bucket   = each.value',
        'resource "aws_s3_bucket_server_side_encryption_configuration" "private" {\n  for_each = local.bucket_ids\n  bucket   = local.bucket_ids["documents"]',
        "effective",
        ("ATTRIBUTE_MISMATCH",),
        "production",
    ),
    Mutation(
        "bucket-public-aws",
        "modules/storage/main.tf",
        "Statement = concat([{",
        'Statement = concat([{\n      Effect    = "Allow"\n      Principal = { AWS = "*" }\n      Action    = "s3:GetObject"\n      Resource  = ["${local.bucket_arns[each.key]}/*"]\n    }, {',
        "storage",
        ("STORAGE_PUBLIC_POLICY",),
        "production",
    ),
    Mutation(
        "bucket-public-aws-effective",
        "modules/storage/main.tf",
        "Statement = concat([{",
        'Statement = concat([{\n      Effect    = "Allow"\n      Principal = { AWS = "*" }\n      Action    = "s3:GetObject"\n      Resource  = ["${local.bucket_arns[each.key]}/*"]\n    }, {',
        "effective",
        ("ATTRIBUTE_MISMATCH",),
        "staging",
    ),
    Mutation(
        "backup-trust-open-storage-production",
        "modules/storage/iam.tf",
        EXECUTOR + "    }]",
        EXECUTOR + OPEN_STATEMENT,
        "storage",
        ("STORAGE_BACKUP_IDENTITY",),
        "production",
    ),
    Mutation(
        "backup-trust-open-storage-staging",
        "modules/storage/iam.tf",
        EXECUTOR + "    }]",
        EXECUTOR + OPEN_STATEMENT,
        "storage",
        ("STORAGE_BACKUP_IDENTITY",),
        "staging",
    ),
    Mutation(
        "backup-trust-open-effective-production",
        "modules/storage/iam.tf",
        EXECUTOR + "    }]",
        EXECUTOR + OPEN_STATEMENT,
        "effective",
        ("IDENTITY_MISMATCH",),
        "production",
    ),
    Mutation(
        "backup-trust-open-effective-staging",
        "modules/storage/iam.tf",
        EXECUTOR + "    }]",
        EXECUTOR + OPEN_STATEMENT,
        "effective",
        ("IDENTITY_MISMATCH",),
        "staging",
    ),
    Mutation(
        "backup-trust-any-principal",
        "modules/storage/iam.tf",
        '      Condition = { ArnEquals = { "aws:PrincipalArn" = "arn:aws:iam::${var.account_id}:'
        + EXECUTOR,
        "",
        "storage",
        ("STORAGE_BACKUP_IDENTITY",),
        "production",
    ),
    Mutation(
        "backup-trust-other-action",
        "modules/storage/iam.tf",
        'Action    = "sts:AssumeRole"',
        'Action    = ["sts:AssumeRole", "sts:TagSession"]',
        "storage",
        ("STORAGE_BACKUP_IDENTITY",),
        "staging",
    ),
    Mutation(
        "backup-policy-extra",
        "modules/storage/iam.tf",
        'Resource = ["${local.bucket_arns.recovery}/*"]\n      }\n',
        'Resource = ["${local.bucket_arns.recovery}/*"]\n' + ANY_ACTION,
        "storage",
        ("STORAGE_BACKUP_IAM",),
        "production",
    ),
    Mutation(
        "host-trust-open",
        "modules/host/iam.tf",
        '      Principal = { Service = "ec2.amazonaws.com" }\n    }]',
        '      Principal = { Service = "ec2.amazonaws.com" }\n' + OPEN_STATEMENT,
        "host",
        ("HOST_IDENTITY",),
        "production",
    ),
    Mutation(
        "snapshots-trust-open",
        "modules/host/iam.tf",
        '      Principal = { Service = "dlm.amazonaws.com" }\n    }]',
        '      Principal = { Service = "dlm.amazonaws.com" }\n' + OPEN_STATEMENT,
        "host",
        ("HOST_SNAPSHOT_IAM",),
        "staging",
    ),
    Mutation(
        "host-policy-extra",
        "modules/host/iam.tf",
        'Condition = { StringEquals = { "cloudwatch:namespace" = "Clarus/${var.environment}" } }\n'
        + "      }\n",
        'Condition = { StringEquals = { "cloudwatch:namespace" = "Clarus/${var.environment}" } }\n'
        + ANY_ACTION,
        "host",
        ("HOST_IAM_SCOPE",),
        "production",
    ),
    Mutation(
        "host-metrics-anywhere",
        "modules/host/iam.tf",
        "        "
        + 'Condition = { StringEquals = { "cloudwatch:namespace" = "Clarus/${var.environment}" } }\n',
        "",
        "host",
        (
            "HOST_IAM_METRICS",
            "HOST_IAM_SCOPE",
        ),
        "staging",
    ),
    Mutation(
        "snapshot-policy-extra",
        "modules/host/iam.tf",
        'Condition = { StringEquals = { "ec2:ResourceTag/ClarusSnapshot" = var.name } }\n'
        + "      }\n",
        'Condition = { StringEquals = { "ec2:ResourceTag/ClarusSnapshot" = var.name } }\n'
        + ANY_ACTION,
        "host",
        ("HOST_SNAPSHOT_IAM",),
        "production",
    ),
    Mutation(
        "kms-policy-extra",
        "modules/stack/observability.tf",
        'Condition = { StringEquals = { "aws:SourceAccount" = var.account_id } }\n'
        + "      }\n",
        'Condition = { StringEquals = { "aws:SourceAccount" = var.account_id } }\n'
        + ANY_ACTION.replace("Resource", 'Principal = { AWS = "*" }\n        Resource'),
        "stack",
        ("STACK_KMS",),
        "production",
    ),
    Mutation(
        "role-session-duration",
        "modules/host/iam.tf",
        'resource "aws_iam_role" "host" {\n',
        'resource "aws_iam_role" "host" {\n  max_session_duration = 43200\n',
        "effective",
        ("IDENTITY_MISMATCH",),
        "production",
    ),
    Mutation(
        "provisioner",
        "modules/host/main.tf",
        'resource "aws_eip" "this" {',
        'resource "terraform_data" "extra" {\n  provisioner "local-exec" {\n    command = "true"\n  }\n}\n\n'
        + 'resource "aws_eip" "this" {',
        "static",
        ("PROVISIONER",),
        "production",
    ),
    Mutation(
        "dynamic-block",
        "modules/network/main.tf",
        PRIVATE_TABLE,
        PRIVATE_TABLE + DYNAMIC_ROUTE,
        "static",
        ("UNVERIFIABLE_BLOCK",),
        "production",
    ),
    Mutation(
        "ignored-changes",
        "modules/network/main.tf",
        PRIVATE_TABLE,
        PRIVATE_TABLE + "  lifecycle {\n    ignore_changes = [route]\n  }\n",
        "static",
        ("UNVERIFIABLE_BLOCK",),
        "production",
    ),
    Mutation(
        "bootstrap-extra-command",
        "modules/host/main.tf",
        '      ["systemctl", "daemon-reload"],\n',
        '      ["systemctl", "daemon-reload"],\n      ["systemctl", "enable", "ssh"],\n',
        "host",
        ("HOST_BOOTSTRAP",),
    ),
    Mutation(
        "bootstrap-ssh-key",
        "modules/host/main.tf",
        "    package_update = true\n",
        '    package_update = true\n    ssh_authorized_keys = ["ssh-ed25519 fixture"]\n',
        "host",
        ("HOST_BOOTSTRAP",),
        "staging",
    ),
    Mutation(
        "boot-format",
        "modules/host/mount-data.sh.tftpl",
        "set -eu",
        "set -eu\nmkfs.ext4 /dev/example",
        "static",
        ("HOST_BOOT_CONTENT",),
    ),
    Mutation(
        "boot-unit-order",
        "modules/host/clarus-data.service",
        "Before=docker.service",
        "",
        "static",
        ("HOST_BOOT_CONTENT",),
    ),
    Mutation(
        "boot-identity-check",
        "modules/host/data_volume.py",
        'disk["serial"] == self.serial',
        "True",
        "static",
        ("HOST_BOOT_CONTENT",),
    ),
    Mutation(
        "boot-init-authorization",
        "modules/host/init_data.py",
        'args == [f"INIT {environment} {volume_id}"]',
        "True",
        "static",
        ("HOST_BOOT_CONTENT",),
    ),
    Mutation(
        "boot-zero-check",
        "modules/host/init_data.py",
        '"cmp",',
        '"true",',
        "static",
        ("HOST_BOOT_CONTENT",),
    ),
    Mutation(
        "boot-docker-mount-recheck",
        "modules/host/main.tf",
        "ExecStartPre=/usr/local/sbin/clarus-mount-data\\n",
        "",
        "host",
        ("HOST_BOOTSTRAP",),
    ),
    Mutation(
        "boot-docker-dependency",
        "modules/host/main.tf",
        "Requires=clarus-data.service\\n",
        "",
        "host",
        ("HOST_BOOTSTRAP",),
    ),
    Mutation(
        "lifecycle-comment-bypass",
        "modules/network/main.tf",
        PRIVATE_TABLE,
        PRIVATE_TABLE
        + "  lifecycle {\n    ignore_changes /* comment */ = [route]\n  }\n",
        "static",
        ("UNVERIFIABLE_BLOCK",),
    ),
    Mutation(
        "dynamic-comment-conditional",
        "modules/network/main.tf",
        PRIVATE_TABLE,
        PRIVATE_TABLE
        + """  dynamic "route" /* comment */ {
    for_each = terraform.workspace == "default" ? [] : [1]
    content {
      cidr_block = "0.0.0.0/0"
      gateway_id = aws_internet_gateway.this.id
    }
  }
""",
        "static",
        ("UNVERIFIABLE_BLOCK",),
    ),
    Mutation(
        "removed-comment",
        "envs/production/main.tf",
        'module "stack" {',
        """removed /* comment */ {
  from = module.stack.module.storage.aws_s3_bucket.antigo
}

module "stack" {""",
        "static",
        ("UNVERIFIABLE_BLOCK",),
    ),
    Mutation(
        "moved-comment",
        "envs/production/main.tf",
        'module "stack" {',
        """moved /* comment */ {
  from = module.antigo
  to   = module.stack
}

module "stack" {""",
        "static",
        ("UNVERIFIABLE_BLOCK",),
    ),
    Mutation(
        "import-comment",
        "envs/production/main.tf",
        'module "stack" {',
        """import /* comment */ {
  to = module.stack.module.storage.aws_s3_bucket.production["documents"]
  id = "fixture-bucket"
}

module "stack" {""",
        "static",
        ("UNVERIFIABLE_BLOCK",),
    ),
    Mutation(
        "provisioner-comment",
        "modules/host/main.tf",
        'resource "aws_eip" "this" {',
        """resource "aws_eip" "this" {
  provisioner "local-exec" /* comment */ {
    command = "true"
  }
""",
        "static",
        ("PROVISIONER",),
    ),
)


def execute(command, logfile):
    result = subprocess.run(
        command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    logfile.write_text(result.stdout, encoding="utf-8")
    return result


def require_success(result, phase):
    if result.returncode:
        raise RuntimeError(
            f"{phase} failed with exit {result.returncode}; inspect its log"
        )


def copy_infra(target):
    shutil.copytree(
        ROOT / "infra",
        target,
        ignore=shutil.ignore_patterns(
            ".terraform", "*.tfstate*", "*.tfplan", "*.tfvars*", "*.tfbackend"
        ),
    )


def tofu(root, *args):
    return ["tofu", f"-chdir={root}", *args]


def initialize(root, logs, name):
    lock = root / ".terraform.lock.hcl"
    before = lock.read_bytes()
    require_success(
        execute(
            tofu(
                root,
                "init",
                "-backend=false",
                "-lockfile=readonly",
                "-input=false",
                "-no-color",
            ),
            logs / f"{name}-init.log",
        ),
        name + " init",
    )
    if before != lock.read_bytes():
        raise RuntimeError(f"{name}: provider lock changed")


def validate(root, logs, name):
    require_success(
        execute(tofu(root, "validate", "-no-color"), logs / f"{name}-validate.log"),
        name + " validate",
    )


def assertion_failures(output):
    errors = []
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        diagnostic = event.get("diagnostic", {})
        if diagnostic.get("severity") == "error":
            errors.append((diagnostic.get("summary", ""), diagnostic.get("detail", "")))
    return errors


def apply_mutation(infra, mutation):
    for name, content in mutation.files:
        (infra / name).parent.mkdir(parents=True, exist_ok=True)
        (infra / name).write_text(content)
    path = infra / mutation.path
    if not mutation.before:
        path.write_text(mutation.after)
        return
    original = path.read_text()
    if mutation.before not in original:
        raise RuntimeError(f"{mutation.name}: source anchor missing")
    # The recovery-access mutation targets the application statement, which is
    # the first matching resource in storage/iam.tf.
    path.write_text(original.replace(mutation.before, mutation.after, 1))
    if mutation.name == "bucket-public":
        text = path.read_text()
        anchor = "Statement = concat([{"
        public_grant = """Statement = concat(each.key == "documents" ? [{
      Sid       = "PublicRead"
      Effect    = "Allow"
      Principal = "*"
      Action    = "s3:GetObject"
      Resource  = ["${local.bucket_arns.documents}/*"]
    }] : [], [{"""
        if text.count(anchor) != 1:
            raise RuntimeError("bucket-public: policy anchor not unique")
        path.write_text(text.replace(anchor, public_grant))


COMMANDS = {
    "static": "iac-policy.py",
    "effective": "iac-effective.py",
    "imds": "iac-imds.py",
    "scanner": "iac-scan.py",
}


def command(kind, infra, work, mutation):
    line = [sys.executable, str(ROOT / "tools/ci" / COMMANDS[kind])]
    if kind == "effective":
        line.append(str(work / "plans"))
    if kind == "scanner":
        line += [str(work / "reports"), "--plans", str(work / "plans")]
    if kind in {"effective", "scanner"}:
        line += ["--environment", mutation.environment]
    return [*line, "--infra", str(infra)]


def check_mutation(mutation, logs):
    """Require the exact expected reasons.

    An invalid mutation cannot pass: the plan or test validates the configuration
    and reports PLAN_ERROR or a diagnostic that is not a failed assertion.
    """
    with tempfile.TemporaryDirectory(prefix=f"clarus-iac-{mutation.name}-") as tmp:
        infra = Path(tmp) / "infra"
        copy_infra(infra)
        apply_mutation(infra, mutation)
        root = infra / "envs" / mutation.environment
        if mutation.test in COMMANDS:
            log = logs / f"{mutation.name}.log"
            if mutation.test in {"effective", "scanner"}:
                initialize(root, logs, mutation.name)
            if mutation.test == "scanner":
                # The plan comes from the mutated tree. Its own verdict is proved
                # by the "effective" mutations.
                execute(
                    command("effective", infra, Path(tmp), mutation),
                    logs / f"{mutation.name}-plan.log",
                )
            result = execute(command(mutation.test, infra, Path(tmp), mutation), log)
            found = set(re.findall(r"^([A-Z][A-Z_]+): ", result.stdout, re.M))
            if result.returncode != 1 or found != set(mutation.reasons):
                raise RuntimeError(
                    f"{mutation.name}: expected {sorted(mutation.reasons)}, "
                    f"received exit {result.returncode} {sorted(found)}"
                )
        else:
            initialize(root, logs, mutation.name)
            result = execute(
                tofu(
                    root, "test", "-json", f"-filter=tests/{mutation.test}.tftest.hcl"
                ),
                logs / f"{mutation.name}.log",
            )
            wanted = set(mutation.reasons)
            errors = assertion_failures(result.stdout)
            found = {detail.split(":", 1)[0].strip() for _, detail in errors}
            if (
                result.returncode != 1
                or not errors
                or any(
                    summary.lower() != "test assertion failed" for summary, _ in errors
                )
                or found != wanted
            ):
                raise RuntimeError(
                    f"{mutation.name}: expected {sorted(wanted)}, received {errors}"
                )
        print(f"DETECTED {mutation.name}: {', '.join(mutation.reasons)}", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("logs", type=Path)
    args = parser.parse_args()
    logs = args.logs.resolve()
    logs.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="clarus-iac-control-") as tmp:
        infra = Path(tmp) / "infra"
        copy_infra(infra)
        root = infra / "envs/production"
        require_success(
            execute(
                [
                    sys.executable,
                    str(ROOT / "tools/ci/iac-policy.py"),
                    "--infra",
                    str(infra),
                ],
                logs / "control-static.log",
            ),
            "control static",
        )
        initialize(root, logs, "control")
        validate(root, logs, "control")
        require_success(
            execute(tofu(root, "test", "-no-color"), logs / "control-test.log"),
            "control test",
        )
    print("PASS unmodified control", flush=True)
    failures = []
    with ThreadPoolExecutor(max_workers=WORKERS) as workers:
        jobs = {
            mutation.name: workers.submit(check_mutation, mutation, logs)
            for mutation in MUTATIONS
        }
        for name, future in jobs.items():
            try:
                future.result()
            except Exception as error:
                failures.append(name)
                print(f"FAIL {name}: {error}", flush=True)
    if failures:
        raise SystemExit(f"Mutation gate failed: {', '.join(failures)}")
    print(f"PASS all {len(MUTATIONS)} mutations", flush=True)


if __name__ == "__main__":
    main()

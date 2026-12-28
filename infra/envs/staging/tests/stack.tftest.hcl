mock_provider "aws" {
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::000000000000:role/fixture-role" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:sa-east-1:000000000000:clarus-staging-alarms" }
  }
  mock_resource "aws_kms_key" {
    defaults = { arn = "arn:aws:kms:sa-east-1:000000000000:key/00000000-0000-0000-0000-000000000000" }
  }
  mock_data "aws_ami" {
    defaults = {
      architecture = "x86_64"
      id           = "ami-00000000000000000"
    }
  }
  mock_resource "aws_eip" {
    defaults = { public_ip = "192.0.2.10" }
  }
  mock_resource "aws_db_instance" {
    defaults = { address = "database.example.invalid" }
  }
}

variables {
  account_id                 = "000000000000"
  region                     = "sa-east-1"
  availability_zones         = ["sa-east-1a", "sa-east-1b"]
  bucket_suffix              = "fixture"
  domain                     = "staging.clarus.example.invalid"
  zone_id                    = "Z000000000000000"
  ami_id                     = "ami-00000000000000000"
  docker_package_version     = "99.0.0-fixture"
  compose_package_version    = "99.0.0-fixture"
  instance_type              = "t3a.medium"
  root_volume_gib            = 30
  data_volume_gib            = 30
  engine_version             = "18.7"
  db_instance_class          = "db.t4g.small"
  db_allocated_storage       = 20
  db_max_allocated_storage   = 100
  recovery_retention_days    = 30
  database_connections_alarm = 80
  database_backup_days       = 1
}

run "environment_policy" {
  command = plan

  assert {
    condition     = output.environment == "staging" && output.vpc_cidr == "10.41.0.0/16" && output.domain == "staging.clarus.example.invalid" && output.runtime_parameter_prefix == "/clarus/staging/runtime" && output.runtime.CLARUS_S3_BUCKET == "clarus-staging-fixture-documents" && output.recovery_bucket == "clarus-staging-fixture-recovery" && output.acme_directory == "https://acme-staging-v02.api.letsencrypt.org/directory"
    error_message = "STACK_ENVIRONMENT: root must retain its network, names, subdomain, SSM and ACME settings."
  }
  assert {
    condition     = output.runtime.DB_NAME == "clarus_local" && output.runtime.DB_USER == "clarus_app" && output.runtime.DB_PORT == "5432" && output.runtime.PGSSLMODE == "verify-full" && output.postgresql.admin == "clarus_admin" && output.postgresql.owner == "clarus_owner" && output.postgresql.pgvector == "0.8.6"
    error_message = "STACK_POSTGRES: established runtime names and TLS reference required."
  }
  assert {
    condition     = output.runtime.CLARUS_DOCUMENT_STORAGE == "s3" && output.runtime.CLARUS_S3_CREDENTIALS == "identity" && output.runtime.CLARUS_S3_ENDPOINT == "https://s3.sa-east-1.amazonaws.com" && output.runtime.CLARUS_S3_ADDRESSING_STYLE == "path" && output.runtime.CLARUS_S3_REGION == "sa-east-1"
    error_message = "STACK_S3: private regional HTTPS identity configuration required."
  }
}

run "observability_policy" {
  command = plan
  module {
    source = "../../modules/stack"
  }
  variables {
    environment = "staging"
  }
  assert {
    condition     = aws_route53_record.host.type == "A" && toset(aws_route53_record.host.records) == toset(["192.0.2.10"]) && aws_route53_record.host.zone_id == var.zone_id
    error_message = "STACK_DNS: DNS must target the declared Elastic IP."
  }
  assert {
    condition     = length(aws_cloudwatch_log_group.host) == 4 && alltrue([for group in aws_cloudwatch_log_group.host : group.retention_in_days == 30 && startswith(group.name, "/clarus/staging/")]) && toset(keys(aws_cloudwatch_metric_alarm.reference)) == toset(["host-status", "host-credits", "db-storage", "db-cpu", "db-connections"]) && alltrue([for alarm in aws_cloudwatch_metric_alarm.reference : toset(alarm.alarm_actions) == toset([aws_sns_topic.alarms.arn])])
    error_message = "STACK_OBSERVABILITY: log retention, five alarms and notification topic required."
  }
  assert {
    condition = try(aws_kms_key.alarms.enable_key_rotation && aws_kms_key.alarms.deletion_window_in_days == 30 && aws_sns_topic.alarms.kms_master_key_id == aws_kms_key.alarms.arn && jsondecode(aws_kms_key.alarms.policy).Version == "2012-10-17" && length(jsondecode(aws_kms_key.alarms.policy).Statement) == 2 && toset([
      for statement in jsondecode(aws_kms_key.alarms.policy).Statement : jsonencode(merge(statement, { Action = sort(flatten([statement.Action])), Resource = sort(flatten([statement.Resource])) }))
      ]) == toset([
      for statement in [
        {
          Sid       = "AccountKeyAdministration"
          Effect    = "Allow"
          Principal = { AWS = "arn:aws:iam::000000000000:root" }
          Action    = "kms:*"
          Resource  = "*"
        },
        {
          Sid       = "CloudWatchNotifications"
          Effect    = "Allow"
          Principal = { Service = "cloudwatch.amazonaws.com" }
          Action    = ["kms:Decrypt", "kms:GenerateDataKey*"]
          Resource  = "*"
          Condition = { StringEquals = { "aws:SourceAccount" = "000000000000" } }
        }
      ] : jsonencode(merge(statement, { Action = sort(flatten([statement.Action])), Resource = sort(flatten([statement.Resource])) }))
    ]), false)
    error_message = "STACK_KMS: rotated alarm key with the exact account and CloudWatch policy required."
  }
}

run "invalid_domain" {
  command = plan
  variables {
    domain = "clarus.example.invalid"
  }
  expect_failures = [var.domain]
}

run "invalid_account" {
  command = plan
  variables {
    account_id = "invalid"
  }
  expect_failures = [var.account_id]
}

run "invalid_backup_retention" {
  command = plan
  variables {
    database_backup_days = 0
  }
  expect_failures = [var.database_backup_days]
}

run "overlapping_snapshot_window" {
  command = plan
  variables {
    snapshot_hour_utc = 4
  }
  expect_failures = [var.snapshot_hour_utc]
}

run "incoherent_recovery_retention" {
  command = plan
  variables {
    recovery_retention_days = 7
    database_backup_days    = 7
  }
  expect_failures = [var.database_backup_days]
}

run "invalid_staging_snapshot_retention" {
  command = plan
  variables {
    staging_snapshot_retention_days = 0
  }
  expect_failures = [var.staging_snapshot_retention_days]
}

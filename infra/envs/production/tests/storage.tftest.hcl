mock_provider "aws" {}

run "storage_policy" {
  command = plan
  module {
    source = "../../modules/storage"
  }
  variables {
    name                    = "clarus-production-fixture"
    environment             = "production"
    account_id              = "000000000000"
    recovery_retention_days = 30
  }

  assert {
    condition     = length(aws_s3_bucket.production) == 2 && length(aws_s3_bucket.staging) == 0 && alltrue([for bucket in aws_s3_bucket.production : !bucket.force_destroy])
    error_message = "STORAGE_PROTECTION: bucket destruction policy must match environment."
  }
  assert {
    condition     = length(aws_s3_bucket_public_access_block.private) == 2 && alltrue([for block in aws_s3_bucket_public_access_block.private : block.block_public_acls && block.block_public_policy && block.ignore_public_acls && block.restrict_public_buckets])
    error_message = "STORAGE_PUBLIC: block all public access on both buckets."
  }
  assert {
    condition     = alltrue([for policy in aws_s3_bucket_policy.tls : alltrue([for statement in jsondecode(policy.policy).Statement : statement.Effect == "Deny"])])
    error_message = "STORAGE_PUBLIC_POLICY: bucket policies may only deny, whatever the principal."
  }
  assert {
    condition     = length(aws_s3_bucket_ownership_controls.private) == 2 && length(aws_s3_bucket_server_side_encryption_configuration.private) == 2 && alltrue([for control in aws_s3_bucket_ownership_controls.private : control.rule[0].object_ownership == "BucketOwnerEnforced"]) && alltrue([for config in aws_s3_bucket_server_side_encryption_configuration.private : one(config.rule).apply_server_side_encryption_by_default[0].sse_algorithm == "AES256"])
    error_message = "STORAGE_ENCRYPTION: disable ACLs and require SSE-S3."
  }
  assert {
    condition     = aws_s3_bucket_versioning.documents.versioning_configuration[0].status == "Disabled"
    error_message = "STORAGE_VERSIONING: operational bucket must be unversioned."
  }
  assert {
    condition     = length(aws_s3_bucket_lifecycle_configuration.documents.rule) == 1 && alltrue([for rule in aws_s3_bucket_lifecycle_configuration.documents.rule : length(rule.expiration) == 0 && length(rule.noncurrent_version_expiration) == 0 && length(rule.transition) == 0 && length(rule.noncurrent_version_transition) == 0 && one(rule.abort_incomplete_multipart_upload).days_after_initiation == 7])
    error_message = "STORAGE_EXPIRATION: no document expiration or transitions."
  }
  assert {
    condition     = output.documents_name != output.recovery_name && aws_s3_bucket_versioning.recovery.versioning_configuration[0].status == "Disabled" && length(aws_s3_bucket_lifecycle_configuration.recovery.rule) == 1 && aws_s3_bucket_lifecycle_configuration.recovery.rule[0].status == "Enabled" && aws_s3_bucket_lifecycle_configuration.recovery.rule[0].expiration[0].days == 30
    error_message = "STORAGE_RECOVERY: independent unversioned bucket with active 30-day retention."
  }
  assert {
    condition     = length(aws_s3_bucket_policy.tls) == 2 && alltrue([for key, policy in aws_s3_bucket_policy.tls : anytrue([for statement in jsondecode(policy.policy).Statement : try(statement.Effect == "Deny" && statement.Principal == "*" && statement.Action == "s3:*" && statement.Condition.Bool["aws:SecureTransport"] == "false" && toset(statement.Resource) == toset([local.bucket_arns[key], "${local.bucket_arns[key]}/*"]), false)])])
    error_message = "STORAGE_TLS: deny insecure transport for buckets and objects."
  }
  assert {
    condition     = anytrue([for statement in jsondecode(aws_s3_bucket_policy.tls["recovery"].policy).Statement : try(statement.Effect == "Deny" && statement.Condition.ArnEquals["aws:PrincipalArn"] == local.application_role_arn && statement.Action == "s3:*" && toset(statement.Resource) == toset([output.recovery_arn, "${output.recovery_arn}/*"]), false)])
    error_message = "STORAGE_BACKUP_ISOLATION: deny application access to recovery."
  }
  assert {
    condition     = length(output.document_access) == 2 && toset(output.document_access[0].Action) == toset(["s3:ListBucket"]) && toset(output.document_access[0].Resource) == toset([output.documents_arn]) && toset(output.document_access[1].Action) == toset(["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]) && toset(output.document_access[1].Resource) == toset(["${output.documents_arn}/d/s3/*"])
    error_message = "STORAGE_DOCUMENT_IAM: application S3 access must match product operations."
  }
  assert {
    condition = aws_iam_role.backup.name == "clarus-production-backup" && aws_iam_role_policy.backup.role == aws_iam_role.backup.name && jsonencode(jsondecode(aws_iam_role.backup.assume_role_policy)) == jsonencode({
      Version = "2012-10-17"
      Statement = [{
        Effect    = "Allow"
        Action    = "sts:AssumeRole"
        Principal = { AWS = "arn:aws:iam::000000000000:root" }
        Condition = { ArnEquals = { "aws:PrincipalArn" = "arn:aws:iam::000000000000:role/clarus-production-backup-executor" } }
      }]
    })
    error_message = "STORAGE_BACKUP_IDENTITY: only the independent copy execution role may assume backup identity."
  }
  assert {
    condition = try(jsondecode(aws_iam_role_policy.backup.policy).Version == "2012-10-17" && length(jsondecode(aws_iam_role_policy.backup.policy).Statement) == 3 && toset([
      for statement in jsondecode(aws_iam_role_policy.backup.policy).Statement : jsonencode(merge(statement, { Action = sort(flatten([statement.Action])), Resource = sort(flatten([statement.Resource])) }))
      ]) == toset([
      for statement in [
        { Sid = "ListDocuments", Effect = "Allow", Action = ["s3:ListBucket"], Resource = [output.documents_arn] },
        { Sid = "ReadDocuments", Effect = "Allow", Action = ["s3:GetObject"], Resource = ["${output.documents_arn}/d/s3/*"] },
        { Sid = "WriteRecovery", Effect = "Allow", Action = ["s3:PutObject"], Resource = ["${output.recovery_arn}/*"] }
      ] : jsonencode(statement)
    ]), false)
    error_message = "STORAGE_BACKUP_IAM: backup can list/read documents and write recovery only."
  }
}

run "invalid_retention" {
  command = plan
  module {
    source = "../../modules/storage"
  }
  variables {
    name                    = "clarus-production-fixture"
    environment             = "production"
    account_id              = "000000000000"
    recovery_retention_days = 0
  }
  expect_failures = [var.recovery_retention_days]
}

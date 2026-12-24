locals {
  buckets = {
    documents = "${var.name}-documents"
    recovery  = "${var.name}-recovery"
  }
  production           = var.environment == "production"
  identity_prefix      = "clarus-${var.environment}"
  application_role_arn = "arn:aws:iam::${var.account_id}:role/${local.identity_prefix}-host"
}

# Separate resource addresses allow literal lifecycle protection in production.
resource "aws_s3_bucket" "production" {
  for_each      = local.production ? local.buckets : {}
  bucket        = each.value
  force_destroy = false
  lifecycle {
    prevent_destroy = true
    precondition {
      condition     = startswith(var.name, "clarus-${var.environment}-")
      error_message = "Bucket name must match its environment."
    }
  }
}

resource "aws_s3_bucket" "staging" {
  for_each      = local.production ? {} : local.buckets
  bucket        = each.value
  force_destroy = true
  lifecycle {
    precondition {
      condition     = startswith(var.name, "clarus-${var.environment}-")
      error_message = "Bucket name must match its environment."
    }
  }
}

locals {
  bucket_ids  = local.production ? { for key, bucket in aws_s3_bucket.production : key => bucket.id } : { for key, bucket in aws_s3_bucket.staging : key => bucket.id }
  bucket_arns = { for key, name in local.buckets : key => "arn:aws:s3:::${name}" }
}

resource "aws_s3_bucket_public_access_block" "private" {
  for_each                = local.bucket_ids
  bucket                  = each.value
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "private" {
  for_each = local.bucket_ids
  bucket   = each.value
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "private" {
  for_each = local.bucket_ids
  bucket   = each.value
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "documents" {
  bucket = local.bucket_ids["documents"]
  versioning_configuration {
    status = "Disabled"
  }
}

resource "aws_s3_bucket_versioning" "recovery" {
  bucket = local.bucket_ids["recovery"]
  versioning_configuration {
    status = "Disabled"
  }
}

resource "aws_s3_bucket_policy" "tls" {
  for_each = local.bucket_ids
  bucket   = each.value
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [local.bucket_arns[each.key], "${local.bucket_arns[each.key]}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
      }], each.key == "recovery" ? [{
      Sid       = "DenyApplicationAccess"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [local.bucket_arns.recovery, "${local.bucket_arns.recovery}/*"]
      Condition = { ArnEquals = { "aws:PrincipalArn" = local.application_role_arn } }
    }] : [])
  })
  depends_on = [aws_s3_bucket_public_access_block.private]
}

resource "aws_s3_bucket_lifecycle_configuration" "documents" {
  bucket = local.bucket_ids["documents"]
  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "recovery" {
  bucket     = local.bucket_ids["recovery"]
  depends_on = [aws_s3_bucket_versioning.recovery]
  rule {
    id     = "expire-recovery-copies"
    status = "Enabled"
    filter {}
    expiration {
      days = var.recovery_retention_days
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

locals {
  document_access = [
    {
      Sid      = "DocumentBucket"
      Effect   = "Allow"
      Action   = ["s3:ListBucket"]
      Resource = [local.bucket_arns.documents]
    },
    {
      Sid      = "DocumentObjects"
      Effect   = "Allow"
      Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
      Resource = ["${local.bucket_arns.documents}/d/s3/*"]
    }
  ]
}

# The copy executor is an independently authorized future principal. The exact
# ARN condition permits declaring this role before that principal exists.
resource "aws_iam_role" "backup" {
  name = "${local.identity_prefix}-backup"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { AWS = "arn:aws:iam::${var.account_id}:root" }
      Condition = { ArnEquals = { "aws:PrincipalArn" = "arn:aws:iam::${var.account_id}:role/${local.identity_prefix}-backup-executor" } }
    }]
  })
}

resource "aws_iam_role_policy" "backup" {
  name = "document-recovery"
  role = aws_iam_role.backup.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ListDocuments"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = [local.bucket_arns.documents]
      },
      {
        Sid      = "ReadDocuments"
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = ["${local.bucket_arns.documents}/d/s3/*"]
      },
      {
        Sid      = "WriteRecovery"
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = ["${local.bucket_arns.recovery}/*"]
      }
    ]
  })
}

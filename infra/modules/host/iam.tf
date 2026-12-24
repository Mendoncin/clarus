resource "aws_iam_role" "host" {
  name = "${var.name}-host"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_iam_instance_profile" "this" {
  name = "${var.name}-host"
  role = aws_iam_role.host.name
}

resource "aws_iam_role_policy" "host" {
  name = "runtime-session-and-logs"
  role = aws_iam_role.host.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(var.document_access, [
      {
        Sid      = "SessionRegistration"
        Effect   = "Allow"
        Action   = ["ssm:UpdateInstanceInformation"]
        Resource = ["*"]
      },
      {
        Sid    = "SessionChannels"
        Effect = "Allow"
        Action = [
          "ssmmessages:CreateControlChannel",
          "ssmmessages:CreateDataChannel",
          "ssmmessages:OpenControlChannel",
          "ssmmessages:OpenDataChannel"
        ]
        Resource = ["*"]
      },
      {
        Sid      = "RuntimeParameters"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
        Resource = ["arn:aws:ssm:${var.region}:${var.account_id}:parameter${local.ssm_prefix}/runtime/*"]
      },
      {
        Sid      = "LogStreams"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = ["arn:aws:logs:${var.region}:${var.account_id}:log-group:${local.log_prefix}/*:log-stream:*"]
      },
      {
        Sid      = "DescribeStreams"
        Effect   = "Allow"
        Action   = ["logs:DescribeLogStreams"]
        Resource = ["arn:aws:logs:${var.region}:${var.account_id}:log-group:${local.log_prefix}/*:*"]
      },
      {
        Sid       = "Metrics"
        Effect    = "Allow"
        Action    = ["cloudwatch:PutMetricData"]
        Resource  = ["*"]
        Condition = { StringEquals = { "cloudwatch:namespace" = "Clarus/${var.environment}" } }
      }
    ])
  })
}

resource "aws_iam_role" "snapshots" {
  name = "${var.name}-snapshots"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "dlm.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "snapshots" {
  name = "data-volume-snapshot"
  role = aws_iam_role.snapshots.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "Describe"
        Effect   = "Allow"
        Action   = ["ec2:DescribeVolumes", "ec2:DescribeSnapshots", "ec2:DescribeInstances", "ec2:DescribeTags", "ec2:DescribeAvailabilityZones"]
        Resource = ["*"]
      },
      {
        Sid      = "SnapshotDataVolume"
        Effect   = "Allow"
        Action   = ["ec2:CreateSnapshot"]
        Resource = ["arn:aws:ec2:${var.region}:${var.account_id}:volume/${local.data_volume_id}", "arn:aws:ec2:${var.region}::snapshot/*"]
      },
      {
        Sid       = "TagAtCreation"
        Effect    = "Allow"
        Action    = ["ec2:CreateTags"]
        Resource  = ["arn:aws:ec2:${var.region}::snapshot/*"]
        Condition = { StringEquals = { "ec2:CreateAction" = "CreateSnapshot" } }
      },
      {
        Sid       = "ExpireEnvironmentSnapshots"
        Effect    = "Allow"
        Action    = ["ec2:DeleteSnapshot", "ec2:CreateTags"]
        Resource  = ["arn:aws:ec2:${var.region}::snapshot/*"]
        Condition = { StringEquals = { "ec2:ResourceTag/ClarusSnapshot" = var.name } }
      }
    ]
  })
}

resource "aws_dlm_lifecycle_policy" "data" {
  description        = "Daily snapshots of the ${var.name} data disk"
  execution_role_arn = aws_iam_role.snapshots.arn
  state              = "ENABLED"

  policy_details {
    resource_types = ["VOLUME"]
    target_tags    = { ClarusSnapshot = var.name }
    schedule {
      name      = "daily"
      copy_tags = true
      create_rule {
        interval      = 24
        interval_unit = "HOURS"
        times         = [format("%02d:00", var.snapshot_hour_utc)]
      }
      retain_rule {
        interval      = var.snapshot_retention_days
        interval_unit = "DAYS"
      }
      tags_to_add = { ClarusSnapshot = var.name }
    }
  }

  depends_on = [aws_iam_role_policy.snapshots]
}

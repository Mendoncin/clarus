resource "aws_cloudwatch_log_group" "host" {
  for_each          = toset(["application", "worker", "ingress", "session"])
  name              = "${module.host.log_prefix}/${each.key}"
  retention_in_days = local.log_retention
}

resource "aws_sns_topic" "alarms" {
  name              = "${local.name}-alarms"
  kms_master_key_id = aws_kms_key.alarms.arn
}

# CloudWatch must be able to publish to an encrypted SNS topic. The
# customer-managed key permits that specific service and account.
resource "aws_kms_key" "alarms" {
  description             = "Encrypt ${local.name} alarm notifications"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AccountKeyAdministration"
        Effect    = "Allow"
        Principal = { AWS = "arn:aws:iam::${var.account_id}:root" }
        Action    = "kms:*"
        Resource  = "*"
      },
      {
        Sid       = "CloudWatchNotifications"
        Effect    = "Allow"
        Principal = { Service = "cloudwatch.amazonaws.com" }
        Action    = ["kms:Decrypt", "kms:GenerateDataKey*"]
        Resource  = "*"
        Condition = { StringEquals = { "aws:SourceAccount" = var.account_id } }
      }
    ]
  })
}

locals {
  alarms = {
    host-status = {
      namespace  = "AWS/EC2"
      metric     = "StatusCheckFailed"
      comparison = "GreaterThanOrEqualToThreshold"
      threshold  = 1
      dimensions = { InstanceId = module.host.instance_id }
      statistic  = "Maximum"
    }
    host-credits = {
      namespace  = "AWS/EC2"
      metric     = "CPUCreditBalance"
      comparison = "LessThanThreshold"
      threshold  = 10
      dimensions = { InstanceId = module.host.instance_id }
      statistic  = "Average"
    }
    db-storage = {
      namespace  = "AWS/RDS"
      metric     = "FreeStorageSpace"
      comparison = "LessThanThreshold"
      threshold  = 5368709120
      dimensions = { DBInstanceIdentifier = module.database.identifier }
      statistic  = "Minimum"
    }
    db-cpu = {
      namespace  = "AWS/RDS"
      metric     = "CPUUtilization"
      comparison = "GreaterThanThreshold"
      threshold  = 80
      dimensions = { DBInstanceIdentifier = module.database.identifier }
      statistic  = "Average"
    }
    db-connections = {
      namespace  = "AWS/RDS"
      metric     = "DatabaseConnections"
      comparison = "GreaterThanThreshold"
      threshold  = var.database_connections_alarm
      dimensions = { DBInstanceIdentifier = module.database.identifier }
      statistic  = "Maximum"
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "reference" {
  for_each            = local.alarms
  alarm_name          = "${local.name}-${each.key}"
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  comparison_operator = each.value.comparison
  threshold           = each.value.threshold
  dimensions          = each.value.dimensions
  statistic           = each.value.statistic
  period              = 300
  evaluation_periods  = 2
  treat_missing_data  = "missing"
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]
}

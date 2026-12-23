mock_provider "aws" {
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::000000000000:role/fixture-role" }
  }
  mock_data "aws_ami" {
    defaults = {
      architecture = "x86_64"
      id           = "ami-00000000000000000"
    }
  }
}

variables {
  name                    = "clarus-production"
  environment             = "production"
  region                  = "sa-east-1"
  account_id              = "000000000000"
  ami_id                  = "ami-00000000000000000"
  subnet_id               = "subnet-00000000000000001"
  security_group_id       = "sg-00000000000000001"
  availability_zone       = "sa-east-1a"
  docker_package_version  = "99.0.0-fixture"
  compose_package_version = "99.0.0-fixture"
  snapshot_retention_days = 30
  document_access = [
    {
      Sid      = "DocumentBucket"
      Effect   = "Allow"
      Action   = ["s3:ListBucket"]
      Resource = ["arn:aws:s3:::clarus-production-fixture-documents"]
    },
    {
      Sid      = "DocumentObjects"
      Effect   = "Allow"
      Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
      Resource = ["arn:aws:s3:::clarus-production-fixture-documents/d/s3/*"]
    }
  ]
}

run "host_policy" {
  command = plan
  module {
    source = "../../modules/host"
  }


  assert {
    condition     = aws_instance.this.ami == var.ami_id && aws_instance.this.instance_type == "t3a.medium" && data.aws_ami.selected.architecture == "x86_64" && try(tolist(data.aws_ami.selected.owners) == tolist(["099720109477"]), false) && toset(aws_instance.this.vpc_security_group_ids) == toset([var.security_group_id])
    error_message = "HOST_ARCHITECTURE: explicit AMD64 Canonical AMI and approved network required."
  }
  assert {
    condition     = one(aws_instance.this.metadata_options).http_tokens == "required" && one(aws_instance.this.metadata_options).http_endpoint == "enabled" && one(aws_instance.this.metadata_options).http_put_response_hop_limit == 2 && one(aws_instance.this.metadata_options).http_protocol_ipv6 == "disabled"
    error_message = "HOST_IMDS: IMDSv2, hop limit 2 and IPv6 metadata disabled required."
  }
  assert {
    condition     = one(aws_instance.this.root_block_device).encrypted && one(aws_ebs_volume.production).encrypted && one(aws_instance.this.root_block_device).delete_on_termination && aws_volume_attachment.data.volume_id == one(aws_ebs_volume.production).id && aws_volume_attachment.data.instance_id == aws_instance.this.id
    error_message = "HOST_DISKS: encrypted root and separate persistent data volume required."
  }
  assert {
    condition     = aws_instance.this.iam_instance_profile == aws_iam_instance_profile.this.name && aws_iam_instance_profile.this.role == aws_iam_role.host.name && aws_iam_role.host.name == "clarus-production-host" && jsonencode(jsondecode(aws_iam_role.host.assume_role_policy)) == jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "ec2.amazonaws.com" } }] }) && aws_iam_role.snapshots.name != aws_iam_role.host.name
    error_message = "HOST_IDENTITY: instance profile with independent snapshot identity required."
  }
  assert {
    condition = try(jsondecode(aws_iam_role_policy.host.policy).Version == "2012-10-17" && length(jsondecode(aws_iam_role_policy.host.policy).Statement) == 8 && toset([
      for statement in jsondecode(aws_iam_role_policy.host.policy).Statement : jsonencode(merge(statement, { Action = sort(flatten([statement.Action])), Resource = sort(flatten([statement.Resource])) }))
      ]) == toset([
      for sid, statement in {
        DocumentBucket      = { Action = ["s3:ListBucket"], Resource = ["arn:aws:s3:::clarus-production-fixture-documents"] }
        DocumentObjects     = { Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], Resource = ["arn:aws:s3:::clarus-production-fixture-documents/d/s3/*"] }
        SessionRegistration = { Action = ["ssm:UpdateInstanceInformation"], Resource = ["*"] }
        SessionChannels     = { Action = ["ssmmessages:CreateControlChannel", "ssmmessages:CreateDataChannel", "ssmmessages:OpenControlChannel", "ssmmessages:OpenDataChannel"], Resource = ["*"] }
        RuntimeParameters   = { Action = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"], Resource = ["arn:aws:ssm:sa-east-1:000000000000:parameter/clarus/production/runtime/*"] }
        LogStreams          = { Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = ["arn:aws:logs:sa-east-1:000000000000:log-group:/clarus/production/*:log-stream:*"] }
        DescribeStreams     = { Action = ["logs:DescribeLogStreams"], Resource = ["arn:aws:logs:sa-east-1:000000000000:log-group:/clarus/production/*:*"] }
        Metrics             = { Action = ["cloudwatch:PutMetricData"], Resource = ["*"], Condition = { StringEquals = { "cloudwatch:namespace" = "Clarus/production" } } }
        } : jsonencode(merge(statement, {
          Sid      = sid
          Effect   = "Allow"
          Action   = sort(statement.Action)
          Resource = sort(statement.Resource)
      }))
    ]), false)
    error_message = "HOST_IAM_SCOPE: exact runtime actions and environment resources required."
  }
  assert {
    condition     = anytrue([for statement in jsondecode(aws_iam_role_policy.host.policy).Statement : try(statement.Sid == "Metrics" && statement.Condition.StringEquals["cloudwatch:namespace"] == "Clarus/production", false)])
    error_message = "HOST_IAM_METRICS: metrics namespace restriction required."
  }
  assert {
    condition     = aws_dlm_lifecycle_policy.data.execution_role_arn == aws_iam_role.snapshots.arn && one(aws_dlm_lifecycle_policy.data.policy_details).target_tags["ClarusSnapshot"] == "clarus-production" && one(one(one(aws_dlm_lifecycle_policy.data.policy_details).schedule).retain_rule).interval == 30
    error_message = "HOST_SNAPSHOTS: environment-tagged DLM schedule and retention required."
  }
  assert {
    condition = try(jsonencode(jsondecode(aws_iam_role.snapshots.assume_role_policy)) == jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "dlm.amazonaws.com" } }] }) && aws_iam_role_policy.snapshots.role == aws_iam_role.snapshots.name && jsondecode(aws_iam_role_policy.snapshots.policy).Version == "2012-10-17" && length(jsondecode(aws_iam_role_policy.snapshots.policy).Statement) == 4 && toset([
      for statement in jsondecode(aws_iam_role_policy.snapshots.policy).Statement : jsonencode(merge(statement, { Action = sort(flatten([statement.Action])), Resource = sort(flatten([statement.Resource])) }))
      ]) == toset([
      for statement in [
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
          Resource = ["arn:aws:ec2:sa-east-1:000000000000:volume/${one(aws_ebs_volume.production).id}", "arn:aws:ec2:sa-east-1::snapshot/*"]
        },
        {
          Sid       = "TagAtCreation"
          Effect    = "Allow"
          Action    = ["ec2:CreateTags"]
          Resource  = ["arn:aws:ec2:sa-east-1::snapshot/*"]
          Condition = { StringEquals = { "ec2:CreateAction" = "CreateSnapshot" } }
        },
        {
          Sid       = "ExpireEnvironmentSnapshots"
          Effect    = "Allow"
          Action    = ["ec2:DeleteSnapshot", "ec2:CreateTags"]
          Resource  = ["arn:aws:ec2:sa-east-1::snapshot/*"]
          Condition = { StringEquals = { "ec2:ResourceTag/ClarusSnapshot" = "clarus-production" } }
        }
      ] : jsonencode(merge(statement, { Action = sort(flatten([statement.Action])), Resource = sort(flatten([statement.Resource])) }))
    ]), false)
    error_message = "HOST_SNAPSHOT_IAM: snapshot identity must keep its exact trust, actions, volume and tag scope."
  }
  assert {
    condition = !strcontains(local.cloud_init, "http://") && jsonencode(yamldecode(local.cloud_init).apt) == jsonencode({
      preserve_sources_list = false
      primary               = [{ arches = ["default"], uri = "https://archive.ubuntu.com/ubuntu/" }]
      security              = [{ arches = ["default"], uri = "https://security.ubuntu.com/ubuntu/" }]
    }) && jsonencode(yamldecode(local.cloud_init).packages) == jsonencode([["docker.io", "99.0.0-fixture"], ["docker-compose-v2", "99.0.0-fixture"]])
    error_message = "HOST_PACKAGES: pinned packages must come from the HTTPS Ubuntu repositories."
  }
  assert {
    condition = length(local.cloud_init) <= 16384 && aws_instance.this.user_data == local.cloud_init && keys(yamldecode(local.cloud_init)) == ["apt", "bootcmd", "package_update", "packages", "runcmd", "write_files"] && jsonencode(yamldecode(local.cloud_init).bootcmd) == jsonencode([["cloud-init-per", "instance", "clarus-mask-docker", "systemctl", "mask", "docker.service", "docker.socket"]]) && jsonencode(yamldecode(local.cloud_init).runcmd) == jsonencode([
      ["systemctl", "unmask", "docker.service", "docker.socket"],
      ["systemctl", "daemon-reload"],
      ["systemctl", "enable", "--now", "clarus-data.service"],
      ["systemctl", "restart", "docker.service"]
      ]) && jsonencode([for entry in yamldecode(local.cloud_init).write_files : [keys(entry), entry.permissions]]) == jsonencode([
      for i, permissions in ["0755", "0755", "0755", "0644", "0644", "0755", "0644", "0644"] : [contains([3, 4], i) ? ["content", "encoding", "path", "permissions"] : ["content", "path", "permissions"], permissions]
      ]) && alltrue([for entry in yamldecode(local.cloud_init).write_files : try(entry.encoding == "gzip+base64", !contains(["/usr/local/lib/clarus/data_volume.py", "/usr/local/lib/clarus/init_data.py"], entry.path))]) && { for entry in yamldecode(local.cloud_init).write_files : entry.path => entry.content } == {
      "/usr/local/sbin/clarus-mount-data"                = templatefile("../../modules/host/mount-data.sh.tftpl", { environment = var.environment, volume_id = one(aws_ebs_volume.production).id, size_gib = var.data_volume_gib })
      "/usr/local/sbin/clarus-data-init"                 = templatefile("../../modules/host/init-data.sh.tftpl", { environment = var.environment, volume_id = one(aws_ebs_volume.production).id, size_gib = var.data_volume_gib })
      "/usr/local/sbin/clarus-data-adopt"                = templatefile("../../modules/host/adopt-data.sh.tftpl", { environment = var.environment, volume_id = one(aws_ebs_volume.production).id, size_gib = var.data_volume_gib })
      "/usr/local/lib/clarus/data_volume.py"             = base64gzip(file("../../modules/host/data_volume.py"))
      "/usr/local/lib/clarus/init_data.py"               = base64gzip(file("../../modules/host/init_data.py"))
      "/usr/local/sbin/clarus-imds-filter"               = file("../../modules/host/imds-filter.sh")
      "/etc/systemd/system/clarus-data.service"          = file("../../modules/host/clarus-data.service")
      "/etc/systemd/system/docker.service.d/clarus.conf" = "[Unit]\nRequires=clarus-data.service\nAfter=clarus-data.service\n[Service]\nExecStartPre=/usr/local/sbin/clarus-mount-data\nExecStartPre=/usr/local/sbin/clarus-imds-filter\nExecStartPost=/usr/local/sbin/clarus-imds-filter\n"
    }
    error_message = "HOST_BOOTSTRAP: exact files, commands, metadata filter and Docker ordering required."
  }
}

run "host_operational_overrides" {
  command = plan
  module {
    source = "../../modules/host"
  }
  variables {
    detailed_monitoring     = false
    snapshot_hour_utc       = 8
    snapshot_retention_days = 30
  }
  assert {
    condition     = !aws_instance.this.monitoring && toset(one(one(one(aws_dlm_lifecycle_policy.data.policy_details).schedule).create_rule).times) == toset(["08:00"]) && one(one(one(aws_dlm_lifecycle_policy.data.policy_details).schedule).retain_rule).interval == 30
    error_message = "HOST_OPERATIONAL_OVERRIDES: monitoring, snapshot time and retention must use parameters."
  }
}

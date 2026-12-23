locals {
  production = var.environment == "production"
  ssm_prefix = "/clarus/${var.environment}"
  log_prefix = "/clarus/${var.environment}"
}

data "aws_ami" "selected" {
  owners = ["099720109477"] # Canonical
  filter {
    name   = "image-id"
    values = [var.ami_id]
  }
  filter {
    name   = "architecture"
    values = ["x86_64"]
  }
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd*/ubuntu-noble-24.04-amd64-server-*"]
  }
}

# The data volume has a separate resource lifecycle from the instance.
resource "aws_ebs_volume" "production" {
  count             = local.production ? 1 : 0
  availability_zone = var.availability_zone
  size              = var.data_volume_gib
  type              = "gp3"
  encrypted         = true
  tags = {
    Name           = "${var.name}-data"
    ClarusSnapshot = var.name
  }
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_ebs_volume" "staging" {
  count             = local.production ? 0 : 1
  availability_zone = var.availability_zone
  size              = var.data_volume_gib
  type              = "gp3"
  encrypted         = true
  tags = {
    Name           = "${var.name}-data"
    ClarusSnapshot = var.name
  }
}

locals {
  data_volume_id = local.production ? aws_ebs_volume.production[0].id : aws_ebs_volume.staging[0].id
  volume_config = {
    environment = var.environment
    volume_id   = local.data_volume_id
    size_gib    = var.data_volume_gib
  }
  mount_script = templatefile("${path.module}/mount-data.sh.tftpl", local.volume_config)
  init_script  = templatefile("${path.module}/init-data.sh.tftpl", local.volume_config)
  adopt_script = templatefile("${path.module}/adopt-data.sh.tftpl", local.volume_config)
  cloud_init = "#cloud-config\n${yamlencode({
    # The security group has no egress on port 80 (D-F3B-R01).
    apt = {
      preserve_sources_list = false
      primary               = [{ arches = ["default"], uri = "https://archive.ubuntu.com/ubuntu/" }]
      security              = [{ arches = ["default"], uri = "https://security.ubuntu.com/ubuntu/" }]
    }
    # Prevent package post-install scripts from starting Docker before data validation.
    bootcmd        = [["cloud-init-per", "instance", "clarus-mask-docker", "systemctl", "mask", "docker.service", "docker.socket"]]
    package_update = true
    packages       = [["docker.io", var.docker_package_version], ["docker-compose-v2", var.compose_package_version]]
    write_files = [
      {
        path        = "/usr/local/sbin/clarus-mount-data"
        permissions = "0755"
        content     = local.mount_script
      },
      {
        path        = "/usr/local/sbin/clarus-data-init"
        permissions = "0755"
        content     = local.init_script
      },
      {
        path        = "/usr/local/sbin/clarus-data-adopt"
        permissions = "0755"
        content     = local.adopt_script
      },
      {
        path        = "/usr/local/lib/clarus/data_volume.py"
        permissions = "0644"
        encoding    = "gzip+base64"
        content     = base64gzip(file("${path.module}/data_volume.py"))
      },
      {
        path        = "/usr/local/lib/clarus/init_data.py"
        permissions = "0644"
        encoding    = "gzip+base64"
        content     = base64gzip(file("${path.module}/init_data.py"))
      },
      {
        path        = "/usr/local/sbin/clarus-imds-filter"
        permissions = "0755"
        content     = file("${path.module}/imds-filter.sh")
      },
      {
        path        = "/etc/systemd/system/clarus-data.service"
        permissions = "0644"
        content     = file("${path.module}/clarus-data.service")
      },
      {
        path        = "/etc/systemd/system/docker.service.d/clarus.conf"
        permissions = "0644"
        content     = "[Unit]\nRequires=clarus-data.service\nAfter=clarus-data.service\n[Service]\nExecStartPre=/usr/local/sbin/clarus-mount-data\nExecStartPre=/usr/local/sbin/clarus-imds-filter\nExecStartPost=/usr/local/sbin/clarus-imds-filter\n"
      }
    ]
    runcmd = [
      ["systemctl", "unmask", "docker.service", "docker.socket"],
      ["systemctl", "daemon-reload"],
      ["systemctl", "enable", "--now", "clarus-data.service"],
      ["systemctl", "restart", "docker.service"]
    ]
  })}"
}

resource "aws_instance" "this" {
  ami                         = var.ami_id
  instance_type               = var.instance_type
  subnet_id                   = var.subnet_id
  vpc_security_group_ids      = [var.security_group_id]
  associate_public_ip_address = true
  iam_instance_profile        = aws_iam_instance_profile.this.name
  monitoring                  = var.detailed_monitoring
  user_data                   = local.cloud_init
  user_data_replace_on_change = true

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
    http_protocol_ipv6          = "disabled"
    instance_metadata_tags      = "disabled"
  }

  root_block_device {
    encrypted             = true
    volume_type           = "gp3"
    volume_size           = var.root_volume_gib
    delete_on_termination = true
  }

  tags = { Name = var.name }
  lifecycle {
    precondition {
      condition     = data.aws_ami.selected.architecture == "x86_64"
      error_message = "The selected Ubuntu 24.04 AMI must be amd64."
    }
    precondition {
      condition     = var.name == "clarus-${var.environment}"
      error_message = "Host name must match the environment."
    }
  }
  depends_on = [aws_iam_role_policy.host]
}

resource "aws_volume_attachment" "data" {
  device_name                    = "/dev/sdf"
  volume_id                      = local.data_volume_id
  instance_id                    = aws_instance.this.id
  stop_instance_before_detaching = true
}

resource "aws_eip" "this" {
  domain   = "vpc"
  instance = aws_instance.this.id
  tags     = { Name = var.name }
}

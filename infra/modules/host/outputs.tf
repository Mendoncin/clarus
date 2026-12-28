output "instance_id" {
  value = aws_instance.this.id
}

output "public_ip" {
  value = aws_eip.this.public_ip
}

output "role_arn" {
  value = aws_iam_role.host.arn
}

output "data_volume_id" {
  value = local.data_volume_id
}

output "ssm_prefix" {
  value = local.ssm_prefix
}

output "log_prefix" {
  value = local.log_prefix
}

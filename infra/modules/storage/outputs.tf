output "documents_name" {
  value = local.buckets.documents
}

output "documents_arn" {
  value = local.bucket_arns.documents
}

output "recovery_name" {
  value = local.buckets.recovery
}

output "recovery_arn" {
  value = local.bucket_arns.recovery
}

output "document_access" {
  value = local.document_access
}

output "backup_role_arn" {
  value = aws_iam_role.backup.arn
}

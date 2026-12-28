output "endpoint" {
  value = aws_db_instance.this.address
}

output "port" {
  value = aws_db_instance.this.port
}

output "identifier" {
  value = aws_db_instance.this.identifier
}

output "master_secret_arn" {
  value = try(aws_db_instance.this.master_user_secret[0].secret_arn, null)
}

output "postgresql" {
  value = {
    database = aws_db_instance.this.db_name
    admin    = aws_db_instance.this.username
    owner    = "clarus_owner"
    runtime  = "clarus_app"
    version  = aws_db_instance.this.engine_version
    pgvector = local.pgvector_reference
  }
}

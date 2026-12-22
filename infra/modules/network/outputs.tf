output "vpc_id" {
  value = aws_vpc.this.id
}

output "host_subnet_id" {
  value = aws_subnet.host.id
}

output "database_subnet_ids" {
  value = aws_subnet.database[*].id
}

output "host_security_group_id" {
  value = aws_security_group.host.id
}

output "database_security_group_id" {
  value = aws_security_group.database.id
}

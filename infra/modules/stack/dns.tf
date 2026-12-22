resource "aws_route53_record" "host" {
  zone_id = var.zone_id
  name    = var.domain
  type    = "A"
  ttl     = 300
  records = [module.host.public_ip]

  lifecycle {
    precondition {
      condition     = local.production ? !startswith(var.domain, "staging.") : startswith(var.domain, "staging.")
      error_message = "Staging must use its own staging subdomain."
    }
  }
}

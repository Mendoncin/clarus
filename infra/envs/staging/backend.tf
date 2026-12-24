terraform {
  backend "s3" {
    key          = "clarus/staging/terraform.tfstate"
    region       = "sa-east-1"
    encrypt      = true
    use_lockfile = true
  }
}

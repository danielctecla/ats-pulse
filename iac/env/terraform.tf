terraform {
  # 1.10+ for the S3 backend's native locking (use_lockfile)
  required_version = ">= 1.10"

  # The bucket (iac/bootstrap) contains the account ID, so it's passed at init:
  # terraform init -backend-config="bucket=$TF_STATE_BUCKET"
  backend "s3" {
    key          = "ats-pulse/terraform.tfstate"
    region       = "us-east-1"
    use_lockfile = true
    encrypt      = true
  }

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.70"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.8"
    }
  }
}

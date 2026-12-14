terraform {
  required_version = ">= 1.10.0"

  # um state por ambiente: oficina-lambda-auth/<ambiente>.tfstate
  backend "s3" {
    encrypt      = true
    use_lockfile = true
  }

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.6"
    }
  }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Projeto       = "oficina"
      Ambiente      = var.ambiente
      Repositorio   = "oficina-lambda-auth"
      GerenciadoPor = "terraform"
    }
  }
}

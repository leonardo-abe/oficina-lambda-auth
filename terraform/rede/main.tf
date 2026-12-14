# Rede das Functions, compartilhada por homologação e produção.
#
# A Function auth-cpf precisa estar na VPC para alcançar o RDS (sem endereço público).
# Na VPC ela não tem internet, mas precisa dela para o SSM (segredos) e para enviar
# telemetria ao Datadog: por isso as subnets privadas saem pela internet por um NAT
# Gateway. O VPC Link do API Gateway também fica nessas subnets.

terraform {
  required_version = ">= 1.10.0"

  backend "s3" {
    encrypt      = true
    use_lockfile = true
  }

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Projeto       = "oficina"
      Repositorio   = "oficina-lambda-auth"
      GerenciadoPor = "terraform"
    }
  }
}

variable "aws_region" {
  description = "Região AWS."
  type        = string
  default     = "us-east-1"
}

variable "subnets_privadas" {
  description = "Zona e faixa de IPs de cada subnet privada (dentro do CIDR da VPC default, fora das subnets default)."
  type        = map(string)
  default = {
    "us-east-1a" = "172.31.96.0/20"
    "us-east-1b" = "172.31.112.0/20"
  }
}

data "aws_vpc" "default" {
  default = true
}

# o NAT fica numa subnet pública (default) da primeira zona
data "aws_subnet" "publica" {
  vpc_id            = data.aws_vpc.default.id
  availability_zone = sort(keys(var.subnets_privadas))[0]
  default_for_az    = true
}

resource "aws_subnet" "privada" {
  for_each = var.subnets_privadas

  vpc_id                  = data.aws_vpc.default.id
  availability_zone       = each.key
  cidr_block              = each.value
  map_public_ip_on_launch = false

  tags = {
    Name = "oficina-privada-${each.key}"
  }
}

resource "aws_eip" "nat" {
  domain = "vpc"

  tags = {
    Name = "oficina-nat"
  }
}

resource "aws_nat_gateway" "this" {
  allocation_id = aws_eip.nat.id
  subnet_id     = data.aws_subnet.publica.id

  tags = {
    Name = "oficina-nat"
  }
}

resource "aws_route_table" "privada" {
  vpc_id = data.aws_vpc.default.id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.this.id
  }

  tags = {
    Name = "oficina-privada"
  }
}

resource "aws_route_table_association" "privada" {
  for_each       = aws_subnet.privada
  subnet_id      = each.value.id
  route_table_id = aws_route_table.privada.id
}

resource "aws_security_group" "lambda" {
  #checkov:skip=CKV2_AWS_5:associado à Function auth-cpf no stack terraform/ambiente (outro state)
  #checkov:skip=CKV_AWS_382:a Function precisa de saída para a internet (SSM, Datadog) via NAT; não há regra de entrada
  name        = "oficina-lambda"
  description = "Functions na VPC: sem entrada, saida via NAT"
  vpc_id      = data.aws_vpc.default.id

  egress {
    description = "Saida para RDS (VPC) e internet via NAT (SSM, Datadog)"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "vpc_link" {
  #checkov:skip=CKV2_AWS_5:associado ao VPC Link no stack terraform/ambiente (outro state)
  name        = "oficina-apigw-vpc-link"
  description = "VPC Link do API Gateway: saida so para o NLB interno da API"
  vpc_id      = data.aws_vpc.default.id

  egress {
    description = "HTTP para o NLB interno da API"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = [data.aws_vpc.default.cidr_block]
  }
}

# Contrato com a parte "ambiente" deste repositório (lida por data source).
resource "aws_ssm_parameter" "lambda_subnet_ids" {
  #checkov:skip=CKV2_AWS_34:ids de subnet não são segredo
  name  = "/oficina/rede/lambda_subnet_ids"
  type  = "StringList"
  value = join(",", [for s in aws_subnet.privada : s.id])
}

resource "aws_ssm_parameter" "lambda_sg_id" {
  #checkov:skip=CKV2_AWS_34:id de security group não é segredo
  name  = "/oficina/rede/lambda_sg_id"
  type  = "String"
  value = aws_security_group.lambda.id
}

resource "aws_ssm_parameter" "vpc_link_sg_id" {
  #checkov:skip=CKV2_AWS_34:id de security group não é segredo
  name  = "/oficina/rede/vpc_link_sg_id"
  type  = "String"
  value = aws_security_group.vpc_link.id
}

output "subnets_privadas" {
  description = "Subnets privadas (Functions e VPC Link)."
  value       = [for s in aws_subnet.privada : s.id]
}

output "nat_ip" {
  description = "IP público de saída das Functions."
  value       = aws_eip.nat.public_ip
}

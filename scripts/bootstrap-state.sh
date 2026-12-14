#!/usr/bin/env bash
# Garante que o bucket do state remoto existe e imprime o nome dele.
#
# O nome inclui o id da conta (oficina-tfstate-<account_id>) porque o AWS Academy
# pode trocar de conta entre sessões: numa conta nova o bucket é criado de novo, sem
# passo manual. O mesmo bucket é compartilhado pelos repositórios de infra, cada um
# com sua própria key.
set -euo pipefail

# stdout é reservado para o nome do bucket (lido com $(...) pelo chamador): toda saída
# dos comandos aws vai para stderr.
exec 3>&1 1>&2

REGIAO="${AWS_REGION:-us-east-1}"
CONTA=$(aws sts get-caller-identity --query Account --output text)
BUCKET="oficina-tfstate-${CONTA}"

if ! aws s3api head-bucket --bucket "$BUCKET" >/dev/null 2>&1; then
  echo "Criando bucket de state $BUCKET" >&2
  if [[ "$REGIAO" == "us-east-1" ]]; then
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGIAO" >/dev/null
  else
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGIAO" \
      --create-bucket-configuration "LocationConstraint=$REGIAO" >/dev/null
  fi
  aws s3api wait bucket-exists --bucket "$BUCKET"
fi

# idempotente: reaplica as proteções mesmo se o bucket já existia
aws s3api put-bucket-versioning --bucket "$BUCKET" \
  --versioning-configuration Status=Enabled
aws s3api put-bucket-encryption --bucket "$BUCKET" \
  --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws s3api put-public-access-block --bucket "$BUCKET" \
  --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

echo "$BUCKET" >&3

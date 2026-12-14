#!/usr/bin/env bash
# Empacota cada Function em build/<nome>/ (código + dependências), pronto para o
# Terraform zipar. Dependências vêm do uv.lock, compiladas para o runtime da Lambda
# (Linux x86_64, Python 3.13).
set -euo pipefail

RAIZ=$(cd "$(dirname "$0")/.." && pwd)
BUILD="$RAIZ/build"
FUNCTIONS=(auth_cpf auth_funcionario authorizer notificacao)
RDS_CA_URL="https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem"

rm -rf "$BUILD"
mkdir -p "$BUILD/_deps"

uv export --frozen --no-dev --no-hashes --no-emit-project --quiet -o "$BUILD/requirements.txt"
uv pip install --quiet \
  --target "$BUILD/_deps" \
  --python-platform x86_64-manylinux2014 \
  --python-version 3.13 \
  -r "$BUILD/requirements.txt"

for f in "${FUNCTIONS[@]}"; do
  mkdir -p "$BUILD/$f"
  cp -R "$BUILD/_deps/." "$BUILD/$f/"
  cp -R "$RAIZ/src/comum" "$RAIZ/src/$f" "$BUILD/$f/"
done

# CAs do RDS: as Functions de login conectam ao banco com TLS verificando o certificado
curl -fsSL --proto "=https" --tlsv1.2 "$RDS_CA_URL" -o "$BUILD/auth_cpf/rds-ca-bundle.pem"
cp "$BUILD/auth_cpf/rds-ca-bundle.pem" "$BUILD/auth_funcionario/rds-ca-bundle.pem"

find "$BUILD" -name "__pycache__" -type d -prune -exec rm -rf {} +
rm -rf "$BUILD/_deps" "$BUILD/requirements.txt"

for f in "${FUNCTIONS[@]}"; do
  echo "build/$f: $(find "$BUILD/$f" -type f | wc -l) arquivos"
done

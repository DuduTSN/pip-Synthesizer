#!/usr/bin/env bash
# Instala hts_engine_API 1.10 em ~/.local (com patch para ignorar opções desconhecidas
# de voices HTS_SVSS).
set -e
PREFIX="${PREFIX:-$HOME/.local}"
VERSION=1.10
TMP=$(mktemp -d)
cd "$TMP"
echo "==> A descarregar hts_engine_API-${VERSION}..."
wget -q "http://downloads.sourceforge.net/hts-engine/hts_engine_API-${VERSION}.tar.gz" \
  -O hts_engine_API.tar.gz
tar xzf hts_engine_API.tar.gz
cd "hts_engine_API-${VERSION}"

echo "==> A aplicar patch (ignorar opções desconhecidas no header)..."
python3 - <<'PY'
from pathlib import Path
p = Path("lib/HTS_model.c")
t = p.read_text()
t = t.replace(
    'HTS_error(0, "HTS_ModelSet_load: Unknown option %s.\\n", buff1);',
    'HTS_error(0, "HTS_ModelSet_load: Ignoring unknown option %s.\\n", buff1); /* SVSS compat */'
)
p.write_text(t)
print("patch aplicado")
PY

echo "==> A compilar e instalar em $PREFIX ..."
./configure --prefix="$PREFIX"
make -j"$(nproc 2>/dev/null || echo 2)"
make install
echo "==> hts_engine instalado: $PREFIX/bin/hts_engine"
"$PREFIX/bin/hts_engine" 2>&1 | head -5 || true
rm -rf "$TMP"
echo "OK. Garante que $PREFIX/bin está no PATH."

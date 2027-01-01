#!/usr/bin/env bash
# Construit Free Pascal pour le navigateur : compilateur ppcwasm32.wasm (FPC compilé en WebAssembly)
# et unités wasm32-wasip1 (rtl, rtl-objpas, crt minimal), dans $SORTIE (défaut : site/fpc).
# Prérequis : fpc 3.2.x (amorçage), git, make, python3.
# Variables : FPC_COMMIT (commit épinglé), TRAVAIL (dossier de build), SORTIE.
set -euo pipefail
FPC_COMMIT="${FPC_COMMIT:-$(cat "$(dirname "$0")/FPC_COMMIT")}"
ICI="$(cd "$(dirname "$0")" && pwd)"
TRAVAIL="${TRAVAIL:-$PWD/.fpc-build}"
SORTIE="${SORTIE:-$ICI/../site/fpc}"
mkdir -p "$TRAVAIL" "$SORTIE"
cd "$TRAVAIL"

if [ ! -d src/.git ]; then
  git init -q src
  git -C src remote add origin https://gitlab.com/freepascal.org/fpc/source.git
fi
git -C src fetch -q --depth 1 origin "$FPC_COMMIT"
git -C src checkout -q FETCH_HEAD

# 1) compilateur croisé + unités pour la cible wasm32-wasip1
CROISE=$(ls -d inst/lib/fpc/*/ppcrosswasm32 2>/dev/null | head -1 || true)
if [ -z "$CROISE" ]; then
  rm -rf croise && cp -r src croise
  make -C croise -j"$(nproc)" clean all OS_TARGET=wasip1 CPU_TARGET=wasm32 BINUTILSPREFIX= OPT="-O-" PP=fpc > croise.log 2>&1
  test -x croise/compiler/ppcrosswasm32 || { tail -40 croise.log; exit 1; }
  make -C croise crossinstall OS_TARGET=wasip1 CPU_TARGET=wasm32 INSTALL_PREFIX="$TRAVAIL/inst" >> croise.log 2>&1
fi
CROISE="$TRAVAIL/$(cd "$TRAVAIL" && ls -d inst/lib/fpc/*/ppcrosswasm32 | head -1)"   # inst/lib/fpc/<version>/
UNITES="$(dirname "$CROISE")/units/wasm32-wasip1"

# 2) le compilateur lui-même en WebAssembly : le « make all » croisé ci-dessus le produit aussi
#    (compiler/ppcwasm32.wasm, compilateur FPC exécutable sous WASI)
test -f croise/compiler/ppcwasm32.wasm || { tail -40 croise.log; exit 1; }

# 3) unité crt minimale
mkdir -p crt
"$CROISE" -Twasip1 -O- -Ur -FU"$TRAVAIL/crt" -Fu"$UNITES/rtl" "$ICI/crt.pas" > /dev/null

# 4) paquet pour le site
cp croise/compiler/ppcwasm32.wasm "$SORTIE/ppcwasm32.wasm"
python3 "$ICI/paquet.py" "$SORTIE/unites.bin.gz" \
  "rtl=$UNITES/rtl" "rtl-objpas=$UNITES/rtl-objpas" "crt=$TRAVAIL/crt"
echo "$FPC_COMMIT" > "$SORTIE/FPC_COMMIT"
ls -la "$SORTIE"

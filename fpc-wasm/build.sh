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
if [ ! -x inst/lib/fpc/3.3.1/ppcrosswasm32 ]; then
  rm -rf croise && cp -r src croise
  make -C croise -j"$(nproc)" clean all OS_TARGET=wasip1 CPU_TARGET=wasm32 BINUTILSPREFIX= OPT="-O-" PP=fpc > croise.log 2>&1
  make -C croise crossinstall OS_TARGET=wasip1 CPU_TARGET=wasm32 INSTALL_PREFIX="$TRAVAIL/inst" >> croise.log 2>&1
fi
UNITES="$TRAVAIL/inst/lib/fpc/3.3.1/units/wasm32-wasip1"

# 2) le compilateur lui-même en WebAssembly (l'échec final du « cycle » est attendu :
#    le makefile essaie d'exécuter ppcwasm32.wasm comme un programme natif)
if [ ! -f natif/compiler/ppcwasm32.wasm ]; then
  rm -rf natif && cp -r src natif
  make -C natif -j"$(nproc)" all OS_TARGET=wasip1 CPU_TARGET=wasm32 BINUTILSPREFIX= \
    OPT="-O- -g- -CTbfexceptions -CTsaturatingfloattoint" PP="$(command -v ppcx64)" > natif.log 2>&1 || true
  test -f natif/compiler/ppcwasm32.wasm || { tail -40 natif.log; exit 1; }
fi

# 3) unité crt minimale
mkdir -p crt
"$TRAVAIL/inst/lib/fpc/3.3.1/ppcrosswasm32" -Twasip1 -O- -Ur -FU"$TRAVAIL/crt" -Fu"$UNITES/rtl" "$ICI/crt.pas" > /dev/null

# 4) paquet pour le site
cp natif/compiler/ppcwasm32.wasm "$SORTIE/ppcwasm32.wasm"
python3 "$ICI/paquet.py" "$SORTIE/unites.bin.gz" \
  "rtl=$UNITES/rtl" "rtl-objpas=$UNITES/rtl-objpas" "crt=$TRAVAIL/crt"
echo "$FPC_COMMIT" > "$SORTIE/FPC_COMMIT"
ls -la "$SORTIE"

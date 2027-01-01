"""Regroupe des unités FPC (.ppu, .o) en un seul fichier gzip pour le navigateur.

Format : 4 octets (taille de l'index, petit-boutiste) + index JSON {"dossier/fichier": [début, taille]}
+ contenus concaténés, le tout compressé en gzip (décompressé par DecompressionStream).
Usage : python3 paquet.py sortie.bin.gz nom=dossier [nom=dossier ...]
"""
import gzip
import json
import re
import struct
import sys
from pathlib import Path

# pages de codes cpNNN (cp1252, cp437…) : inutiles en TP, retirées pour réduire le téléchargement.
# unicodedata est gardé volontairement (utilisé par character, fpwidestring…).


def main() -> None:
    sortie, *paires = sys.argv[1:]
    index, blocs, pos = {}, [], 0
    for paire in paires:
        nom, dossier = paire.split("=", 1)
        for f in sorted(Path(dossier).iterdir()):
            if f.suffix not in (".ppu", ".o") or (nom == "rtl" and re.fullmatch(r"cp\d+", f.stem)):
                continue
            data = f.read_bytes()
            index[f"{nom}/{f.name}"] = [pos, len(data)]
            blocs.append(data)
            pos += len(data)
    tete = json.dumps(index, separators=(",", ":")).encode()
    with gzip.open(sortie, "wb", compresslevel=9) as g:
        g.write(struct.pack("<I", len(tete)) + tete)
        for b in blocs:
            g.write(b)
    print(f"{len(index)} fichiers, {pos / 1e6:.1f} Mo -> {Path(sortie).stat().st_size / 1e6:.1f} Mo gzip")


if __name__ == "__main__":
    main()

"""Assemble le site statique tpnote dans un dossier (GitHub Pages).

    npm ci && python3 scripts/build_site.py --fpc site/fpc --sortie _site --canal stable --version 1.2.0

--fpc : dossier produit par fpc-wasm/build.sh (ppcwasm32.wasm, unites.bin.gz).
"""
from __future__ import annotations

import argparse
import json
import shutil
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
PYODIDE = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--fpc", required=True, type=Path)
    p.add_argument("--sortie", required=True, type=Path)
    p.add_argument("--canal", default="dev", choices=["stable", "preprod", "dev"])
    p.add_argument("--version", default="dev")
    a = p.parse_args()
    out: Path = a.sortie
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    # page : l'interface de `tpnote web`, branchée sur Python dans le navigateur
    # « </ » échappé : une version (nom de tag) ne peut pas fermer le <script>
    info = json.dumps({"version": a.version, "canal": a.canal}, ensure_ascii=False).replace("</", "<\\/")
    html = (RACINE / "tpnote" / "static" / "index.html").read_text(encoding="utf-8")
    html = html.replace("</head>", f'<link rel="icon" href="data:,">\n<link rel="stylesheet" href="site.css">\n'
                                   f"<script>window.TPNOTE_NAVIGATEUR = true; window.TPNOTE_INFO = {info};</script>\n</head>", 1)
    html = html.replace("</body>", '<script type="module" src="app.js"></script>\n</body>', 1)
    (out / "index.html").write_text(html, encoding="utf-8")
    for f in (RACINE / "site").iterdir():
        if f.is_file() and f.suffix in (".js", ".css", ".html", ".svg"):
            shutil.copy(f, out / f.name)

    # dépendances JS
    nm = RACINE / "node_modules"
    shutil.copytree(nm / "@bjorn3" / "browser_wasi_shim" / "dist", out / "vendor" / "browser_wasi_shim",
                    ignore=shutil.ignore_patterns("*.tsbuildinfo", "*.d.ts"))
    (out / "pyodide").mkdir()
    for f in PYODIDE:
        shutil.copy(nm / "pyodide" / f, out / "pyodide" / f)

    # Free Pascal WebAssembly
    (out / "fpc").mkdir()
    for f in ("ppcwasm32.wasm", "unites.bin.gz", "FPC_COMMIT"):
        shutil.copy(a.fpc / f, out / "fpc" / f)

    # paquet Python tpnote (sans l'interface, déjà dans la page)
    with zipfile.ZipFile(out / "tpnote.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted((RACINE / "tpnote").rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts and "static" not in f.parts:
                z.write(f, f.relative_to(RACINE))

    # sujet de démonstration (fictif)
    demo = RACINE / "exemple" / "sujets" / "demo"
    fichiers = [str(f.relative_to(demo)) for f in sorted(demo.rglob("*")) if f.is_file() and "__pycache__" not in f.parts]
    for f in fichiers:
        (out / "demo" / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(demo / f, out / "demo" / f)
    (out / "demo" / "fichiers.json").write_text(json.dumps(fichiers))
    (out / ".nojekyll").write_text("")
    taille = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"site {a.canal} {a.version} -> {out} ({taille / 1e6:.1f} Mo)")


if __name__ == "__main__":
    main()

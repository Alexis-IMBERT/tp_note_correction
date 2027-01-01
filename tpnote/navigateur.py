"""Pont entre tpnote et le site statique (Pyodide, dans un Web Worker).

- compilation : Free Pascal compilé en WebAssembly (objet JS `tpnotePascal`, voir site/pascal.js) ;
- exécution : le programme wasm tourne dans un Worker séparé, arrêté au bout du timeout ;
- `requete()` : point d'entrée appelé par le site, mêmes routes que le serveur local (api.py).

Les appels JS asynchrones sont attendus avec `run_sync` (JSPI, Chrome/Edge ≥ 137).
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from . import pascal


def _js():
    import js
    return js.tpnotePascal


def _attendre(promesse):
    from pyodide.ffi import run_sync
    return run_sync(promesse)


def compiler(source: str, dossier: Path, nom: str = "prog") -> pascal.Compilation:
    from pyodide.ffi import to_js
    dossier = Path(dossier)
    octets = source.encode("latin-1", errors="replace")
    (dossier / f"{nom}.pas").write_bytes(octets)
    r = _js().compiler(to_js(octets), nom)          # synchrone (~0,2 s)
    sortie = str(r.sortie)
    lignes = sortie.splitlines()
    erreurs = [l for l in lignes if re.search(r"(Error|Fatal):", l)]
    warnings = [l for l in lignes if "Warning:" in l]
    journal = "\n".join(l for l in lignes if re.search(r"(Error|Fatal|Warning|Note|Hint):", l))
    if not r.ok:
        return pascal.Compilation(False, None, erreurs or ["échec de la compilation"], warnings, journal)
    exe = dossier / f"{nom}.wasm"
    exe.write_bytes(r.wasm.to_bytes())
    return pascal.Compilation(True, exe, erreurs, warnings, journal)


def executer(exe: Path, entree: str, timeout: float) -> tuple[str, str]:
    from pyodide.ffi import to_js
    r = _attendre(_js().executer(to_js(Path(exe).read_bytes()), entree, timeout))
    return str(r.sortie), str(r.statut)


# --------------------------------------------------------------------------
# Atelier monté depuis le dossier local (File System Access API)
# --------------------------------------------------------------------------
_atelier = None


def ouvrir(racine: str) -> str:
    """(Re)crée l'Atelier sur le dossier monté en `racine`."""
    global _atelier
    fermer()
    from .service import Atelier
    _atelier = Atelier(racine)
    return json.dumps(dict(racine=str(_atelier.racine), sujets=[s.id for s in _atelier.sujets()]))


def fermer() -> None:
    global _atelier
    if _atelier is not None:
        _atelier.base.cx.close()
        _atelier = None


def requete(methode: str, chemin: str, q_json: str, corps_json: str, progression=None) -> str:
    """Traite une requête de l'interface. Renvoie du JSON ;
    un téléchargement est renvoyé comme {"fichier_b64": ..., "type": ..., "nom": ...}."""
    from .api import router
    if _atelier is None:
        raise RuntimeError("aucun dossier ouvert")
    q, d = json.loads(q_json or "{}"), json.loads(corps_json or "{}")
    if methode == "POST" and chemin == "/api/groupe/corriger":
        prog = (lambda i, n, courant: progression(i, n, courant)) if progression else None
        r = _atelier.corriger_groupe(d["sujet"], d["groupe"], d.get("etudiants"), prog)
    elif methode == "POST" and chemin == "/api/sujet/test":
        from .api import modifier_test
        prog = (lambda i, n, courant: progression(i, n, courant)) if progression else None
        r = modifier_test(_atelier, d, prog)
    else:
        r = router(_atelier, methode, chemin, q, d)
    if isinstance(r, tuple):
        import base64
        corps, type_, nom = r
        r = {"fichier_b64": base64.b64encode(corps).decode(), "type": type_, "nom": nom}
    return json.dumps(r, ensure_ascii=False, default=str)


def demo(destination: str, source: str) -> str:
    """Copie le sujet de démonstration (fourni par le site) dans l'atelier."""
    import shutil
    dest = Path(destination) / "sujets" / "demo"
    if dest.exists():
        raise FileExistsError("le sujet « demo » existe déjà")
    shutil.copytree(source, dest)
    return str(dest)


os.environ.setdefault("TPNOTE_NAVIGATEUR", "1")

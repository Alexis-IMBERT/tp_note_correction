"""Outils Pascal : lecture des sources, compilation fpc, exécution, harnais de test."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

FPC = os.environ.get("TPNOTE_FPC", "fpc")
TIMEOUT_EXEC = float(os.environ.get("TPNOTE_TIMEOUT", "2"))
# Dans le navigateur (Pyodide), fpc est remplacé par Free Pascal compilé en WebAssembly (voir navigateur.py).
NAVIGATEUR = sys.platform == "emscripten"


def fpc_disponible() -> bool:
    return NAVIGATEUR or shutil.which(FPC) is not None


def normaliser(texte: str) -> str:
    """Minuscules, sans accents (pour comparer des sorties libres)."""
    texte = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in texte if not unicodedata.combining(c)).lower()


def lire_source(chemin: Path) -> str:
    data = Path(chemin).read_bytes()
    for enc in ("utf-8", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def sans_commentaires(src: str) -> str:
    """Retire commentaires { }, (* *), // et contenu des chaînes '...' (garde {$...})."""
    src = re.sub(r"\{(?!\$).*?\}", " ", src, flags=re.S)
    src = re.sub(r"\(\*.*?\*\)", " ", src, flags=re.S)
    src = re.sub(r"//[^\n]*", " ", src)
    src = re.sub(r"'(?:[^']|'')*'", "''", src)
    return src


# --------------------------------------------------------------------------
# Découpage du source
# --------------------------------------------------------------------------
def _blocs(s: str):
    """Itère sur (mot, position, profondeur avant le mot) pour begin/case/record/try/asm/end."""
    profondeur = 0
    for m in re.finditer(r"\b(begin|case|record|try|asm|end)\b", s, flags=re.I):
        mot = m.group(1).lower()
        if mot == "end":
            profondeur = max(0, profondeur - 1)
            yield mot, m, profondeur
        else:
            yield mot, m, profondeur
            profondeur += 1


def entete_sans_principal(src: str) -> str | None:
    """Source (sans commentaires) privé du programme principal : tout ce qui précède le
    dernier `begin` de profondeur 0. None si l'analyse échoue."""
    s = sans_commentaires(src)
    dernier = None
    for mot, m, prof in _blocs(s):
        if mot == "begin" and prof == 0:
            dernier = m.start()
    return None if dernier is None else s[:dernier]


def programme_principal(src: str) -> str:
    """Le programme principal (sans commentaires), ou '' si introuvable."""
    s = sans_commentaires(src)
    entete = entete_sans_principal(src)
    return s[len(entete):] if entete is not None else ""


def corps_sous_programme(src: str, nom: str) -> str | None:
    """Texte (sans commentaires) de la fonction/procédure `nom`, de l'en-tête au `end;` final."""
    s = sans_commentaires(src)
    m = re.search(rf"\b(function|procedure)\s+{re.escape(nom)}\b", s, re.I)
    if not m:
        return None
    reste = s[m.start():]
    # le corps commence au premier begin de profondeur 0 après l'en-tête
    for mot, mm, prof in _blocs(reste):
        if mot == "end" and prof == 0:
            return reste[: mm.end()]
    return reste


# --------------------------------------------------------------------------
# Compilation / exécution
# --------------------------------------------------------------------------
@dataclass
class Compilation:
    ok: bool
    executable: Path | None
    erreurs: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    journal: str = ""


def compiler(source: str, dossier: Path, nom: str = "prog") -> Compilation:
    dossier = Path(dossier)
    if NAVIGATEUR:
        from . import navigateur
        return navigateur.compiler(source, dossier, nom)
    pas = dossier / f"{nom}.pas"
    pas.write_text(source, encoding="latin-1", errors="replace")
    try:
        r = subprocess.run([FPC, "-vew", f"-FE{dossier}", str(pas)],
                           capture_output=True, text=True, timeout=60, errors="replace")
        sortie = r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return Compilation(False, None, ["timeout de compilation"], [], "")
    except FileNotFoundError:
        return Compilation(False, None, [f"compilateur introuvable : {FPC}"], [], "")
    lignes = sortie.splitlines()
    erreurs = [l for l in lignes if re.search(r"(Error|Fatal):", l)]
    warnings = [l for l in lignes if "Warning:" in l]
    exe = dossier / nom
    if not exe.exists() and (dossier / f"{nom}.exe").exists():
        exe = dossier / f"{nom}.exe"
    ok = r.returncode == 0 and exe.exists()
    # chemin temporaire retiré du journal (lisibilité)
    journal = "\n".join(l.replace(str(dossier) + os.sep, "") for l in lignes
                        if re.search(r"(Error|Fatal|Warning|Note|Hint):", l))
    return Compilation(ok, exe if ok else None, erreurs, warnings, journal)


def executer(exe: Path, entree: str, timeout: float | None = None) -> tuple[str, str]:
    """Lance `exe` avec `entree` sur stdin. Renvoie (sortie, statut) ;
    statut : 'ok', 'timeout' ou 'crash (…)'."""
    if NAVIGATEUR:
        from . import navigateur
        return navigateur.executer(exe, entree, timeout or TIMEOUT_EXEC)
    try:
        r = subprocess.run([str(exe)], input=entree, capture_output=True, text=True,
                           timeout=timeout or TIMEOUT_EXEC, errors="replace",
                           cwd=Path(exe).parent)
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        return out, "timeout"
    return r.stdout, ("ok" if r.returncode == 0 else f"crash (code {r.returncode})")


# --------------------------------------------------------------------------
# Recherche dans une sortie libre
# --------------------------------------------------------------------------
def chercher(texte: str, attendu, depuis: int = 0) -> re.Match | None:
    """Cherche `attendu` dans `texte` à partir de `depuis`.
    - int / float : nombre isolé (pas collé à d'autres chiffres) ;
    - 're:...' : expression régulière (insensible à la casse) ;
    - autre chaîne : sous-chaîne, insensible à la casse et aux accents.
    Le texte doit déjà être normalisé (normaliser())."""
    if isinstance(attendu, bool):
        attendu = str(attendu).lower()
    if isinstance(attendu, (int, float)):
        val = str(attendu) if isinstance(attendu, int) or not float(attendu).is_integer() else str(int(attendu))
        motif = rf"(?<![\d.]){re.escape(val)}(?!\d|\.\d)"
    elif isinstance(attendu, str) and attendu.startswith("re:"):
        motif = attendu[3:]
    else:
        motif = re.escape(normaliser(str(attendu)))
    return re.compile(motif, re.I | re.S).search(texte, depuis)


def chercher_dans_ordre(sortie: str, attendus: list) -> tuple[bool, str]:
    """Vérifie que chaque élément de `attendus` apparaît, dans l'ordre. Renvoie (ok, détail)."""
    txt = normaliser(sortie)
    pos = 0
    for a in attendus:
        m = chercher(txt, a, pos)
        if m is None:
            return False, f"« {a} » introuvable" + (" après les précédents" if pos else "")
        pos = m.end()
    return True, ""

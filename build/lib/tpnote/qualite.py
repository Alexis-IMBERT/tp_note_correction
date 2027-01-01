"""Indicateurs de qualité d'un source Pascal (indicatifs, ne remplacent pas la note).

- indentation(src) : part des lignes dont le retrait correspond à la structure des
  blocs (begin/end, repeat/until, case/record ... end, instruction unique après
  then/do/else, sections var/const/type).
- noms(src) : part des identifiants déclarés (variables, paramètres, champs,
  constantes, fonctions) qui semblent explicites.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

LARGEUR_TAB = 4


def masquer_commentaires(src: str) -> str:
    """Remplace commentaires et chaînes par des espaces en conservant les sauts de ligne
    (les numéros de ligne et les retraits restent donc valides)."""
    def blanc(m: re.Match) -> str:
        return re.sub(r"[^\n]", " ", m.group(0))
    motif = r"\{(?!\$).*?\}|\(\*.*?\*\)|//[^\n]*|'(?:[^'\n]|'')*'"
    return re.sub(motif, blanc, src, flags=re.S)


# --------------------------------------------------------------------------
# Indentation
# --------------------------------------------------------------------------
@dataclass
class ResultatIndentation:
    lignes_ok: int
    lignes_total: int
    unite: int                 # retrait d'un niveau détecté (en espaces)
    tabs_et_espaces: bool      # mélange tabulations / espaces dans les retraits
    ecarts: list[tuple[int, int, int]] = field(default_factory=list)  # (ligne, attendu, obtenu)

    @property
    def pourcentage(self) -> int:
        return round(100 * self.lignes_ok / self.lignes_total) if self.lignes_total else 0


SECTIONS = {"var", "const", "type"}
FIN_SECTION = SECTIONS | {"begin", "function", "procedure", "program", "uses"}
OUVRANTS = {"begin", "repeat", "case", "record", "try", "asm"}
SUITE = (",", "(", "+", "-", "*", "/", ":=", "=")  # fin de ligne => instruction qui continue


def _tete(ligne: str) -> str:
    return ligne[: len(ligne) - len(ligne.lstrip(" \t"))]


def indentation(src: str) -> ResultatIndentation:
    brutes = src.splitlines()
    code = masquer_commentaires(src).splitlines()
    lignes = [(no, len(_tete(brutes[no - 1]).expandtabs(LARGEUR_TAB)), c.strip().lower())
              for no, c in enumerate(code, 1) if c.strip()]
    tetes = {_tete(brutes[no - 1]) for no, _, _ in lignes}
    tabs_et_espaces = any("\t" in t for t in tetes) and any(" " in t for t in tetes)

    # unité de retrait : augmentation la plus fréquente entre deux lignes consécutives
    hausses = Counter(b[1] - a[1] for a, b in zip(lignes, lignes[1:]) if b[1] > a[1])
    unite = hausses.most_common(1)[0][0] if hausses else 0

    niveau = 0
    pile: list[tuple[int, int]] = []   # (niveau du end, niveau rendu après le end)
    unique = 0                         # niveaux d'instruction unique en attente (then/do/else)
    section, base_section = False, 0
    ok = total = 0
    ecarts = []
    precedente = ""
    for no, largeur, txt in lignes:
        mots = re.findall(r"[a-z_][a-z0-9_]*", txt)
        premier = mots[0] if mots else ""
        dernier = mots[-1] if mots and re.search(r"[a-z0-9_]$", txt) else ""
        continuation = bool(precedente) and (precedente.endswith(SUITE) or (
            not precedente.endswith(";")
            and re.search(r"\b(and|or|not)$", precedente) is not None))
        precedente = txt

        retour = None                  # niveau rendu par le « end » d'un begin après then/do
        if section and premier in FIN_SECTION:
            niveau, section = base_section, False

        if premier in ("end", "until"):
            attendu, niveau = pile.pop() if pile else (max(niveau - 1, 0),) * 2
            unique = 0
        elif premier == "begin" and unique:
            # « begin » aligné sur le if/while (style du cours) ou décalé d'un niveau ;
            # après le « end », on revient au niveau du if/while dans les deux cas
            candidats = (niveau + unique - 1, niveau + unique)
            attendu = min(candidats, key=lambda c: abs(c * unite - largeur))
            retour = niveau + unique - 1
            unique = 0
        elif premier == "else":
            attendu = niveau
        else:
            attendu = niveau + unique

        if not continuation:
            total += 1
            tolerance = 1 if unite >= 3 else 0
            if (unite > 0 or attendu == 0) and abs(largeur - attendu * unite) <= tolerance:
                ok += 1
            elif len(ecarts) < 10:
                ecarts.append((no, attendu * max(unite, 1), largeur))

        # effet de la ligne sur les suivantes
        ouvrants = [m for m in mots if m in OUVRANTS]
        fermants = mots.count("end") + mots.count("until") - (premier in ("end", "until"))
        if premier in SECTIONS and not pile:
            section, base_section = True, attendu
            niveau = attendu + 1
        elif ouvrants and len(ouvrants) > fermants:
            pile.append((attendu, attendu if retour is None else retour))
            niveau, unique = attendu + 1, 0
        elif dernier in ("then", "do", "else"):
            # ligne suivante : un niveau de plus que l'instruction
            # (pour « end else », l'instruction est le if, déjà rendu par le « end »)
            unique = (niveau if premier == "end" else attendu) + 1 - niveau
        elif not txt.endswith(SUITE):
            unique = 0                 # instruction terminée
    return ResultatIndentation(ok, total, unite, tabs_et_espaces, ecarts)


# --------------------------------------------------------------------------
# Noms explicites
# --------------------------------------------------------------------------
TOLERES = {"i", "j", "k", "n"}                       # compteurs, n de l'énoncé
IMPOSES: set[str] = set()   # noms imposés par le sujet : passés à noms(src, imposes=...)
GENERIQUES = {
    "tmp", "temp", "toto", "titi", "tata", "tutu", "truc", "machin", "bidule", "aux",
    "var", "val", "res", "test", "foo", "bar", "baz", "nb", "nombre", "x", "y", "z",
    "str", "ch", "chaine", "variable", "donnee", "donnees", "data", "valeur", "entier",
    "reel", "a", "b", "c", "s", "t", "v", "f", "p", "e",
}


@dataclass
class ResultatNoms:
    explicites: list[str]
    douteux: list[str]

    @property
    def pourcentage(self) -> int:
        n = len(self.explicites) + len(self.douteux)
        return round(100 * len(self.explicites) / n) if n else 0


def est_douteux(nom: str, imposes: set[str] = frozenset()) -> bool:
    n = nom.lower()
    if n in TOLERES or n in IMPOSES or n in imposes:
        return False
    return (n in GENERIQUES or len(n) == 1
            or re.fullmatch(r"[a-z]{1,2}\d*", n) is not None      # ab, x1, a2
            or re.fullmatch(r"[a-z]+\d+", n) is not None)          # var1, nombre2


def _noms_de_declarations(bloc: str) -> list[str]:
    noms = []
    for decl in bloc.split(";"):
        if ":" not in decl:
            continue
        gauche = re.sub(r"\b(var|const|out)\b", " ", decl.split(":")[0], flags=re.I)
        noms += re.findall(r"[A-Za-z_]\w*", gauche)
    return noms


def declarations(src: str) -> list[str]:
    s = masquer_commentaires(src)
    noms = []
    for m in re.finditer(r"\b(?:function|procedure)\s+([A-Za-z_]\w*)\s*(\(([^)]*)\))?", s, re.I):
        noms.append(m.group(1))
        if m.group(3):
            noms += _noms_de_declarations(m.group(3))
    fin = r"(?=\b(?:begin|function|procedure|const|type|var)\b|\Z)"
    for m in re.finditer(r"\bvar\b(.*?)" + fin, s, re.I | re.S):
        noms += _noms_de_declarations(m.group(1))
    for m in re.finditer(r"=\s*record\b(.*?)\bend\b", s, re.I | re.S):
        noms += _noms_de_declarations(m.group(1))
    for m in re.finditer(r"\bconst\b(.*?)" + fin, s, re.I | re.S):
        noms += re.findall(r"([A-Za-z_]\w*)\s*=", m.group(1))
    vus, uniques = set(), []
    for n in noms:
        if n.lower() not in vus:
            vus.add(n.lower())
            uniques.append(n)
    return uniques


def noms(src: str, imposes=()) -> ResultatNoms:
    imp = {x.lower() for x in imposes}
    tous = declarations(src)
    return ResultatNoms([n for n in tous if not est_douteux(n, imp)],
                        [n for n in tous if est_douteux(n, imp)])

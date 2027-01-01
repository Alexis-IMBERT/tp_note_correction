"""Définition d'un sujet de TP noté et exécution de ses tests.

Un sujet est un dossier `sujets/<id>/` contenant :
- `sujet.toml` : métadonnées, barème, exercices et tests déclaratifs ;
- `tests.py` (facultatif) : tests en Python pour ce que le déclaratif ne couvre pas,
  sous la forme de fonctions `tests_<id_exercice>(ctx)` qui renvoient une liste de `Test` ;
- `solutions/` : corrigés, utilisés par `tpnote sujet verifier` (tous les tests doivent passer) ;
- `tests.toml` (facultatif) : tests ajustés depuis l'interface pendant la correction. Pour chaque exercice et
  chaque type présent, sa liste REMPLACE celle de `sujet.toml` (qui n'est jamais réécrit : ses commentaires
  sont conservés).

Types de tests déclaratifs (voir `modele/sujet.toml` pour un exemple commenté) :
- `[[exercices.statique]]`  : motif regex présent/absent dans le source (sans commentaires),
  éventuellement restreint à une portée (`principal` ou `fonction:NOM`) ;
- `[[exercices.execution]]` : boîte noire, stdin -> valeurs attendues dans l'ordre sur stdout ;
- `[[exercices.unitaire]]`  : appels de fonction dans un harnais (programme principal remplacé).
"""

from __future__ import annotations

import importlib.util
import re
import tempfile
try:
    import tomllib
except ImportError:          # Python 3.10
    import tomli as tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import pascal, qualite

TYPES = ("statique", "execution", "unitaire")
PLACEHOLDER_EXEC = "tests d'exécution"      # résultat unique quand la copie ne compile pas


@dataclass
class Test:
    nom: str
    ok: bool
    detail: str = ""
    categorie: str = "execution"      # statique | execution | unitaire | autre
    remarque: str = ""                # à reporter dans les remarques (ex. variante acceptée)
    decl: bool = False                # test déclaratif (sujet.toml / tests.toml), par opposition à tests.py

    def to_dict(self) -> dict:
        return dict(nom=self.nom, ok=self.ok, detail=self.detail,
                    categorie=self.categorie, remarque=self.remarque, decl=self.decl)


@dataclass
class Exercice:
    id: str
    titre: str
    fichiers: list[str]
    motif_nom: str
    motif_contenu: str
    solutions: list[str]
    compilation: float
    qualite: float
    consignes_qualite: str
    noms_imposes: list[str]
    statique: list[dict]
    execution: list[dict]
    unitaire: list[dict]
    ajustes: list[str] = field(default_factory=list)    # types dont la liste vient de tests.toml

    def definitions(self, type_: str) -> list[dict]:
        if type_ not in TYPES:
            raise ValueError(f"type de test inconnu : {type_} (attendu {', '.join(TYPES)})")
        return getattr(self, type_)

    @property
    def total(self) -> float:
        return self.compilation + self.qualite


@dataclass
class Sujet:
    id: str
    titre: str
    dossier: Path
    description: str
    exercices: list[Exercice]
    penalite_retard: float = 0.0
    note_max: float = 20.0
    timeout: float = 2.0
    _module: object = field(default=None, repr=False)

    def exercice(self, exo_id: str) -> Exercice:
        for e in self.exercices:
            if e.id == exo_id:
                return e
        raise KeyError(f"exercice inconnu : {exo_id}")

    # ------------------------------------------------------------------
    def module_tests(self):
        if self._module is None:
            py = self.dossier / "tests.py"
            if py.exists():
                spec = importlib.util.spec_from_file_location(f"tpnote_sujet_{self.id}", py)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                self._module = mod
            else:
                self._module = False
        return self._module or None

    def identifier(self, chemin: Path, src: str) -> str | None:
        """Exercice correspondant à un fichier rendu : par le nom, puis par le contenu."""
        nom = pascal.normaliser(Path(chemin).name)
        for e in self.exercices:
            if nom in (f.lower() for f in e.fichiers):
                return e.id
        for e in self.exercices:
            if e.motif_nom and re.search(e.motif_nom, pascal.normaliser(Path(chemin).stem), re.I):
                return e.id
        s = pascal.sans_commentaires(src).lower()
        for e in self.exercices:
            if e.motif_contenu and re.search(e.motif_contenu, s, re.I):
                return e.id
        return None

    def to_dict(self) -> dict:
        return dict(id=self.id, titre=self.titre, description=self.description,
                    penalite_retard=self.penalite_retard, note_max=self.note_max,
                    exercices=[dict(id=e.id, titre=e.titre, fichiers=e.fichiers,
                                    compilation=e.compilation, qualite=e.qualite,
                                    consignes_qualite=e.consignes_qualite,
                                    tests=dict(statique=[t["nom"] for t in e.statique],
                                               execution=[t["nom"] for t in e.execution],
                                               unitaire=[t["nom"] for t in e.unitaire]),
                                    definitions={t: e.definitions(t) for t in TYPES},
                                    ajustes=e.ajustes,
                                    tests_python=bool(self.module_tests() and hasattr(
                                        self.module_tests(), f"tests_{e.id}")))
                               for e in self.exercices])


def charger_sujet(dossier: Path) -> Sujet:
    dossier = Path(dossier)
    with open(dossier / "sujet.toml", "rb") as f:
        d = tomllib.load(f)
    bareme = d.get("bareme", {})
    exos = []
    for e in d.get("exercices", []):
        b = {**bareme, **e.get("bareme", {})}
        sol = e.get("solution", [])
        exos.append(Exercice(
            id=e["id"], titre=e.get("titre", e["id"]),
            fichiers=e.get("fichiers", [f"{e['id']}.pas"]),
            motif_nom=e.get("motif_nom", ""), motif_contenu=e.get("motif_contenu", ""),
            solutions=[sol] if isinstance(sol, str) else list(sol),
            compilation=float(b.get("compilation", 2)), qualite=float(b.get("qualite", 8)),
            consignes_qualite=e.get("consignes_qualite", "").strip(),
            noms_imposes=e.get("noms_imposes", []),
            statique=e.get("statique", []), execution=e.get("execution", []),
            unitaire=e.get("unitaire", []),
        ))
    ajuste = lire_tests_ajustes(dossier)
    for x in exos:
        for t in TYPES:
            if t in ajuste.get(x.id, {}):
                setattr(x, t, ajuste[x.id][t])
                x.ajustes.append(t)
    return Sujet(id=d.get("id", dossier.name), titre=d.get("titre", dossier.name),
                 dossier=dossier, description=d.get("description", "").strip(),
                 exercices=exos, penalite_retard=float(bareme.get("penalite_retard", 0)),
                 note_max=float(d.get("note_max", sum(x.total for x in exos) or 20)),
                 timeout=float(d.get("timeout", 2)))


# --------------------------------------------------------------------------
# Tests ajustés depuis l'interface (tests.toml)
# --------------------------------------------------------------------------
ENTETE_AJUSTES = """# Tests ajustés depuis l'interface tpnote pendant la correction (fichier réécrit à chaque modification).
# Pour chaque exercice et chaque type présent ici, la liste REMPLACE celle de sujet.toml.
# Supprimer ce fichier (ou une de ses sections) revient aux tests de sujet.toml.
"""


def lire_tests_ajustes(dossier: Path) -> dict:
    p = Path(dossier) / "tests.toml"
    if not p.exists():
        return {}
    with open(p, "rb") as f:
        return tomllib.load(f)


def _toml(v) -> str:
    """Valeur TOML (chaînes JSON compatibles avec les chaînes TOML de base)."""
    import json
    import math
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if not math.isfinite(v):
            raise ValueError("valeur non finie interdite")
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_toml(x) for x in v) + "]"
    raise ValueError(f"valeur non prise en charge : {v!r}")


def ecrire_tests_ajustes(dossier: Path, donnees: dict) -> None:
    lignes = [ENTETE_AJUSTES]
    for exo in sorted(donnees):
        vides = [t for t in TYPES if t in donnees[exo] and not donnees[exo][t]]
        if vides:                             # listes vides : tableaux explicites, sous un seul en-tête [exo]
            lignes += [f"[{_toml(exo)}]"] + [f"{t} = []" for t in vides] + [""]
        for type_ in TYPES:
            for t in donnees[exo].get(type_, []):
                lignes.append(f"[[{_toml(exo)}.{type_}]]")      # clé entre guillemets : id quelconque
                lignes += [f"{k} = {_toml(v)}" for k, v in t.items()]
                lignes.append("")
    texte = "\n".join(lignes) + "\n"
    relu = tomllib.loads(texte)               # garde-fou : le fichier doit se relire à l'identique
    if {e: {t: relu.get(e, {}).get(t) for t in donnees[e]} for e in donnees} != donnees:
        raise ValueError("écriture de tests.toml incohérente")
    tmp = Path(dossier) / "tests.toml.tmp"
    tmp.write_text(texte, encoding="utf-8")
    tmp.replace(Path(dossier) / "tests.toml")


CHAMPS = {
    "statique": {"nom": str, "motif": str, "portee": str, "attendu": bool, "si_echec": str},
    "execution": {"nom": str, "entree": list, "attendus": list, "regex": str, "absents": list},
    "unitaire": {"nom": str, "fonction": str, "expression": str, "plage": list, "valeurs": list,
                 "attendus": list, "attendu_py": str, "preambule": str},
}
OBLIGATOIRES = {"statique": ("nom", "motif"), "execution": ("nom",), "unitaire": ("nom", "expression")}


def valider_test(type_: str, t: dict) -> dict:
    """Contrôle et normalise un test déclaratif saisi dans l'interface (champs vides retirés)."""
    if type_ not in CHAMPS:
        raise ValueError(f"type de test inconnu : {type_}")
    propre = {}
    for k, v in t.items():
        if v is None or v == "" or v == []:
            continue
        if k not in CHAMPS[type_]:
            raise ValueError(f"champ inconnu pour un test {type_} : {k}")
        attendu = CHAMPS[type_][k]
        if attendu is float and isinstance(v, int):
            v = float(v)
        if not isinstance(v, attendu) or (attendu is int and isinstance(v, bool)):
            raise ValueError(f"{k} : type {attendu.__name__} attendu")
        if isinstance(v, list) and not all(isinstance(x, (str, int, float)) and not isinstance(x, bool)
                                           for x in v):
            raise ValueError(f"{k} : liste de textes ou de nombres attendue")
        propre[k] = v.strip() if k == "nom" else v
    for k in OBLIGATOIRES[type_]:
        if not propre.get(k):
            raise ValueError(f"champ obligatoire : {k}")
    for k in ("motif", "regex"):
        if k in propre:
            try:
                re.compile(propre[k])
            except re.error as e:
                raise ValueError(f"{k} : expression régulière invalide ({e})") from None
    if type_ == "statique" and "portee" in propre:
        p = propre["portee"]
        if p not in ("tout", "principal") and not re.fullmatch(r"fonction:\w+", p):
            raise ValueError("portee : « tout », « principal » ou « fonction:NOM »")
    if type_ == "execution":
        propre["entree"] = [str(x) for x in propre.get("entree", [])]
        if not propre.get("attendus") and "regex" not in propre and not propre.get("absents"):
            raise ValueError("indiquer au moins une valeur attendue, une regex ou une valeur interdite")
    if type_ == "unitaire":
        if "plage" in propre and "valeurs" in propre:
            raise ValueError("plage OU valeurs, pas les deux")
        if "plage" in propre:
            a = propre["plage"]
            if len(a) != 2 or not all(isinstance(x, int) for x in a) or a[0] > a[1] or a[1] - a[0] > 1000:
                raise ValueError("plage : deux entiers [a, b] avec a ≤ b (1001 valeurs au plus)")
        if ("attendus" in propre) == ("attendu_py" in propre):
            raise ValueError("attendus OU attendu_py (expression Python en v), un des deux")
        if "attendus" in propre and len(propre["attendus"]) != len(_valeurs(propre)):
            raise ValueError(f"attendus : {len(_valeurs(propre))} valeur(s) attendue(s), "
                             f"{len(propre['attendus'])} donnée(s)")
        if "{v}" not in propre["expression"] and ("plage" in propre or "valeurs" in propre):
            raise ValueError("expression : utiliser {v} pour la valeur testée")
    return propre


def lister_sujets(racine: Path) -> list[Sujet]:
    base = Path(racine) / "sujets"
    if not base.exists():
        return []
    return [charger_sujet(p) for p in sorted(base.iterdir()) if (p / "sujet.toml").exists()]


# --------------------------------------------------------------------------
# Contexte passé aux tests Python d'un sujet
# --------------------------------------------------------------------------
class Contexte:
    """Ce qu'un test Python reçoit pour une copie donnée.

    Attributs : source (texte brut), code (sans commentaires), compile_ok, exercice.
    Méthodes : executer(entree) -> (sortie, statut) ; harnais(instructions) -> (sortie, statut|None, erreur) ;
    principal(), fonction(nom), chercher_dans_ordre(sortie, attendus), normaliser(texte).
    """

    def __init__(self, source: str, exercice: Exercice, dossier: Path, executable: Path | None,
                 timeout: float):
        self.source = source
        self.code = pascal.sans_commentaires(source)
        self.exercice = exercice
        self.dossier = dossier
        self.executable = executable
        self.compile_ok = executable is not None
        self.timeout = timeout
        self._n = 0
        # raccourcis
        self.normaliser = pascal.normaliser
        self.chercher = pascal.chercher
        self.chercher_dans_ordre = pascal.chercher_dans_ordre

    def executer(self, entree: str | list) -> tuple[str, str]:
        if not self.compile_ok:
            return "", "non compilé"
        if isinstance(entree, (list, tuple)):
            entree = "\n".join(map(str, entree)) + "\n"
        return pascal.executer(self.executable, entree, self.timeout)

    def harnais(self, instructions: str, entree: str = "") -> tuple[str, str | None, str]:
        """Compile le source avec le programme principal remplacé par `instructions`
        (sans begin/end) et l'exécute. Renvoie (sortie, statut, erreur de compilation)."""
        entete = pascal.entete_sans_principal(self.source)
        if entete is None:
            return "", None, "découpage du programme principal impossible"
        self._n += 1
        comp = pascal.compiler(entete + "\nbegin\n" + instructions + "\nend.\n",
                               self.dossier, f"harnais{self._n}")
        if not comp.ok:
            return "", None, " | ".join(comp.erreurs[:2]) or "harnais non compilable"
        out, statut = pascal.executer(comp.executable, entree, self.timeout)
        return out, statut, ""

    def principal(self) -> str:
        return pascal.programme_principal(self.source)

    def fonction(self, nom: str) -> str | None:
        return pascal.corps_sous_programme(self.source, nom)


# --------------------------------------------------------------------------
# Tests déclaratifs
# --------------------------------------------------------------------------
def _portee(ctx: Contexte, portee: str | None) -> str | None:
    if not portee or portee == "tout":
        return ctx.code
    if portee == "principal":
        return ctx.principal()
    if portee.startswith("fonction:"):
        return ctx.fonction(portee.split(":", 1)[1])
    raise ValueError(f"portée inconnue : {portee}")


def test_statique(ctx: Contexte, t: dict) -> Test:
    texte = _portee(ctx, t.get("portee"))
    if texte is None:
        return Test(t["nom"], False, f"{t['portee'].split(':', 1)[1]} absente", "statique", decl=True)
    trouve = re.search(t["motif"], texte, re.I | re.S) is not None
    attendu = t.get("attendu", True)
    return Test(t["nom"], trouve == attendu,
                "" if trouve == attendu else t.get("si_echec", "motif absent" if attendu else "motif présent"),
                "statique", decl=True)


def test_execution(ctx: Contexte, t: dict) -> Test:
    if not ctx.compile_ok:
        return Test(t["nom"], False, "non compilé", "execution", decl=True)
    entree = t.get("entree", [])
    out, statut = ctx.executer(entree if isinstance(entree, list) else str(entree))
    if statut != "ok":
        return Test(t["nom"], False, f"{statut} ; sortie : {out[-200:]!r}", "execution", decl=True)
    attendus = t.get("attendus", [])
    if "regex" in t:
        attendus = attendus + [f"re:{t['regex']}"]
    ok, detail = pascal.chercher_dans_ordre(out, attendus)
    absents = [a for a in t.get("absents", []) if pascal.chercher(pascal.normaliser(out), a)]
    if ok and absents:
        ok, detail = False, f"présent alors qu'interdit : {absents}"
    if not ok:
        detail += f" ; attendu {attendus} ; sortie : {out[-250:]!r}"
    return Test(t["nom"], ok, detail, "execution", decl=True)


def _valeurs(t: dict) -> list:
    if "valeurs" in t:
        return list(t["valeurs"])
    if "plage" in t:
        a, b = t["plage"]
        return list(range(a, b + 1))
    return [None]


def _attendu(t: dict, v, i: int):
    if "attendus" in t:
        return t["attendus"][i]
    # expression Python évaluée avec la variable `v` (ex. "v*(v+1)*(2*v+1)//6")
    return eval(t["attendu_py"], {"__builtins__": {"abs": abs, "round": round, "min": min,
                                                    "max": max, "sum": sum, "range": range,
                                                    "len": len, "int": int, "str": str}}, {"v": v})


def test_unitaire(ctx: Contexte, t: dict) -> Test:
    """Appelle `expression` (avec {v} remplacé par chaque valeur) dans un harnais :
    une ligne `writeln(expression)` par valeur, comparée à la valeur attendue."""
    fct = t.get("fonction")
    if fct and ctx.fonction(fct) is None:
        return Test(t["nom"], False, f"fonction {fct} absente ou mal nommée", "unitaire", decl=True)
    valeurs = _valeurs(t)
    exprs = [t["expression"].replace("{v}", str(v)) for v in valeurs]
    instr = "".join(f"  writeln({e});\n" for e in exprs)
    out, statut, err = ctx.harnais(t.get("preambule", "") + "\n" + instr)
    if err:
        return Test(t["nom"], False, f"harnais non compilable : {err}", "unitaire", decl=True)
    if statut != "ok":
        return Test(t["nom"], False, f"{statut}", "unitaire", decl=True)
    lignes = [l.strip() for l in out.splitlines() if l.strip()]
    faux = []
    for i, (v, e) in enumerate(zip(valeurs, exprs)):
        att = _attendu(t, v, i)
        obt = lignes[i] if i < len(lignes) else "(rien)"
        if pascal.normaliser(obt) != pascal.normaliser(_format(att)):
            faux.append(f"{e} = {obt} (attendu {_format(att)})")
    ok = not faux
    return Test(t["nom"], ok, "" if ok else f"{len(faux)}/{len(valeurs)} faux : " + " ; ".join(faux[:3]),
                "unitaire", decl=True)


def _format(x) -> str:
    if isinstance(x, bool):
        return "TRUE" if x else "FALSE"
    return str(x)


# --------------------------------------------------------------------------
# Évaluation d'un fichier rendu
# --------------------------------------------------------------------------
@dataclass
class ResultatFichier:
    fichier: str
    exo: str | None
    compile_ok: bool = False
    journal_compilation: str = ""
    tests: list[Test] = field(default_factory=list)
    qualite: dict = field(default_factory=dict)

    @property
    def nb_ok(self) -> int:
        return sum(t.ok for t in self.tests)


def evaluer_source(sujet: Sujet, exo_id: str | None, src: str, nom_fichier: str) -> ResultatFichier:
    res = ResultatFichier(nom_fichier, exo_id)
    exo = sujet.exercice(exo_id) if exo_id else None
    ind = qualite.indentation(src)
    nms = qualite.noms(src, exo.noms_imposes if exo else ())
    res.qualite = dict(indentation_pct=ind.pourcentage, indentation_unite=ind.unite,
                       tabs_et_espaces=ind.tabs_et_espaces,
                       indentation_ecarts=[list(e) for e in ind.ecarts],
                       noms_pct=nms.pourcentage, noms_douteux=nms.douteux)
    with tempfile.TemporaryDirectory(prefix="tpnote_") as tmp:
        tmp = Path(tmp)
        comp = pascal.compiler(src, tmp)
        res.compile_ok = comp.ok
        res.journal_compilation = comp.journal
        if exo is None:
            return res
        ctx = Contexte(src, exo, tmp, comp.executable, sujet.timeout)
        tests: list[Test] = []
        tests += [test_statique(ctx, t) for t in exo.statique]
        if comp.ok:
            tests += [test_execution(ctx, t) for t in exo.execution]
        elif exo.execution:
            tests.append(Test(PLACEHOLDER_EXEC, False, "non compilé", "execution", decl=True))
        tests += [test_unitaire(ctx, t) for t in exo.unitaire]
        mod = sujet.module_tests()
        f = getattr(mod, f"tests_{exo.id}", None) if mod else None
        if f is not None:
            try:
                tests += list(f(ctx))
            except Exception as e:  # un test Python bogué ne doit pas tout arrêter
                tests.append(Test(f"tests_{exo.id} (Python)", False, f"erreur du test : {e!r}", "autre"))
        res.tests = tests
    return res


def evaluer_tests(sujet: Sujet, exo_id: str, src: str, a_lancer: list[tuple[str, dict]]) -> list[Test]:
    """Lance seulement les tests déclaratifs donnés ((type, définition)) sur une source ; la compilation
    n'est refaite que si un test d'exécution en a besoin."""
    exo = sujet.exercice(exo_id)
    with tempfile.TemporaryDirectory(prefix="tpnote_") as tmp:
        tmp = Path(tmp)
        exe = None
        if any(ty == "execution" for ty, _ in a_lancer):
            comp = pascal.compiler(src, tmp)
            exe = comp.executable if comp.ok else None
        ctx = Contexte(src, exo, tmp, exe, sujet.timeout)
        fn = {"statique": test_statique, "execution": test_execution, "unitaire": test_unitaire}
        return [fn[ty](ctx, t) for ty, t in a_lancer]

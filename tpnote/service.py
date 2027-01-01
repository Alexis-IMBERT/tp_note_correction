"""Fonctions de haut niveau, partagées par la CLI, l'interface web et le serveur MCP."""

from __future__ import annotations

import csv
import io
import re
import shutil
import unicodedata
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from . import pascal
from .donnees import Base, maintenant
from .sujet import Sujet, charger_sujet, evaluer_source, lister_sujets

MODELE = Path(__file__).parent / "modele"


# --------------------------------------------------------------------------
# Outils sur les noms et les fichiers rendus
# --------------------------------------------------------------------------
def separer_nom(nom_complet: str) -> tuple[str, str]:
    """« Prénom NOM » (format Moodle) -> (NOM, Prénom) : les derniers mots en majuscules sont le nom."""
    mots = nom_complet.split()
    i = len(mots)
    while i > 1 and (mots[i - 1] in ("-", "--") or (mots[i - 1].upper() == mots[i - 1]
                                                   and re.search(r"[A-ZÀ-Ý]", mots[i - 1]))):
        i -= 1
    return " ".join(mots[i:]), " ".join(mots[:i])


def cle_nom(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return " ".join(sorted(re.findall(r"[a-z]+", s)))


def nom_etudiant(dossier: Path) -> str:
    """« Prénom NOM_123456_assignsubmission_file » -> « Prénom NOM »."""
    return re.split(r"_\d+_assign", dossier.name)[0].split("_")[0].strip()


def est_source_pascal(p: Path) -> bool:
    """.pas (toute casse), ou fichier sans extension contenant du Pascal (pas un exécutable)."""
    if not p.is_file() or "__MACOSX" in p.parts or p.name.startswith("._"):
        return False
    if p.suffix.lower() in (".pas", ".pp", ".lpr"):
        return True
    if p.suffix:
        return False
    data = p.read_bytes()[:20000]
    return b"\0" not in data and re.search(rb"(?i)\bprogram\b|\bbegin\b", data) is not None


def _extraire(archive: Path, dest: Path) -> None:
    """Décompresse `archive` dans `dest` en ignorant les entrées qui sortiraient de `dest` (« ../ »)."""
    base = dest.resolve()
    with zipfile.ZipFile(archive) as f:
        for m in f.infolist():
            if not (dest / m.filename).resolve().is_relative_to(base):
                continue
            f.extract(m, dest)


def extraire_zips(dossier: Path) -> None:
    """Décompresse récursivement les .zip d'un dossier (à côté, dans <nom>_zip/)."""
    for z in list(dossier.rglob("*")):
        if z.is_file() and z.suffix.lower() == ".zip":
            dest = z.with_name(z.stem + "_zip")
            if dest.exists():
                continue
            try:
                _extraire(z, dest)
            except zipfile.BadZipFile:
                continue
            extraire_zips(dest)


def _fmt(x) -> str:
    return "" if x is None else f"{x:g}".replace(".", ",")


# --------------------------------------------------------------------------
class Atelier:
    """Dossier de travail : sujets/, depots/<sujet>/<groupe>/, tpnote.db."""

    def __init__(self, racine: Path | str):
        self.racine = Path(racine).expanduser().resolve()
        (self.racine / "sujets").mkdir(parents=True, exist_ok=True)
        (self.racine / "depots").mkdir(exist_ok=True)
        self.base = Base(self.racine / "tpnote.db")

    # ---------------------------------------------------------------- sujets
    def sujets(self) -> list[Sujet]:
        return lister_sujets(self.racine)

    def sujet(self, sujet_id: str) -> Sujet:
        d = self.racine / "sujets" / sujet_id
        if not (d / "sujet.toml").exists():
            raise KeyError(f"sujet inconnu : {sujet_id} (attendu {d}/sujet.toml)")
        return charger_sujet(d)

    def nouveau_sujet(self, sujet_id: str, titre: str = "", exercices: int = 2) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", sujet_id):
            raise ValueError("identifiant de sujet : lettres, chiffres, - _ . uniquement")
        d = self.racine / "sujets" / sujet_id
        if d.exists():
            raise FileExistsError(f"le sujet {sujet_id} existe déjà")
        (d / "solutions").mkdir(parents=True)
        modele = (MODELE / "sujet.toml").read_text(encoding="utf-8")
        bloc_exo = modele.split("# --- EXERCICE ---")[1]
        tete = modele.split("# --- EXERCICE ---")[0]
        txt = tete.replace("@ID@", sujet_id).replace("@TITRE@", titre or sujet_id)
        for k in range(1, exercices + 1):
            txt += bloc_exo.replace("@N@", str(k))
            (d / "solutions" / f"exo{k}.pas").write_text(
                f"program exo{k};\n\nbegin\n  { '{' } solution de référence { '}' }\nend.\n", encoding="utf-8")
        (d / "sujet.toml").write_text(txt, encoding="utf-8")
        shutil.copy(MODELE / "tests.py", d / "tests.py")
        return d

    def sujet_rapide(self, titre: str, exercices: list[dict] | int = 2, sujet_id: str | None = None) -> str:
        """Sujet minimal, sans tests ni solutions, pour corriger un dépôt tout de suite (compilation,
        commentaires, notes). `exercices` : nombre, ou liste de {titre, mots_cles} ; les mots-clés
        (séparés par des virgules) servent à reconnaître l'exercice dans le code quand le nom du fichier
        ne contient pas « exo1 », « ex2 »… Renvoie l'identifiant (réutilisé s'il existe déjà)."""
        import json as _json
        titre = (titre or "").strip() or "TP noté"
        if sujet_id is None:
            sujet_id = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", titre).encode("ascii", "ignore")
                              .decode().lower()).strip("-") or "tp-note"
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", sujet_id):
            raise ValueError("identifiant de sujet : lettres, chiffres, - _ . uniquement")
        d = self.racine / "sujets" / sujet_id
        if (d / "sujet.toml").exists():
            return sujet_id
        if isinstance(exercices, int):
            exercices = [{} for _ in range(exercices)]
        if not 1 <= len(exercices) <= 9:
            raise ValueError("entre 1 et 9 exercices")
        q = lambda s: _json.dumps(s, ensure_ascii=False)          # chaîne TOML valide
        lignes = [f"# Sujet minimal créé par tpnote (sans tests) : ajouter des tests plus tard si besoin.",
                  f"id = {q(sujet_id)}", f"titre = {q(titre)}", 'description = ""', "timeout = 2", "",
                  "[bareme]", "compilation = 2", "qualite = 8", "penalite_retard = 0.5", ""]
        for k, x in enumerate(exercices, 1):
            mots = [re.escape(m.strip().lower()) for m in str(x.get("mots_cles") or "").split(",") if m.strip()]
            lignes += ["[[exercices]]", f'id = "exo{k}"', f"titre = {q((x.get('titre') or '').strip() or f'Exercice {k}')}",
                       "fichiers = []",
                       f"motif_nom = {q(rf'(exo|ex|exercice|exercise)[ _-]?{k}(?!\d)')}",
                       f"motif_contenu = {q('|'.join(mots))}", ""]
        d.mkdir(parents=True)
        (d / "sujet.toml").write_text("\n".join(lignes), encoding="utf-8")
        self.sujet(sujet_id)                                          # vérifie que le fichier se relit
        return sujet_id

    def verifier_sujet(self, sujet_id: str) -> dict:
        """Lance les tests sur les solutions de référence : ils doivent tous passer."""
        s = self.sujet(sujet_id)
        out = {"sujet": s.id, "ok": True, "exercices": []}
        for e in s.exercices:
            for sol in e.solutions or []:
                p = s.dossier / sol
                if not p.exists():
                    out["exercices"].append(dict(exo=e.id, solution=sol, erreur="fichier absent"))
                    out["ok"] = False
                    continue
                src = pascal.lire_source(p)
                r = evaluer_source(s, e.id, src, p.name)
                ident = s.identifier(p, src)
                ok = r.compile_ok and all(t.ok for t in r.tests)
                out["ok"] &= ok
                out["exercices"].append(dict(
                    exo=e.id, solution=sol, compile=r.compile_ok, identifie_comme=ident,
                    tests=f"{r.nb_ok}/{len(r.tests)}", journal=r.journal_compilation,
                    echecs=[t.to_dict() for t in r.tests if not t.ok]))
            if not e.solutions:
                out["exercices"].append(dict(exo=e.id, erreur="aucune solution déclarée"))
        return out

    # --------------------------------------------------------------- groupes
    def groupes(self, sujet_id: str | None = None) -> list[dict]:
        if sujet_id:
            return self.base.q("SELECT * FROM groupes WHERE sujet=? ORDER BY nom", (sujet_id,))
        return self.base.q("SELECT * FROM groupes ORDER BY sujet, nom")

    def _groupe(self, sujet_id: str, groupe: str) -> dict:
        g = self.base.groupe(sujet_id, groupe)
        if not g:
            raise KeyError(f"groupe inconnu : {sujet_id}/{groupe}")
        return g

    def importer_groupe(self, sujet_id: str, groupe: str, source: str | Path) -> dict:
        """Copie un dépôt Moodle (dossier ou .zip : un sous-dossier par étudiant) dans
        depots/<sujet>/<groupe>/ et enregistre les étudiants."""
        self.sujet(sujet_id)
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", groupe):
            raise ValueError("nom de groupe : lettres, chiffres, - _ . uniquement")
        source = Path(source).expanduser()
        if not source.exists():
            raise FileNotFoundError(source)
        dest = self.racine / "depots" / sujet_id / groupe
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        if source.is_file() and source.suffix.lower() == ".zip":
            _extraire(source, dest)
        else:
            shutil.copytree(source, dest, dirs_exist_ok=True)
        # un dossier unique qui englobe tout (zip Moodle) : on descend
        racine = dest
        while True:
            enfants = [p for p in racine.iterdir() if not p.name.startswith((".", "__MACOSX"))]
            if len(enfants) == 1 and enfants[0].is_dir() and not re.search(r"_\d+_assign", enfants[0].name):
                racine = enfants[0]
            else:
                break
        gid = self.base.creer_groupe(sujet_id, groupe, str(source))
        n = 0
        for d in sorted(p for p in racine.iterdir() if p.is_dir() and not p.name.startswith((".", "__MACOSX"))):
            extraire_zips(d)
            nc = nom_etudiant(d)
            nom, prenom = separer_nom(nc)
            self.base.etudiant_id(gid, nc, nom, prenom, str(d.relative_to(self.racine)))
            n += 1
        return dict(sujet=sujet_id, groupe=groupe, etudiants=n, dossier=str(dest))

    def corriger_groupe(self, sujet_id: str, groupe: str, etudiants: list[int] | None = None,
                        progression: Callable[[int, int, str], None] | None = None,
                        paralleles: int = 4) -> dict:
        """Compile et teste toutes les copies du groupe (ou les étudiants donnés)."""
        if not pascal.fpc_disponible():
            raise RuntimeError(f"compilateur introuvable : {pascal.FPC} (installer fpc ou définir TPNOTE_FPC)")
        s = self.sujet(sujet_id)
        g = self._groupe(sujet_id, groupe)
        etus = self.base.q("SELECT * FROM etudiants WHERE groupe_id=? ORDER BY nom, prenom", (g["id"],))
        if etudiants:
            etus = [e for e in etus if e["id"] in set(etudiants)]
        fait = [0]

        def un(e: dict) -> None:
            self._corriger_etudiant(s, e)
            fait[0] += 1
            if progression:
                progression(fait[0], len(etus), e["nom_complet"])

        if pascal.NAVIGATEUR:               # pas de threads dans le navigateur
            for e in etus:
                un(e)
        else:
            with ThreadPoolExecutor(max_workers=max(1, paralleles)) as ex:
                list(ex.map(un, etus))
        self.base.x("UPDATE groupes SET corrige_le=? WHERE id=?", (maintenant(), g["id"]))
        return dict(sujet=sujet_id, groupe=groupe, corriges=len(etus))

    def _corriger_etudiant(self, s: Sujet, e: dict) -> None:
        dossier = self.racine / e["dossier"]
        fichiers = sorted(p for p in dossier.rglob("*") if est_source_pascal(p)) if dossier.exists() else []
        res = []
        attendus = {f.lower() for x in s.exercices for f in x.fichiers}
        remarques = []
        for p in fichiers:
            src = pascal.lire_source(p)
            exo = s.identifier(p, src)
            r = evaluer_source(s, exo, src, p.name)
            rel = str(p.relative_to(dossier))
            res.append(dict(chemin=rel, exo=exo, retenu=False, compile_ok=r.compile_ok,
                            journal=r.journal_compilation, tests=[t.to_dict() for t in r.tests],
                            qualite=r.qualite, source=src, _score=(r.nb_ok, r.compile_ok)))
            if not p.suffix:
                remarques.append(f"{p.name} : fichier sans extension")
            elif attendus and p.name.lower() not in attendus:
                remarques.append(f"{p.name} : nom non conforme (attendu {' / '.join(sorted(attendus))})")
        # élimination : un seul fichier non reconnu et un seul exercice sans fichier -> on les associe
        inconnus = [f for f in res if f["exo"] is None]
        sans = [x for x in s.exercices if not any(f["exo"] == x.id for f in res)]
        if len(inconnus) == 1 and len(sans) == 1:
            f = inconnus[0]
            r = evaluer_source(s, sans[0].id, f["source"], Path(f["chemin"]).name)
            f.update(exo=sans[0].id, compile_ok=r.compile_ok, journal=r.journal_compilation,
                     tests=[t.to_dict() for t in r.tests], qualite=r.qualite, _score=(r.nb_ok, r.compile_ok))
            remarques.append(f"{Path(f['chemin']).name} : rattaché à {sans[0].id} par élimination")
        for f in res:
            if f["exo"] is None:
                remarques.append(f"{Path(f['chemin']).name} : exercice non identifié")
        for x in s.exercices:
            candidats = [f for f in res if f["exo"] == x.id]
            if not candidats:
                if fichiers:
                    remarques.append(f"{x.id} : aucun fichier rendu")
                continue
            best = max(candidats, key=lambda f: f["_score"])
            best["retenu"] = True
            if len(candidats) > 1:
                remarques.append(f"{x.id} : plusieurs fichiers, retenu {best['chemin']}")
            remarques += sorted({t["remarque"] for t in best["tests"] if t["remarque"]})
        if not fichiers:
            remarques.append("aucun fichier Pascal rendu")
        uniques = list(dict.fromkeys(remarques))
        uniques = [r for r in uniques if not any(o != r and o.startswith(r) for o in uniques)]  # garde la plus précise
        self.base.remplacer_fichiers(e["id"], res, " | ".join(uniques))

    # --------------------------------------------------------------- lecture
    def _note_exo(self, x, fichier: dict | None, ev: dict | None) -> dict:
        auto_compil = (x.compilation if fichier and fichier["compile_ok"] else 0.0)
        compil = ev["compilation"] if ev and ev["compilation"] is not None else auto_compil
        qual = ev["qualite"] if ev else None
        if fichier is None and qual is None:
            qual = 0.0                                   # exercice non rendu
        tests = fichier["tests"] if fichier else []
        return dict(
            fichier=fichier["chemin"] if fichier else None,
            compile=bool(fichier and fichier["compile_ok"]),
            tests_ok=sum(t["ok"] for t in tests), tests_total=len(tests),
            tests_echoues=[t["nom"] for t in tests if not t["ok"]],
            compilation=compil, compilation_auto=ev is None or ev["compilation"] is None,
            qualite=qual, commentaire=ev["commentaire"] if ev else "",
            auteur=ev["auteur"] if ev else "", valide=bool(ev and ev["valide"]),
            note=None if qual is None else compil + qual, max=x.total,
            indentation_pct=fichier["qualite"].get("indentation_pct") if fichier else None,
            noms_pct=fichier["qualite"].get("noms_pct") if fichier else None,
        )

    def _fichiers(self, etudiant_id: int) -> list[dict]:
        import json
        fs = self.base.q("SELECT * FROM fichiers WHERE etudiant_id=? ORDER BY chemin", (etudiant_id,))
        for f in fs:
            f["tests"], f["qualite"] = json.loads(f["tests"]), json.loads(f["qualite"])
        return fs

    def _ligne(self, s: Sujet, e: dict) -> dict:
        fs = self._fichiers(e["id"])
        exos = {}
        for x in s.exercices:
            f = next((f for f in fs if f["exo"] == x.id and f["retenu"]), None)
            exos[x.id] = self._note_exo(x, f, self.base.evaluation(e["id"], x.id))
        complet = all(v["note"] is not None for v in exos.values())
        total = sum(v["compilation"] + (v["qualite"] or 0) for v in exos.values()) - (e["penalite"] or 0)
        total = max(0.0, min(s.note_max, total))
        return dict(id=e["id"], nom=e["nom"], prenom=e["prenom"], nom_complet=e["nom_complet"],
                    exos=exos, penalite=e["penalite"], remarques=e["remarques"],
                    remarques_auto=e["remarques_auto"], corrige=bool(fs) or bool(e["remarques_auto"]),
                    note=round(total, 2) if complet else None, note_partielle=round(total, 2),
                    note_max=s.note_max, valide=all(v["valide"] for v in exos.values()))

    def tableau_groupe(self, sujet_id: str, groupe: str) -> dict:
        s = self.sujet(sujet_id)
        g = self._groupe(sujet_id, groupe)
        etus = self.base.q("SELECT * FROM etudiants WHERE groupe_id=? ORDER BY nom, prenom", (g["id"],))
        lignes = [self._ligne(s, e) for e in etus]
        notes = [l["note"] for l in lignes if l["note"] is not None]
        stats = {}
        if notes:
            import statistics as st
            stats = dict(n=len(notes), moyenne=round(st.mean(notes), 2), mediane=round(st.median(notes), 2),
                         ecart_type=round(st.stdev(notes), 2) if len(notes) > 1 else 0.0,
                         min=min(notes), max=max(notes))
        return dict(sujet=s.to_dict(), groupe=g, etudiants=lignes, stats=stats)

    def _etudiant_brut(self, etudiant_id: int) -> tuple[dict, dict, Sujet]:
        r = self.base.q("SELECT e.*, g.sujet, g.nom AS groupe FROM etudiants e JOIN groupes g ON g.id=e.groupe_id"
                        " WHERE e.id=?", (etudiant_id,))
        if not r:
            raise KeyError(f"étudiant inconnu : {etudiant_id}")
        e = r[0]
        return e, self._ligne(self.sujet(e["sujet"]), e), self.sujet(e["sujet"])

    def etudiant(self, etudiant_id: int) -> dict:
        e, ligne, s = self._etudiant_brut(etudiant_id)
        return dict(**ligne, sujet=e["sujet"], groupe=e["groupe"], dossier=e["dossier"],
                    fichiers=self._fichiers(etudiant_id),
                    bareme={x.id: dict(compilation=x.compilation, qualite=x.qualite,
                                       consignes_qualite=x.consignes_qualite, titre=x.titre)
                            for x in s.exercices})

    def chercher_etudiant(self, sujet_id: str, groupe: str, motif: str) -> list[dict]:
        g = self._groupe(sujet_id, groupe)
        k = cle_nom(motif).split()
        return [dict(id=e["id"], nom_complet=e["nom_complet"]) for e in
                self.base.q("SELECT * FROM etudiants WHERE groupe_id=?", (g["id"],))
                if all(w in cle_nom(e["nom_complet"]).split() or any(x.startswith(w) for x in cle_nom(e["nom_complet"]).split()) for w in k)]

    # ------------------------------------------------------------- écriture
    def evaluer(self, etudiant_id: int, exo: str, auteur: str = "humain", **champs) -> dict:
        e, _, s = self._etudiant_brut(etudiant_id)
        x = s.exercice(exo)
        if champs.get("qualite") is not None and not 0 <= float(champs["qualite"]) <= x.qualite:
            raise ValueError(f"qualité hors barème (0..{x.qualite:g})")
        if champs.get("compilation") not in (None, "auto") and not 0 <= float(champs["compilation"]) <= x.compilation:
            raise ValueError(f"compilation hors barème (0..{x.compilation:g})")
        champs = {k: v for k, v in champs.items() if v is not None}
        if champs.get("compilation") == "auto":          # retour à la valeur automatique
            champs["compilation"] = None
        self.base.ecrire_evaluation(etudiant_id, exo, auteur, **champs)
        return self.etudiant(etudiant_id)["exos"][exo]

    def maj_etudiant(self, etudiant_id: int, penalite: float | None = None, remarques: str | None = None) -> dict:
        if penalite is not None:
            self.base.x("UPDATE etudiants SET penalite=? WHERE id=?", (float(penalite), etudiant_id))
        if remarques is not None:
            self.base.x("UPDATE etudiants SET remarques=? WHERE id=?", (remarques, etudiant_id))
        _, ligne, _ = self._etudiant_brut(etudiant_id)
        return ligne

    # ------------------------------------------------------------ pour LLM
    def a_evaluer(self, sujet_id: str, groupe: str, inclure_llm: bool = False) -> list[dict]:
        """Copies dont la qualité n'est pas notée (ou, avec inclure_llm, notée par un LLM sans validation)."""
        t = self.tableau_groupe(sujet_id, groupe)
        out = []
        for l in t["etudiants"]:
            for exo, v in l["exos"].items():
                if v["fichier"] is None:
                    continue
                if v["qualite"] is None or (inclure_llm and not v["valide"] and v["auteur"] == "llm"):
                    out.append(dict(etudiant_id=l["id"], nom=l["nom_complet"], exo=exo,
                                    compile=v["compile"], tests=f"{v['tests_ok']}/{v['tests_total']}"))
        return out

    def copie(self, etudiant_id: int, exo: str) -> dict:
        """Tout ce qu'il faut pour évaluer la qualité d'une copie (source numéroté, tests, barème)."""
        d = self.etudiant(etudiant_id)
        b = d["bareme"][exo]
        fs = [f for f in d["fichiers"] if f["exo"] == exo]
        retenu = next((f for f in fs if f["retenu"]), None)
        src = retenu["source"] if retenu else ""
        num = "\n".join(f"{i:3d} | {l}" for i, l in enumerate(src.splitlines(), 1))
        return dict(
            etudiant_id=etudiant_id, etudiant=d["nom_complet"], sujet=d["sujet"], groupe=d["groupe"],
            exo=exo, titre=b["titre"],
            bareme=dict(compilation=b["compilation"], qualite=b["qualite"]),
            consignes_qualite=b["consignes_qualite"],
            fichier=retenu["chemin"] if retenu else None,
            autres_fichiers=[f["chemin"] for f in fs if not f["retenu"]],
            compile=bool(retenu and retenu["compile_ok"]),
            journal_compilation=retenu["journal"] if retenu else "",
            tests=retenu["tests"] if retenu else [],
            indicateurs_qualite=retenu["qualite"] if retenu else {},
            remarques_auto=d["remarques_auto"],
            evaluation_actuelle={k: d["exos"][exo][k] for k in
                                 ("compilation", "compilation_auto", "qualite", "commentaire", "auteur", "valide")},
            source_numerote=num,
        )

    # --------------------------------------------------------- import/export
    def exporter_csv(self, sujet_id: str, groupe: str) -> str:
        t = self.tableau_groupe(sujet_id, groupe)
        exos = [x["id"] for x in t["sujet"]["exercices"]]
        f = io.StringIO()
        w = csv.writer(f, delimiter=";")
        tete = ["nom", "prenom"]
        for x in t["sujet"]["exercices"]:
            tete += [f"{x['id']}_compile", f"{x['id']}_tests", f"{x['id']}_compil_/{x['compilation']:g}",
                     f"{x['id']}_qualite_/{x['qualite']:g}", f"{x['id']}_/{x['compilation'] + x['qualite']:g}",
                     f"{x['id']}_commentaire"]
        tete += ["penalite", f"note_/{t['sujet']['note_max']:g}", "remarques"]
        w.writerow(tete)
        for l in t["etudiants"]:
            r = [l["nom"], l["prenom"]]
            for x in exos:
                v = l["exos"][x]
                r += ["oui" if v["compile"] else ("non" if v["fichier"] else "absent"),
                      f"{v['tests_ok']}/{v['tests_total']}", _fmt(v["compilation"]), _fmt(v["qualite"]),
                      _fmt(v["note"]), v["commentaire"]]
            rem = " | ".join(x for x in (l["remarques"], l["remarques_auto"]) if x)
            r += [_fmt(l["penalite"]), _fmt(l["note"]), rem]
            w.writerow(r)
        return f.getvalue()

    def importer_notes(self, sujet_id: str, groupe: str, chemin: Path | str, auteur: str = "import") -> dict:
        """Importe des notes existantes depuis un CSV ';' (colonnes nom, prenom ou etudiant ;
        <exo>_compil*, <exo>_qualite*, <exo>_commentaire ; penalite* ; remarques)."""
        s = self.sujet(sujet_id)
        g = self._groupe(sujet_id, groupe)
        etus = self.base.q("SELECT * FROM etudiants WHERE groupe_id=?", (g["id"],))
        index = {cle_nom(e["nom_complet"]): e for e in etus}
        lignes = list(csv.DictReader(open(chemin, encoding="utf-8-sig"), delimiter=";"))
        def num(v):
            v = (v or "").strip().replace(",", ".")
            return float(v) if v else None
        trouves, absents = 0, []
        for r in lignes:
            nc = r.get("etudiant") or f"{r.get('prenom', '')} {r.get('nom', '')}"
            e = index.get(cle_nom(nc))
            if not e:
                absents.append(nc.strip())
                continue
            trouves += 1
            for x in s.exercices:
                col = lambda pre: next((k for k in r if k and k.lower().startswith(f"{x.id}_{pre}")), None)
                c, q, m = col("compil_") or col("compilation"), col("qualite"), col("commentaire")
                champs = {}
                if c and num(r[c]) is not None:
                    champs["compilation"] = num(r[c])
                if q and num(r[q]) is not None:
                    champs["qualite"] = num(r[q])
                if m:
                    champs["commentaire"] = r[m]
                if champs:
                    self.base.ecrire_evaluation(e["id"], x.id, auteur, valide=1, **champs)
            pen = next((k for k in r if k and k.lower().startswith("penalite")), None)
            self.maj_etudiant(e["id"], penalite=num(r[pen]) if pen and num(r[pen]) is not None else None,
                              remarques=r.get("remarques") if r.get("remarques") else None)
        return dict(importes=trouves, non_trouves=absents)

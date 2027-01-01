"""Routes de l'API JSON, partagées par le serveur local (web.py) et le site statique (navigateur.py)."""

from __future__ import annotations

from .service import Atelier


def router(at: Atelier, m: str, chemin: str, q: dict, d: dict):
    """Traite une requête. Renvoie un objet JSON, ou (octets, type, nom de fichier) pour un téléchargement.
    Les erreurs de l'utilisateur lèvent KeyError / ValueError / FileNotFoundError / FileExistsError / RuntimeError."""
    if m == "GET":
        if chemin == "/api/sujets":
            return [dict(**s.to_dict(), groupes=at.groupes(s.id)) for s in at.sujets()]
        if chemin == "/api/groupe":
            return at.tableau_groupe(q["sujet"], q["groupe"])
        if chemin == "/api/etudiant":
            return at.etudiant(int(q["id"]))
        if chemin == "/api/sujet/tests":
            return at.tests_sujet(q["sujet"])
        if chemin == "/api/export.csv":
            txt = at.exporter_csv(q["sujet"], q["groupe"])
            return (txt.encode("utf-8-sig"), "text/csv; charset=utf-8", f"notes_{q['sujet']}_{q['groupe']}.csv")
        raise KeyError(f"route inconnue : {chemin}")
    if chemin == "/api/evaluation":
        champs = {k: d.get(k) for k in ("compilation", "qualite", "commentaire", "valide") if k in d}
        return at.evaluer(int(d["etudiant_id"]), d["exo"], auteur=d.get("auteur", "humain"), **champs)
    if chemin == "/api/etudiant":
        return at.maj_etudiant(int(d["id"]), d.get("penalite"), d.get("remarques"))
    if chemin == "/api/groupe/importer":
        verifier_nouveau_groupe(at, d)
        return at.importer_groupe(d["sujet"], d["groupe"], d["chemin"])
    if chemin == "/api/groupe/renommer":
        return at.renommer_groupe(d["sujet"], d["groupe"], d["nouveau"])
    if chemin == "/api/groupe/corriger":
        return at.corriger_groupe(d["sujet"], d["groupe"], d.get("etudiants"))
    if chemin == "/api/groupe/importer-notes":
        return at.importer_notes(d["sujet"], d["groupe"], d["chemin"])
    if chemin == "/api/sujet/nouveau":
        return {"dossier": str(at.nouveau_sujet(d["id"], d.get("titre", ""), int(d.get("exercices", 2))))}
    if chemin == "/api/sujet/rapide":
        return {"sujet": at.sujet_rapide(d.get("titre", ""), d.get("exercices", 2), d.get("id"))}
    if chemin == "/api/sujet/test":
        return modifier_test(at, d)
    if chemin == "/api/sujet/verifier":
        return at.verifier_sujet(d["sujet"])
    raise KeyError(f"route inconnue : {chemin}")


def modifier_test(at: Atelier, d: dict, progression=None):
    idx = d.get("index")
    return at.modifier_test(d["sujet"], d["exo"], d["type"], None if idx is None else int(idx),
                            d.get("test"), progression)


def verifier_nouveau_groupe(at: Atelier, d: dict) -> None:
    """Depuis l'interface, importer dans un groupe existant fusionnerait deux dépôts : il faut le demander."""
    nom = d["groupe"].strip()
    for g in at.base.groupes_homonymes(d["sujet"], nom):
        if g["nom"] != nom:
            raise FileExistsError(f"le groupe {g['nom']} existe déjà (seule la casse diffère de « {nom} ») : "
                                  "choisissez un autre nom")
    if at.base.groupe(d["sujet"], nom) and not d.get("remplacer"):
        raise FileExistsError(f"le groupe {d['groupe']} existe déjà pour ce sujet : choisissez un autre nom, "
                              "ou cochez « mettre à jour ce groupe » (notes et commentaires conservés)")

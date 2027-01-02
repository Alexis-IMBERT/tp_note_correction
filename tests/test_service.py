"""Import d'un dépôt Moodle, correction, notes, évaluations, import/export CSV."""
import csv
import io
import zipfile

import pytest

from conftest import SUJET_DEMO, fpc_requis

pytestmark = fpc_requis
FAC = (SUJET_DEMO / "solutions" / "factorielle.pas").read_text()
VOY = (SUJET_DEMO / "solutions" / "voyelles.pas").read_text()
VOY_SANS_Y = VOY.replace(", 'Y'", "")


def faux_depot(base):
    depot = base / "depot_moodle"
    a = depot / "Alice MARTIN_1_assignsubmission_file"
    b = depot / "Bob DURAND_2_assignsubmission_file"
    c = depot / "Chloé PETIT_3_assignsubmission_file"
    d = depot / "Dan LE GALL_4_assignsubmission_file"
    for x in (a, b, c, d):
        x.mkdir(parents=True)
    (a / "amartin_fact.pas").write_text(FAC)        # noms libres : identification par contenu
    (a / "EXO2.PAS").write_text(VOY_SANS_Y)
    with zipfile.ZipFile(b / "rendu.zip", "w") as z:
        z.writestr("tp/ex1.pas", FAC.replace("r := 1;", "r := 1"))   # ne compile pas
        z.writestr("tp/ex2.pas", VOY)
    (d / "exo2.pas").write_text(VOY)                      # exo 1 manquant
    return depot


@pytest.fixture
def groupe(atelier, tmp_path):
    atelier.importer_groupe("demo", "C", faux_depot(tmp_path))
    atelier.corriger_groupe("demo", "C")
    return atelier


def ligne(t, nom):
    return next(l for l in t["etudiants"] if l["nom"] == nom)


def test_import_et_correction(groupe):
    t = groupe.tableau_groupe("demo", "C")
    assert [l["nom"] for l in t["etudiants"]] == ["DURAND", "LE GALL", "MARTIN", "PETIT"]
    al = ligne(t, "MARTIN")
    assert al["prenom"] == "Alice"
    assert al["exos"]["exo1"]["compile"] and al["exos"]["exo1"]["tests_ok"] == al["exos"]["exo1"]["tests_total"] == 7
    assert al["exos"]["exo1"]["compilation"] == 2 and al["exos"]["exo1"]["qualite"] is None
    assert al["note"] is None                       # qualité pas encore évaluée
    assert "amartin_fact.pas : nom non conforme" in al["remarques_auto"]
    assert "EXO2.PAS" not in al["remarques_auto"]   # casse ignorée
    assert "y non compté" in al["remarques_auto"]
    bob = ligne(t, "DURAND")
    assert not bob["exos"]["exo1"]["compile"] and bob["exos"]["exo1"]["compilation"] == 0
    assert bob["exos"]["exo2"]["compile"]
    dan = ligne(t, "LE GALL")
    assert dan["exos"]["exo1"]["fichier"] is None and dan["exos"]["exo1"]["note"] == 0
    assert "exo1 : aucun fichier rendu" in dan["remarques_auto"]
    ch = ligne(t, "PETIT")
    assert ch["note"] == 0 and "aucun fichier Pascal rendu" in ch["remarques_auto"]


def test_evaluation_et_note(groupe):
    t = groupe.tableau_groupe("demo", "C")
    bob = ligne(t, "DURAND")["id"]
    groupe.evaluer(bob, "exo1", compilation=1.5, qualite=6, commentaire="; manquant", auteur="llm")
    groupe.evaluer(bob, "exo2", qualite=7.5, commentaire="OK")
    groupe.maj_etudiant(bob, penalite=0.5)
    l = ligne(groupe.tableau_groupe("demo", "C"), "DURAND")
    assert l["note"] == pytest.approx(1.5 + 6 + 2 + 7.5 - 0.5)
    assert l["exos"]["exo1"]["auteur"] == "llm" and not l["exos"]["exo1"]["valide"]
    # validation sans toucher aux valeurs
    groupe.evaluer(bob, "exo1", valide=True)
    l = ligne(groupe.tableau_groupe("demo", "C"), "DURAND")
    assert l["exos"]["exo1"]["valide"] and l["exos"]["exo1"]["qualite"] == 6
    # retour à la compilation automatique
    groupe.evaluer(bob, "exo1", compilation="auto")
    assert ligne(groupe.tableau_groupe("demo", "C"), "DURAND")["exos"]["exo1"]["compilation"] == 0
    with pytest.raises(ValueError):
        groupe.evaluer(bob, "exo1", qualite=9)
    assert len(groupe.base.q("SELECT * FROM historique WHERE etudiant_id=?", (bob,))) == 4


def test_a_evaluer_et_copie(groupe):
    todo = groupe.a_evaluer("demo", "C")
    assert {(x["nom"], x["exo"]) for x in todo} == {
        ("Alice MARTIN", "exo1"), ("Alice MARTIN", "exo2"), ("Bob DURAND", "exo1"),
        ("Bob DURAND", "exo2"), ("Dan LE GALL", "exo2")}
    c = groupe.copie(todo[0]["etudiant_id"], todo[0]["exo"])
    assert c["source_numerote"].startswith("  1 | program")
    assert "Barème qualité" in c["consignes_qualite"] and c["bareme"]["qualite"] == 8


def test_export_import_csv(groupe, tmp_path):
    t = groupe.tableau_groupe("demo", "C")
    al = ligne(t, "MARTIN")["id"]
    groupe.evaluer(al, "exo1", qualite=8, commentaire="parfait ; « guillemets »")
    groupe.evaluer(al, "exo2", qualite=7.25)
    txt = groupe.exporter_csv("demo", "C")
    rows = list(csv.DictReader(io.StringIO(txt), delimiter=";"))
    r = next(r for r in rows if r["nom"] == "MARTIN")
    assert r["note_/20"] == "19,25" and r["exo1_commentaire"] == "parfait ; « guillemets »"
    # ré-import dans un autre atelier/groupe : mêmes notes
    p = tmp_path / "notes.csv"
    p.write_text(txt, encoding="utf-8")
    groupe.importer_groupe("demo", "C2", tmp_path / "depot_moodle")
    groupe.corriger_groupe("demo", "C2")
    res = groupe.importer_notes("demo", "C2", p)
    assert res["non_trouves"] == []
    r2 = ligne(groupe.tableau_groupe("demo", "C2"), "MARTIN")
    assert r2["note"] == 19.25 and r2["exos"]["exo1"]["valide"]


def test_nouveau_sujet_et_verification(atelier):
    d = atelier.nouveau_sujet("essai", "Essai", exercices=2)
    assert (d / "sujet.toml").exists() and (d / "tests.py").exists()
    s = atelier.sujet("essai")
    assert [e.id for e in s.exercices] == ["exo1", "exo2"]
    v = atelier.verifier_sujet("essai")
    assert v["ok"]                                  # squelette : compile, aucun test
    with pytest.raises(FileExistsError):
        atelier.nouveau_sujet("essai")


def test_import_zip_sans_sortie_du_dossier(atelier, tmp_path):
    """Un zip de dépôt avec des entrées « ../ » n'écrit rien hors de depots/."""
    z = tmp_path / "depot.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("Alice MARTIN_1_assignsubmission_file/exo1.pas", FAC)
        f.writestr("../../evasion.txt", "non")
    r = atelier.importer_groupe("demo", "Z", z)
    assert r["etudiants"] == 1
    assert not any(p.name == "evasion.txt" for p in tmp_path.rglob("*"))


def depot_sans_sujet(base):
    """Dépôt Moodle fictif comme ceux des années passées : noms de fichiers libres (login, intitulé),
    fichiers .o et exécutables à côté des sources, accents en UTF-8."""
    depot = base / "STPI - I1-Dépôt groupe B-1"
    e = lambda nom, n: depot / f"{nom}_{1000000 + n}_assignsubmission_file"
    a, b, c = e("Alice MARTIN", 1), e("Bob DURAND", 2), e("Chloé PETIT", 3)
    for x in (a, b, c):
        x.mkdir(parents=True)
    accents = FAC.replace("'Entrez n (0 a 12) : '", "'Entrez n (0 à 12) : '")
    (a / "amartin_ex1.pas").write_text(accents, encoding="utf-8")
    (a / "amartin_ex1.o").write_bytes(b"\xcf\xfa\xed\xfe\0\0object")
    (a / "amartin_ex1").write_bytes(b"\xcf\xfa\xed\xfe\0\0\0exec")       # exécutable macOS
    (a / "Exercice 2 amartin.pas").write_text(VOY, encoding="utf-8")
    (b / "exam.pas").write_text(FAC.replace("fact", "calc"))              # sans mot-clé : par élimination
    (b / "exo2bdurand.pas").write_text(VOY)
    (c / "Factorielle_cpetit.pas").write_text(FAC)                        # reconnu par mot-clé
    (c / "CompteVoyelles_cpetit.pas").write_text(VOY)
    return depot


def test_depot_sans_sujet(tmp_path):
    from tpnote.service import Atelier
    at = Atelier(tmp_path / "atelier")
    sid = at.sujet_rapide("TP noté B 2025", [{"titre": "Factorielle", "mots_cles": "function fact"},
                                              {"titre": "Voyelles", "mots_cles": "nbVoyelles, estVoyelle"}])
    assert sid == "tp-note-b-2025" and at.sujet_rapide("TP noté B 2025") == sid     # réutilisé
    assert [e.titre for e in at.sujet(sid).exercices] == ["Factorielle", "Voyelles"]
    at.importer_groupe(sid, "B", depot_sans_sujet(tmp_path))
    at.corriger_groupe(sid, "B")
    t = at.tableau_groupe(sid, "B")
    for l in t["etudiants"]:
        assert l["exos"]["exo1"]["compile"] and l["exos"]["exo2"]["compile"], l
        assert l["exos"]["exo1"]["tests_total"] == 0 and l["exos"]["exo1"]["compilation"] == 2
        assert "nom non conforme" not in l["remarques_auto"] and "non identifié" not in l["remarques_auto"]
    bob = ligne(t, "DURAND")
    assert "exam.pas : rattaché à exo1 par élimination" in bob["remarques_auto"]
    al = at.etudiant(ligne(t, "MARTIN")["id"])
    assert len(al["fichiers"]) == 2                                       # ni .o ni exécutable
    assert "à 12" in next(f for f in al["fichiers"] if f["exo"] == "exo1")["source"]

    # test ajouté après coup sur un sujet sans tests : le rattachement par élimination est conservé
    r = at.modifier_test(sid, "exo1", "execution", test={"nom": "5! = 120", "entree": ["5"], "attendus": [120]})
    assert r["fichiers"] == 3 and r["reussis"] == 3                       # même Bob (fonction renommée)
    bob = ligne(at.tableau_groupe(sid, "B"), "DURAND")
    assert "exam.pas : rattaché à exo1 par élimination" in bob["remarques_auto"]


def _resultats(at, sujet):
    return {(l["id"], f["chemin"]): f["tests"]
            for g in at.groupes(sujet) for l in at.tableau_groupe(sujet, g["nom"])["etudiants"]
            for e in [at.etudiant(l["id"])] for f in e["fichiers"]}


def test_tests_ajustables(groupe, tmp_path):
    at = groupe
    at.importer_groupe("demo", "I", faux_depot(tmp_path / "bis"))       # 2e groupe, même sujet
    at.corriger_groupe("demo", "I")
    toml = (at.sujet("demo").dossier / "sujet.toml").read_bytes()
    alice = ligne(at.tableau_groupe("demo", "C"), "MARTIN")
    at.evaluer(alice["id"], "exo1", qualite=6, commentaire="boucle claire")
    at.maj_etudiant(alice["id"], remarques="rendu en retard")
    avant = _resultats(at, "demo")
    n_exo1 = {k: len(v) for k, v in avant.items()}

    # ajout : relancé sur les fichiers exo1 des deux groupes
    r = at.modifier_test("demo", "exo1", "execution", test={"nom": "n=3", "entree": ["3"], "attendus": [6]})
    assert r["copies"] == 8 and r["fichiers"] == 4 and r["reussis"] == 2      # Alice x2 ; Bob ne compile pas
    apres = _resultats(at, "demo")
    for k, v in apres.items():
        nouveau = [t for t in v if t["nom"] == "n=3"]
        if "fact" in k[1] or k[1].endswith("ex1.pas"):
            assert len(nouveau) == (1 if "fact" in k[1] else 0)               # Bob : « tests d'exécution » seul
            ancien = [t for t in avant[k]]
            assert [t for t in v if t["nom"] != "n=3"] == ancien                # rien d'autre n'a bougé
        else:
            assert v == avant[k]
    assert (at.sujet("demo").dossier / "sujet.toml").read_bytes() == toml    # sujet.toml jamais réécrit
    a = at.etudiant(alice["id"])
    assert a["exos"]["exo1"]["qualite"] == 6 and a["exos"]["exo1"]["commentaire"] == "boucle claire"
    assert a["remarques"] == "rendu en retard"

    # modification (avec renommage) puis suppression
    defs = at.tests_sujet("demo")["exercices"][0]
    i = [t["nom"] for t in defs["execution"]].index("n=3")
    at.modifier_test("demo", "exo1", "execution", i, {"nom": "n=3 faux", "entree": ["3"], "attendus": [7]})
    v = _resultats(at, "demo")
    assert all(t["nom"] != "n=3" for l in v.values() for t in l)
    assert [t["ok"] for l in v.values() for t in l if t["nom"] == "n=3 faux"] == [False, False]
    at.modifier_test("demo", "exo1", "execution", i, {"nom": "n=3 faux", "entree": ["3"], "attendus": [8]})  # même nom
    v = _resultats(at, "demo")
    # l'incrémental donne exactement ce que donnerait une correction complète
    for g in ("C", "I"):
        at.corriger_groupe("demo", g)
    assert _resultats(at, "demo") == v
    at.modifier_test("demo", "exo1", "execution", i, None)
    assert {k: len(l) for k, l in _resultats(at, "demo").items()} == n_exo1
    assert at.etudiant(alice["id"])["exos"]["exo1"]["commentaire"] == "boucle claire"

    # vider deux types du même exercice (un seul en-tête [exo1] dans tests.toml)
    for ty in ("statique", "execution"):
        for _ in at.sujet("demo").exercice("exo1").definitions(ty):
            at.modifier_test("demo", "exo1", ty, 0, None)
    x = at.sujet("demo").exercice("exo1")
    assert x.statique == [] and x.execution == [] and len(x.unitaire) == 1
    assert {k: [t["nom"] for t in l] for k, l in _resultats(at, "demo").items() if k[1].endswith("fact.pas")} == \
        {k: ["fact(0..12)"] for k in _resultats(at, "demo") if k[1].endswith("fact.pas")}

    # la CLI relit les mêmes tests (tests.toml)
    from tpnote.sujet import charger_sujet
    assert charger_sujet(at.sujet("demo").dossier).exercices[0].execution == []
    assert at.sujet("demo").exercices[0].ajustes == ["statique", "execution"]


@pytest.mark.parametrize("type_,test,message", [
    ("execution", {"nom": "n=5", "entree": ["5"], "attendus": [1]}, "existe déjà"),
    ("statique", {"nom": "x", "motif": "("}, "régulière invalide"),
    ("unitaire", {"nom": "u", "expression": "fact({v})", "plage": [0, 2], "attendus": [1, 1]}, "3 valeur"),
    ("unitaire", {"nom": "u", "expression": "fact(3)"}, "attendus OU attendu_py"),
    ("execution", {"nom": "vide", "entree": ["1"]}, "au moins une valeur"),
    ("statique", {"nom": "p", "motif": "x", "portee": "ailleurs"}, "portee"),
    ("autre", {"nom": "z"}, "type de test inconnu"),
])
def test_tests_ajustables_refus(atelier, type_, test, message):
    with pytest.raises(ValueError, match=message):
        atelier.modifier_test("demo", "exo1", type_, test=test)
    assert not (atelier.sujet("demo").dossier / "tests.toml").exists()


def test_second_depot_et_renommage(groupe, tmp_path):
    """Deux dépôts Moodle sur le même sujet ; on nomme les groupes au moment d'ajouter le second."""
    from tpnote.api import router
    at = groupe
    alice = ligne(at.tableau_groupe("demo", "C"), "MARTIN")
    at.evaluer(alice["id"], "exo1", qualite=5, commentaire="à revoir")
    with pytest.raises(FileExistsError, match="existe déjà"):            # pas de fusion silencieuse de deux dépôts
        router(at, "POST", "/api/groupe/importer", {}, {"sujet": "demo", "groupe": "C", "chemin": str(tmp_path)})
    router(at, "POST", "/api/groupe/renommer", {}, {"sujet": "demo", "groupe": "C", "nouveau": "Groupe_B"})
    router(at, "POST", "/api/groupe/importer", {}, {"sujet": "demo", "groupe": "Groupe_A",
                                                    "chemin": str(faux_depot(tmp_path / "second"))})
    gs = {g["nom"]: g["etudiants"] for g in router(at, "GET", "/api/sujets", {}, {})[0]["groupes"]}
    assert gs == {"Groupe_A": 4, "Groupe_B": 4}
    assert not (at.racine / "depots/demo/C").exists() and (at.racine / "depots/demo/Groupe_B").is_dir()
    b = at.tableau_groupe("demo", "Groupe_B")
    a = at.etudiant(ligne(b, "MARTIN")["id"])
    assert a["exos"]["exo1"]["commentaire"] == "à revoir" and a["dossier"].startswith("depots/demo/Groupe_B/")
    at.corriger_groupe("demo", "Groupe_B", [a["id"]])                      # les copies sont retrouvées
    assert at.etudiant(a["id"])["exos"]["exo1"]["compile"]
    with pytest.raises(FileExistsError):
        at.renommer_groupe("demo", "Groupe_A", "Groupe_B")
    with pytest.raises(ValueError):
        at.renommer_groupe("demo", "Groupe_A", "../x")
    # casse : même dossier sur macOS / Windows -> refusé, sauf renommage du groupe lui-même
    for chemin in ("groupe_b", "GROUPE_B"):
        with pytest.raises(FileExistsError, match="casse"):
            router(at, "POST", "/api/groupe/importer", {}, {"sujet": "demo", "groupe": chemin, "chemin": str(tmp_path),
                                                            "remplacer": True})
        with pytest.raises(FileExistsError, match="casse"):
            at.importer_groupe("demo", chemin, tmp_path)
    with pytest.raises(FileExistsError, match="casse"):
        at.renommer_groupe("demo", "Groupe_A", "groupe_b")
    at.renommer_groupe("demo", "Groupe_B", "groupe_b")
    assert (at.racine / "depots/demo/groupe_b").is_dir() and at.etudiant(a["id"])["dossier"].startswith("depots/demo/groupe_b/")
    at.renommer_groupe("demo", "groupe_b", "Groupe_B")
    # un test ajusté est relancé sur les deux groupes
    at.corriger_groupe("demo", "Groupe_A")
    r = at.modifier_test("demo", "exo2", "statique", test={"nom": "readln", "motif": r"\breadln\b"})
    assert r["copies"] == 8 and r["fichiers"] == 6


def test_tests_ajustables_robustesse(groupe, monkeypatch):
    at = groupe
    # id d'exercice non « nu » en TOML : clé entre guillemets
    toml = at.sujet("demo").dossier / "sujet.toml"
    toml.write_text(toml.read_text().replace('id = "exo2"', 'id = "exo 2"'))
    at.modifier_test("demo", "exo 2", "statique", test={"nom": "readln", "motif": r"\breadln\b"})
    assert [t["nom"] for t in at.sujet("demo").exercice("exo 2").statique][-1] == "readln"
    # relance interrompue : tests.toml et résultats reviennent à l'état d'avant
    avant_toml = (at.sujet("demo").dossier / "tests.toml").read_bytes()
    avant = _resultats(at, "demo")
    import tpnote.service as service
    vrai, n = service.evaluer_tests, [0]

    def panne(*a, **k):
        n[0] += 1
        if n[0] == 2:
            raise OSError("disque plein")
        return vrai(*a, **k)
    monkeypatch.setattr(service, "evaluer_tests", panne)
    with pytest.raises(OSError):
        at.modifier_test("demo", "exo1", "statique", test={"nom": "readln1", "motif": r"\breadln\b"})
    monkeypatch.setattr(service, "evaluer_tests", vrai)
    assert (at.sujet("demo").dossier / "tests.toml").read_bytes() == avant_toml
    assert _resultats(at, "demo") == avant
